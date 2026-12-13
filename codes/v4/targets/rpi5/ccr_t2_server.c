/* Native C99 ICD_V4 UDP target server for Target 2 (Raspberry Pi 5, BCM2712 Cortex-A76).
 * Supports both single-precision (-DCCR_T2_F64=0) and double-precision (-DCCR_T2_F64=1).
 * Timing uses CLOCK_MONOTONIC nanoseconds (soft real-time instrumentation; never formal WCET).
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include "ccr_icd_v4.h"
#include "ccr_crc_v4.h"

#if CCR_T2_F64
#include "ccr_controller_v4_f64.h"
#include "ccr_weights_f64.h"
#else
#include "ccr_controller_v4.h"
#include "ccr_weights_f32.h"
#endif

#include <arpa/inet.h>
#include <errno.h>
#include <math.h>
#include <netinet/in.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#ifndef CCR_GIT_COMMIT_STR
#define CCR_GIT_COMMIT_STR "v4-p3  "
#endif

#ifndef CCR_COMPILER_ID_STR
#if CCR_T2_F64
#define CCR_COMPILER_ID_STR "gcc-12.2-a76-f64"
#else
#define CCR_COMPILER_ID_STR "gcc-12.2-a76-f32"
#endif
#endif

static volatile sig_atomic_t g_running = 1;
static uint64_t g_boot_ns = 0u;
static uint8_t  g_bin_sha256[32];
static uint8_t  g_wgt_sha256[32];
static uint32_t g_rt_ok_mask = 0u;

#if CCR_T2_F64
static ccr_controller_v4_f64_t g_ctrl64;
#else
static ccr_controller_v4_t g_ctrl32;
#endif

static void handle_sig(int sig) {
    (void)sig;
    g_running = 0;
}

static uint64_t monotonic_ns_u64(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

uint32_t t2_mono_ns(void) {
    return (uint32_t)monotonic_ns_u64();
}

static uint64_t t2_uptime_us(void) {
    uint64_t now = monotonic_ns_u64();
    return (now >= g_boot_ns) ? ((now - g_boot_ns) / 1000ULL) : 0ULL;
}

static void compute_binary_sha256(const char *argv0, uint8_t out[32]) {
    ccr_v4_sha256_ctx_t ctx;
    ccr_v4_sha256_init(&ctx);
    FILE *fp = fopen("/proc/self/exe", "rb");
    if (!fp && argv0) {
        fp = fopen(argv0, "rb");
    }
    if (fp) {
        uint8_t buf[4096];
        size_t n = 0u;
        while ((n = fread(buf, 1u, sizeof(buf), fp)) > 0u) {
            ccr_v4_sha256_update(&ctx, buf, n);
        }
        fclose(fp);
    }
    ccr_v4_sha256_final(&ctx, out);
}

static void compute_weights_sha256(uint8_t out[32]) {
    ccr_v4_sha256_ctx_t ctx;
    ccr_v4_sha256_init(&ctx);
    ccr_v4_sha256_update(&ctx, (const uint8_t *)ccr_w_w1, sizeof(ccr_w_w1));
    ccr_v4_sha256_update(&ctx, (const uint8_t *)ccr_w_b1, sizeof(ccr_w_b1));
    ccr_v4_sha256_update(&ctx, (const uint8_t *)ccr_w_w2, sizeof(ccr_w_w2));
    ccr_v4_sha256_update(&ctx, (const uint8_t *)ccr_w_b2, sizeof(ccr_w_b2));
    ccr_v4_sha256_update(&ctx, (const uint8_t *)ccr_w_wm, sizeof(ccr_w_wm));
    ccr_v4_sha256_update(&ctx, (const uint8_t *)ccr_w_bm, sizeof(ccr_w_bm));
    ccr_v4_sha256_final(&ctx, out);
#if CCR_T2_F64
    if (memcmp(out, ccr_weights_f64_sha256, 32u) != 0) {
        fprintf(stderr, "[T2 FATAL] f64 weights SHA-256 mismatch\n");
    }
#else
    if (memcmp(out, ccr_weights_f32_sha256, 32u) != 0) {
        fprintf(stderr, "[T2 FATAL] f32 weights SHA-256 mismatch\n");
    }
#endif
}

static int16_t read_soc_temp_deci_c(void) {
    FILE *fp = fopen("/sys/class/thermal/thermal_zone0/temp", "r");
    if (!fp) {
        return 0;
    }
    long millideg = 0;
    int rc = fscanf(fp, "%ld", &millideg);
    fclose(fp);
    if (rc != 1) {
        return 0;
    }
    return (int16_t)(millideg / 100L);
}

static void prefault_stack_64kb(void) {
    volatile uint8_t stack_buf[65536];
    for (size_t i = 0u; i < sizeof(stack_buf); i += 4096u) {
        stack_buf[i] = 0u;
    }
    stack_buf[sizeof(stack_buf) - 1u] = 0u;
}

typedef struct {
    int      has_episode;
    uint32_t last_sensor_seq;
    int      has_last_sensor;
    uint16_t crc_err_count;
    uint16_t missed_steps_total;
    long     reset_minflt;
    long     reset_majflt;
    uint16_t max_minflt_delta;
    uint16_t max_majflt_delta;
} t2_session_t;

static size_t handle_udp_packet(
    t2_session_t *sess,
    const uint8_t *raw,
    size_t raw_len,
    uint8_t *out_raw,
    size_t out_cap
) {
    if (raw_len < sizeof(ccr_v4_hdr_t) + 4u || out_cap < 512u) {
        sess->crc_err_count++;
        return 0u;
    }
    ccr_v4_hdr_t hdr;
    memcpy(&hdr, raw, sizeof(hdr));
    if (hdr.magic != CCR_V4_MAGIC || hdr.version != CCR_V4_VERSION) {
        sess->crc_err_count++;
        return 0u;
    }
    size_t body_len = sizeof(ccr_v4_hdr_t) + (size_t)hdr.payload_len;
    if (raw_len != body_len + 4u) {
        sess->crc_err_count++;
        return 0u;
    }
    uint32_t rx_crc = 0u;
    memcpy(&rx_crc, raw + body_len, 4u);
    if (rx_crc != ccr_v4_crc32_ieee(raw, body_len)) {
        sess->crc_err_count++;
        return 0u;
    }

    const uint8_t *pl = raw + sizeof(hdr);
    uint8_t resp_type = 0u;
    uint16_t resp_flags = hdr.flags;
    uint8_t resp_pl[256];
    uint16_t resp_pl_len = 0u;

    if (hdr.msg_type == CCR_V4_MSG_HELLO_REQ && hdr.payload_len == sizeof(ccr_v4_hello_req_t)) {
        ccr_v4_hello_rsp_t rsp;
        memset(&rsp, 0, sizeof(rsp));
        rsp.protocol_version = CCR_V4_VERSION;
        rsp.target_id = CCR_V4_TGT_T2_RPI5;
#if CCR_T2_F64
        rsp.precision = CCR_V4_PREC_FLOAT64;
        rsp.arm_mode = g_ctrl64.zero_residual ? 1u : 0u;
#else
        rsp.precision = CCR_V4_PREC_FLOAT32;
        rsp.arm_mode = g_ctrl32.zero_residual ? 1u : 0u;
#endif
        memcpy(rsp.binary_sha256, g_bin_sha256, 32u);
        memcpy(rsp.weights_sha256, g_wgt_sha256, 32u);
        {
            size_t gl = strlen(CCR_GIT_COMMIT_STR);
            if (gl > sizeof(rsp.git_commit)) gl = sizeof(rsp.git_commit);
            memcpy(rsp.git_commit, CCR_GIT_COMMIT_STR, gl);
            size_t cl = strlen(CCR_COMPILER_ID_STR);
            if (cl > sizeof(rsp.compiler_id)) cl = sizeof(rsp.compiler_id);
            memcpy(rsp.compiler_id, CCR_COMPILER_ID_STR, cl);
        }
        rsp.build_flags_crc32 = g_rt_ok_mask;
        rsp.clock_hz = 1000000000u; /* CLOCK_MONOTONIC nanosecond ticks */
        rsp.uptime_us = t2_uptime_us();
        memcpy(resp_pl, &rsp, sizeof(rsp));
        resp_type = CCR_V4_MSG_HELLO_RSP;
        resp_pl_len = (uint16_t)sizeof(rsp);
    } else if (hdr.msg_type == CCR_V4_MSG_HEARTBEAT && hdr.payload_len == sizeof(ccr_v4_heartbeat_t)) {
        ccr_v4_heartbeat_t hb;
        memcpy(&hb, pl, sizeof(hb));
        hb.t2_tgt_rx_us = t2_uptime_us();
        hb.t3_tgt_tx_us = t2_uptime_us();
        memcpy(resp_pl, &hb, sizeof(hb));
        resp_type = CCR_V4_MSG_HEARTBEAT;
        resp_pl_len = (uint16_t)sizeof(hb);
    } else if (hdr.msg_type == CCR_V4_MSG_CFG_RESET && hdr.payload_len == sizeof(ccr_v4_config_reset_t)) {
        ccr_v4_config_reset_t cfg;
        memcpy(&cfg, pl, sizeof(cfg));
        uint8_t zr = cfg.zero_residual ? 1u : 0u;
#if CCR_T2_F64
        double qi[4] = {(double)cfg.q_init[0], (double)cfg.q_init[1], (double)cfg.q_init[2], (double)cfg.q_init[3]};
        double wi[3] = {(double)cfg.omega_init[0], (double)cfg.omega_init[1], (double)cfg.omega_init[2]};
        ccr_v4_f64_init(&g_ctrl64, zr, 0u);
        ccr_v4_f64_reset(&g_ctrl64, qi, wi, (double)cfg.t0_us * 1e-6);
#else
        ccr_v4_init(&g_ctrl32, zr, 0u);
        ccr_v4_reset(&g_ctrl32, cfg.q_init, cfg.omega_init, (float)((double)cfg.t0_us * 1e-6));
#endif
        struct rusage ru;
        if (getrusage(RUSAGE_SELF, &ru) == 0) {
            sess->reset_minflt = ru.ru_minflt;
            sess->reset_majflt = ru.ru_majflt;
        }
        sess->max_minflt_delta = 0u;
        sess->max_majflt_delta = 0u;
        sess->has_episode = 1;
        sess->has_last_sensor = 0;

        ccr_v4_ack_t ack;
        memset(&ack, 0, sizeof(ack));
        ack.seed = cfg.seed;
        ack.status = 0u;
        ack.zero_residual = zr;
        ack.run_mode = cfg.run_mode;
        ack.target_time_us = t2_uptime_us();
        memcpy(resp_pl, &ack, sizeof(ack));
        resp_type = CCR_V4_MSG_CFG_ACK;
        resp_pl_len = (uint16_t)sizeof(ack);
    } else if (hdr.msg_type == CCR_V4_MSG_SENSOR && hdr.payload_len == sizeof(ccr_v4_sensor_frame_t)) {
        if (sess->has_last_sensor && hdr.seq <= sess->last_sensor_seq) {
            return 0u;
        }
        sess->last_sensor_seq = hdr.seq;
        sess->has_last_sensor = 1;

        uint64_t t_rx_us = t2_uptime_us();
        ccr_v4_sensor_frame_t sf;
        memcpy(&sf, pl, sizeof(sf));

        ccr_v4_actuator_frame_t act;
        ccr_v4_telemetry_t tel;
        memset(&act, 0, sizeof(act));
        memset(&tel, 0, sizeof(tel));

#if CCR_T2_F64
        ccr_meas_v4_f64_t mf;
        memset(&mf, 0, sizeof(mf));
        mf.time_s = (double)sf.sim_time_us * 1e-6;
        mf.dt_s = (double)sf.dt_us * 1e-6;
        mf.valid_mask = (uint32_t)sf.valid_flags;
        mf.st_age_s = (double)sf.st_age_ms * 1e-3;
        for (int i = 0; i < 4; ++i) {
            mf.st_q_ib[i] = (double)sf.q_st_meas[i];
            mf.ref_q_ir[i] = (double)sf.q_ref[i];
        }
        for (int i = 0; i < 3; ++i) {
            mf.gyro_rad_s[i] = (double)sf.omega_gyro_meas[i];
            mf.mag_body_t[i] = (double)sf.mag_body_meas[i];
            mf.rw_speed_rad_s[i] = (double)sf.rw_speed_meas[i];
            mf.ref_omega_r[i] = (double)sf.omega_ref[i];
        }
        ccr_v4_f64_step_out_t out;
        memset(&out, 0, sizeof(out));
        ccr_v4_f64_step(&g_ctrl64, &mf, &out);

        for (int i = 0; i < 3; ++i) {
            act.rw_torque_cmd[i] = (float)out.cmd.rw_torque_cmd_nm[i];
            act.mtq_dipole_cmd[i] = (float)out.cmd.mtq_dipole_cmd_am2[i];
            act.tau_rl_gated[i] = (float)out.cmd.tau_rl_gated_nm[i];
            act.tau_allocated[i] = (float)out.cmd.tau_allocated_nm[i];
            tel.tau_request[i] = (float)out.cmd.tau_request_nm[i];
            tel.g_hat[i] = (float)out.g_hat[i];
            tel.b_hat[i] = (float)out.b_hat[i];
        }
        tel.rho = (float)out.cmd.rho;
        tel.alpha = (float)out.cmd.alpha;
        tel.gamma_obs = (float)out.cmd.gamma_obs;
        tel.cap_conf = (float)out.cmd.cap_conf;
#else
        ccr_meas_v4_t mf;
        memset(&mf, 0, sizeof(mf));
        mf.time_s = (float)((double)sf.sim_time_us * 1e-6);
        mf.dt_s = (float)sf.dt_us * 1e-6f;
        mf.valid_mask = (uint32_t)sf.valid_flags;
        mf.st_age_s = (float)sf.st_age_ms * 1e-3f;
        memcpy(mf.st_q_ib, sf.q_st_meas, sizeof(mf.st_q_ib));
        memcpy(mf.gyro_rad_s, sf.omega_gyro_meas, sizeof(mf.gyro_rad_s));
        memcpy(mf.mag_body_t, sf.mag_body_meas, sizeof(mf.mag_body_t));
        memcpy(mf.rw_speed_rad_s, sf.rw_speed_meas, sizeof(mf.rw_speed_rad_s));
        memcpy(mf.ref_q_ir, sf.q_ref, sizeof(mf.ref_q_ir));
        memcpy(mf.ref_omega_r, sf.omega_ref, sizeof(mf.ref_omega_r));

        ccr_v4_step_out_t out;
        memset(&out, 0, sizeof(out));
        ccr_v4_step(&g_ctrl32, &mf, &out);

        memcpy(act.rw_torque_cmd, out.cmd.rw_torque_cmd_nm, sizeof(act.rw_torque_cmd));
        memcpy(act.mtq_dipole_cmd, out.cmd.mtq_dipole_cmd_am2, sizeof(act.mtq_dipole_cmd));
        memcpy(act.tau_rl_gated, out.cmd.tau_rl_gated_nm, sizeof(act.tau_rl_gated));
        memcpy(act.tau_allocated, out.cmd.tau_allocated_nm, sizeof(act.tau_allocated));
        memcpy(tel.tau_request, out.cmd.tau_request_nm, sizeof(tel.tau_request));
        memcpy(tel.g_hat, out.g_hat, sizeof(tel.g_hat));
        memcpy(tel.b_hat, out.b_hat, sizeof(tel.b_hat));
        tel.rho = out.cmd.rho;
        tel.alpha = out.cmd.alpha;
        tel.gamma_obs = out.cmd.gamma_obs;
        tel.cap_conf = out.cmd.cap_conf;
#endif

        act.seq_ack = hdr.seq;
        act.target_rx_us = t_rx_us;
        act.step_cycles_or_ns = out.block_time[8];
        act.sup_mode = out.cmd.mode;
        act.infeasible_latch = out.cmd.authority_infeasible;
        act.rl_enabled = out.cmd.rl_enabled;
        act.status_flags = out.cmd.status_flags;
        act.crc_err_count = sess->crc_err_count;
        act.missed_steps = sess->missed_steps_total;

        memcpy(tel.block_time, out.block_time, sizeof(tel.block_time));
        struct rusage ru;
        if (getrusage(RUSAGE_SELF, &ru) == 0) {
            long dm = ru.ru_minflt - sess->reset_minflt;
            long dM = ru.ru_majflt - sess->reset_majflt;
            if (dm > 0 && (uint16_t)dm > sess->max_minflt_delta) sess->max_minflt_delta = (uint16_t)(dm > 65535L ? 65535L : dm);
            if (dM > 0 && (uint16_t)dM > sess->max_majflt_delta) sess->max_majflt_delta = (uint16_t)(dM > 65535L ? 65535L : dM);
        }
        tel.stack_hwm_bytes = ((uint32_t)sess->max_minflt_delta << 16) | (uint32_t)sess->max_majflt_delta;
        tel.fault_or_throttle_flags = (uint16_t)(
            (sess->max_minflt_delta ? 1u : 0u) |
            (sess->max_majflt_delta ? 2u : 0u) |
            ((g_rt_ok_mask & 7u) != 7u ? 4u : 0u)
        );
        tel.temp_deci_c = read_soc_temp_deci_c();
        act.target_tx_us = t2_uptime_us();

        resp_type = CCR_V4_MSG_ACTUATOR;
        resp_flags = hdr.flags | CCR_V4_FLAG_STEP_RESP_PAIR;
        memcpy(resp_pl, &act, sizeof(act));
        memcpy(resp_pl + sizeof(act), &tel, sizeof(tel));
        resp_pl_len = (uint16_t)(sizeof(act) + sizeof(tel));
    } else {
        return 0u;
    }

    ccr_v4_hdr_t rhdr;
    rhdr.magic = CCR_V4_MAGIC;
    rhdr.version = CCR_V4_VERSION;
    rhdr.msg_type = resp_type;
    rhdr.payload_len = resp_pl_len;
    rhdr.seq = hdr.seq;
    rhdr.flags = resp_flags;
    memcpy(out_raw, &rhdr, sizeof(rhdr));
    if (resp_pl_len > 0u) {
        memcpy(out_raw + sizeof(rhdr), resp_pl, resp_pl_len);
    }
    size_t rbody_len = sizeof(rhdr) + (size_t)resp_pl_len;
    uint32_t crc = ccr_v4_crc32_ieee(out_raw, rbody_len);
    memcpy(out_raw + rbody_len, &crc, 4u);
    return rbody_len + 4u;
}

int main(int argc, char **argv) {
    uint16_t port = 55400u;
    int cpu = 3;
    int prio = 80;
    int enable_rt = 1;

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--port") == 0 && i + 1 < argc) {
            port = (uint16_t)atoi(argv[++i]);
        } else if (strcmp(argv[i], "--cpu") == 0 && i + 1 < argc) {
            cpu = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--prio") == 0 && i + 1 < argc) {
            prio = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--no-rt") == 0) {
            enable_rt = 0;
        }
    }

    signal(SIGINT, handle_sig);
    signal(SIGTERM, handle_sig);

    g_boot_ns = monotonic_ns_u64();
    compute_binary_sha256(argv[0], g_bin_sha256);
    compute_weights_sha256(g_wgt_sha256);

#if CCR_T2_F64
    ccr_v4_f64_init(&g_ctrl64, 0u, 0u);
#else
    ccr_v4_init(&g_ctrl32, 0u, 0u);
#endif

    if (cpu >= 0) {
        cpu_set_t cpuset;
        CPU_ZERO(&cpuset);
        CPU_SET(cpu, &cpuset);
        if (sched_setaffinity(0, sizeof(cpuset), &cpuset) == 0) {
            g_rt_ok_mask |= 1u;
        } else {
            fprintf(stderr, "[T2 WARN] sched_setaffinity(cpu=%d) failed: %s\n", cpu, strerror(errno));
        }
    }
    if (enable_rt) {
        struct sched_param sp;
        memset(&sp, 0, sizeof(sp));
        sp.sched_priority = prio;
        if (sched_setscheduler(0, SCHED_FIFO, &sp) == 0) {
            g_rt_ok_mask |= 2u;
        } else {
            fprintf(stderr, "[T2 WARN] sched_setscheduler(SCHED_FIFO=%d) failed: %s\n", prio, strerror(errno));
        }
    }
    if (mlockall(MCL_CURRENT | MCL_FUTURE) == 0) {
        g_rt_ok_mask |= 4u;
    } else {
        fprintf(stderr, "[T2 WARN] mlockall failed: %s\n", strerror(errno));
    }
    prefault_stack_64kb();

    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) {
        perror("socket");
        return 1;
    }
    int opt = 1;
    (void)setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    struct timeval rcv_tv;
    rcv_tv.tv_sec = 0;
    rcv_tv.tv_usec = 200000;
    (void)setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &rcv_tv, sizeof(rcv_tv));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(port);
    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        perror("bind");
        close(fd);
        return 2;
    }

    fprintf(
        stderr,
        "[T2 READY] prec=%s port=%u cpu=%d prio=%d rt_mask=0x%X temp=%.1fC\n",
        CCR_T2_F64 ? "f64" : "f32",
        (unsigned)port,
        cpu,
        prio,
        g_rt_ok_mask,
        (double)read_soc_temp_deci_c() * 0.1
    );
    fflush(stderr);

    t2_session_t sess;
    memset(&sess, 0, sizeof(sess));
    uint8_t rx[512];
    uint8_t tx[512];
    while (g_running) {
        struct sockaddr_in peer;
        socklen_t plen = sizeof(peer);
        ssize_t n = recvfrom(fd, rx, sizeof(rx), 0, (struct sockaddr *)&peer, &plen);
        if (n <= 0) {
            continue;
        }
        size_t tlen = handle_udp_packet(&sess, rx, (size_t)n, tx, sizeof(tx));
        if (tlen > 0u) {
            (void)sendto(fd, tx, tlen, 0, (const struct sockaddr *)&peer, plen);
        }
    }

    close(fd);
    return 0;
}
