/* Portable C99 host SIL server implementing ICD_V4 over UDP (CRC-32) or TCP-COBS (CRC-16). */
#define _POSIX_C_SOURCE 200809L

#include "ccr_controller.h"
#include "ccr_weights_seed90001.h"
#include "ccr_icd_v4.h"
#include "ccr_cobs.h"
#include "ccr_crc_v4.h"

#include <arpa/inet.h>
#include <math.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#ifndef CCR_GIT_COMMIT_STR
#define CCR_GIT_COMMIT_STR "unknown0"
#endif

#ifndef CCR_COMPILER_ID_STR
#define CCR_COMPILER_ID_STR "gcc-c99-host"
#endif

#ifndef CCR_BUILD_FLAGS_STR
#define CCR_BUILD_FLAGS_STR "-std=c99 -O2"
#endif

static ccr_controller_t g_ctrl;
static uint64_t g_boot_ns = 0u;
static uint8_t  g_bin_sha256[32];
static uint8_t  g_wgt_sha256[32];
static uint32_t g_build_flags_crc32 = 0u;

static uint64_t monotonic_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

static uint64_t uptime_us(void) {
    uint64_t now = monotonic_ns();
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
}

typedef struct {
    int      has_episode;
    uint32_t last_sensor_seq;
    int      has_last_sensor;
    uint16_t crc_err_count;
    uint16_t missed_steps_total;
    uint16_t consec_misses;
    uint32_t expected_dt_us;
} sil_session_t;

static size_t handle_packet(
    sil_session_t *sess,
    const uint8_t *raw,
    size_t raw_len,
    int use_crc16,
    uint8_t *out_raw,
    size_t out_cap
) {
    size_t crc_sz = use_crc16 ? 2u : 4u;
    if (raw_len < sizeof(ccr_v4_hdr_t) + crc_sz || out_cap < 512u) {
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
    if (raw_len != body_len + crc_sz) {
        sess->crc_err_count++;
        return 0u;
    }

    if (use_crc16) {
        uint16_t rx_crc = 0u;
        memcpy(&rx_crc, raw + body_len, 2u);
        if (rx_crc != ccr_v4_crc16_ccitt(raw, body_len)) {
            sess->crc_err_count++;
            return 0u;
        }
    } else {
        uint32_t rx_crc = 0u;
        memcpy(&rx_crc, raw + body_len, 4u);
        if (rx_crc != ccr_v4_crc32_ieee(raw, body_len)) {
            sess->crc_err_count++;
            return 0u;
        }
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
        rsp.target_id = CCR_V4_TGT_SIL_HOST;
        rsp.precision = CCR_V4_PREC_FLOAT32;
        rsp.arm_mode = g_ctrl.zero_residual ? 1u : 0u;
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
        rsp.build_flags_crc32 = g_build_flags_crc32;
        rsp.clock_hz = 0u;
        rsp.uptime_us = uptime_us();
        memcpy(resp_pl, &rsp, sizeof(rsp));
        resp_type = CCR_V4_MSG_HELLO_RSP;
        resp_pl_len = (uint16_t)sizeof(rsp);
    } else if (hdr.msg_type == CCR_V4_MSG_CFG_RESET && hdr.payload_len == sizeof(ccr_v4_config_reset_t)) {
        ccr_v4_config_reset_t rst;
        memcpy(&rst, pl, sizeof(rst));
        ccr_init(&g_ctrl, rst.zero_residual ? 1u : 0u, 0u);
        ccr_reset(&g_ctrl, rst.q_init, rst.omega_init, (double)rst.t0_us * 1e-6);
        sess->has_episode = 1;
        sess->has_last_sensor = 0;
        sess->last_sensor_seq = hdr.seq;
        sess->missed_steps_total = 0u;
        sess->consec_misses = 0u;
        sess->expected_dt_us = rst.step_dt_us;

        ccr_v4_ack_t ack;
        memset(&ack, 0, sizeof(ack));
        ack.seed = rst.seed;
        ack.status = 0u;
        ack.zero_residual = rst.zero_residual;
        ack.run_mode = rst.run_mode;
        ack.target_time_us = uptime_us();
        memcpy(resp_pl, &ack, sizeof(ack));
        resp_type = CCR_V4_MSG_CFG_ACK;
        resp_pl_len = (uint16_t)sizeof(ack);
    } else if (hdr.msg_type == CCR_V4_MSG_HEARTBEAT && hdr.payload_len == sizeof(ccr_v4_heartbeat_t)) {
        ccr_v4_heartbeat_t hb;
        memcpy(&hb, pl, sizeof(hb));
        hb.t2_tgt_rx_us = uptime_us();
        hb.t3_tgt_tx_us = uptime_us();
        memcpy(resp_pl, &hb, sizeof(hb));
        resp_type = CCR_V4_MSG_HEARTBEAT;
        resp_pl_len = (uint16_t)sizeof(hb);
    } else if (hdr.msg_type == CCR_V4_MSG_SENSOR && hdr.payload_len == sizeof(ccr_v4_sensor_frame_t)) {
        if (sess->has_last_sensor && hdr.seq <= sess->last_sensor_seq) {
            /* Duplicate or stale sequence number: reject without re-stepping MEKF/RLS. */
            return 0u;
        }
        if (sess->has_last_sensor && hdr.seq > (sess->last_sensor_seq + 1u)) {
            uint32_t gap = hdr.seq - sess->last_sensor_seq - 1u;
            sess->missed_steps_total = (uint16_t)(sess->missed_steps_total + (uint16_t)gap);
            sess->consec_misses = (uint16_t)gap;
        } else {
            sess->consec_misses = 0u;
        }
        sess->has_last_sensor = 1;
        sess->last_sensor_seq = hdr.seq;

        uint64_t t_rx_ns = monotonic_ns();
        uint64_t t_rx_us = (t_rx_ns >= g_boot_ns) ? ((t_rx_ns - g_boot_ns) / 1000ULL) : 0ULL;
        ccr_v4_sensor_frame_t sf;
        memcpy(&sf, pl, sizeof(sf));

        ccr_meas_t meas;
        memset(&meas, 0, sizeof(meas));
        meas.time_s = (double)sf.sim_time_us * 1e-6;
        meas.dt_s = (float)sf.dt_us * 1e-6f;
        meas.valid_mask = (uint32_t)sf.valid_flags;
        meas.st_age_s = (float)sf.st_age_ms * 1e-3f;
        for (int i = 0; i < 4; ++i) {
            meas.st_q_ib[i] = sf.q_st_meas[i];
            meas.ref_q_ir[i] = sf.q_ref[i];
        }
        for (int i = 0; i < 3; ++i) {
            meas.gyro_rad_s[i] = sf.omega_gyro_meas[i];
            meas.mag_body_t[i] = sf.mag_body_meas[i];
            meas.rw_speed_rad_s[i] = sf.rw_speed_meas[i];
            meas.ref_omega_r[i] = sf.omega_ref[i];
        }

        ccr_cmd_t cmd;
        memset(&cmd, 0, sizeof(cmd));
        ccr_step(&g_ctrl, &meas, &cmd);
        if (sess->consec_misses > CCR_V4_N_MISS_SAFE) {
            cmd.status_flags |= CCR_STATUS_SAFE_FALLBACK;
        }
        uint64_t t_tx_ns = monotonic_ns();
        uint64_t t_tx_us = (t_tx_ns >= g_boot_ns) ? ((t_tx_ns - g_boot_ns) / 1000ULL) : 0ULL;
        uint32_t dt_ns = (uint32_t)(t_tx_ns - t_rx_ns);

        ccr_v4_actuator_frame_t af;
        memset(&af, 0, sizeof(af));
        af.seq_ack = hdr.seq;
        af.target_rx_us = t_rx_us;
        af.target_tx_us = t_tx_us;
        af.step_cycles_or_ns = dt_ns;
        for (int i = 0; i < 3; ++i) {
            af.rw_torque_cmd[i] = cmd.rw_torque_cmd_nm[i];
            af.mtq_dipole_cmd[i] = cmd.mtq_dipole_cmd_am2[i];
            af.tau_rl_gated[i] = cmd.tau_rl_gated_nm[i];
            af.tau_allocated[i] = cmd.tau_allocated_nm[i];
        }
        af.sup_mode = cmd.mode;
        af.infeasible_latch = cmd.authority_infeasible;
        af.rl_enabled = cmd.rl_enabled;
        af.status_flags = cmd.status_flags;
        af.crc_err_count = sess->crc_err_count;
        af.missed_steps = sess->missed_steps_total;

        ccr_v4_telemetry_t tel;
        memset(&tel, 0, sizeof(tel));
        for (int i = 0; i < 3; ++i) {
            tel.tau_request[i] = cmd.tau_request_nm[i];
            tel.g_hat[i] = g_ctrl.state.rls_theta[i][0];
            tel.b_hat[i] = g_ctrl.state.rls_theta[i][1];
        }
        tel.rho = cmd.rho;
        tel.alpha = cmd.alpha;
        tel.gamma_obs = cmd.gamma_obs;
        tel.cap_conf = cmd.cap_conf;
        tel.block_time[0] = dt_ns;
        tel.stack_hwm_bytes = 0u;
        tel.fault_or_throttle_flags = (uint16_t)cmd.status_flags;
        tel.temp_deci_c = 0;

        memcpy(resp_pl, &af, sizeof(af));
        if (hdr.flags & CCR_V4_FLAG_STEP_RESP_PAIR) {
            memcpy(resp_pl + sizeof(af), &tel, sizeof(tel));
            resp_pl_len = (uint16_t)(sizeof(af) + sizeof(tel));
        } else {
            resp_pl_len = (uint16_t)sizeof(af);
        }
        resp_type = CCR_V4_MSG_ACTUATOR;
    } else {
        return 0u;
    }

    ccr_v4_hdr_t out_hdr;
    out_hdr.magic = CCR_V4_MAGIC;
    out_hdr.version = CCR_V4_VERSION;
    out_hdr.msg_type = resp_type;
    out_hdr.payload_len = resp_pl_len;
    out_hdr.seq = hdr.seq;
    out_hdr.flags = resp_flags;
    memcpy(out_raw, &out_hdr, sizeof(out_hdr));
    memcpy(out_raw + sizeof(out_hdr), resp_pl, resp_pl_len);

    size_t out_body_len = sizeof(out_hdr) + (size_t)resp_pl_len;
    if (use_crc16) {
        uint16_t c16 = ccr_v4_crc16_ccitt(out_raw, out_body_len);
        memcpy(out_raw + out_body_len, &c16, 2u);
    } else {
        uint32_t c32 = ccr_v4_crc32_ieee(out_raw, out_body_len);
        memcpy(out_raw + out_body_len, &c32, 4u);
    }
    return out_body_len + crc_sz;
}

static int run_udp(int port, int bind_any) {
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) return 2;
    int opt = 1;
    (void)setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(bind_any ? INADDR_ANY : INADDR_LOOPBACK);
    addr.sin_port = htons((uint16_t)port);
    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return 3;
    }
    fprintf(stdout, "CCR_V4_SIL_READY mode=udp port=%d\n", port);
    fflush(stdout);

    sil_session_t sess;
    memset(&sess, 0, sizeof(sess));
    uint8_t rx_buf[1024];
    uint8_t tx_buf[1024];
    for (;;) {
        struct sockaddr_in cli;
        socklen_t cli_len = (socklen_t)sizeof(cli);
        ssize_t n = recvfrom(fd, rx_buf, sizeof(rx_buf), 0, (struct sockaddr *)&cli, &cli_len);
        if (n <= 0) continue;
        size_t tx_len = handle_packet(&sess, rx_buf, (size_t)n, 0, tx_buf, sizeof(tx_buf));
        if (tx_len > 0u) {
            (void)sendto(fd, tx_buf, tx_len, 0, (struct sockaddr *)&cli, cli_len);
        }
    }
}

static int send_all(int fd, const uint8_t *buf, size_t len) {
    size_t sent = 0u;
    while (sent < len) {
        ssize_t n = send(fd, buf + sent, len - sent, 0);
        if (n <= 0) return -1;
        sent += (size_t)n;
    }
    return 0;
}

static int run_tcp_cobs(int port, int bind_any) {
    int srv = socket(AF_INET, SOCK_STREAM, 0);
    if (srv < 0) return 2;
    int opt = 1;
    (void)setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(bind_any ? INADDR_ANY : INADDR_LOOPBACK);
    addr.sin_port = htons((uint16_t)port);
    if (bind(srv, (struct sockaddr *)&addr, sizeof(addr)) != 0 || listen(srv, 4) != 0) {
        close(srv);
        return 3;
    }
    fprintf(stdout, "CCR_V4_SIL_READY mode=tcp-cobs port=%d\n", port);
    fflush(stdout);

    for (;;) {
        int cli = accept(srv, NULL, NULL);
        if (cli < 0) continue;
        int nodelay = 1;
        (void)setsockopt(cli, IPPROTO_TCP, TCP_NODELAY, &nodelay, sizeof(nodelay));

        sil_session_t sess;
        memset(&sess, 0, sizeof(sess));
        uint8_t stream_buf[1024];
        size_t stream_len = 0u;
        uint8_t dec_buf[512];
        uint8_t tx_raw[512];
        uint8_t tx_cobs[520];
        uint8_t io_chunk[512];

        for (;;) {
            ssize_t n = recv(cli, io_chunk, sizeof(io_chunk), 0);
            if (n <= 0) break;
            for (ssize_t i = 0; i < n; ++i) {
                uint8_t b = io_chunk[i];
                if (b == 0u) {
                    if (stream_len > 0u) {
                        size_t dec_len = ccr_cobs_decode(stream_buf, stream_len, dec_buf, sizeof(dec_buf));
                        if (dec_len > 0u) {
                            size_t tx_len = handle_packet(&sess, dec_buf, dec_len, 1, tx_raw, sizeof(tx_raw));
                            if (tx_len > 0u) {
                                size_t enc_len = ccr_cobs_encode(tx_raw, tx_len, tx_cobs, sizeof(tx_cobs) - 1u);
                                if (enc_len > 0u) {
                                    tx_cobs[enc_len++] = 0x00u;
                                    if (send_all(cli, tx_cobs, enc_len) != 0) break;
                                }
                            }
                        } else {
                            sess.crc_err_count++;
                        }
                        stream_len = 0u;
                    }
                } else if (stream_len < sizeof(stream_buf)) {
                    stream_buf[stream_len++] = b;
                } else {
                    stream_len = 0u;
                    sess.crc_err_count++;
                }
            }
        }
        close(cli);
    }
}

int main(int argc, char **argv) {
    int use_cobs = 0;
    int port = 19101;
    int bind_any = 0;
    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--udp") == 0 && i + 1 < argc) {
            use_cobs = 0;
            port = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--tcp-cobs") == 0 && i + 1 < argc) {
            use_cobs = 1;
            port = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--any") == 0) {
            bind_any = 1;
        }
    }
    if (port <= 0) port = 19101;

    g_boot_ns = monotonic_ns();
    compute_binary_sha256((argc > 0) ? argv[0] : NULL, g_bin_sha256);
    compute_weights_sha256(g_wgt_sha256);
    g_build_flags_crc32 = ccr_v4_crc32_ieee(
        (const uint8_t *)CCR_BUILD_FLAGS_STR, strlen(CCR_BUILD_FLAGS_STR)
    );
    ccr_init(&g_ctrl, 0u, 0u);

    if (use_cobs) {
        return run_tcp_cobs(port, bind_any);
    }
    return run_udp(port, bind_any);
}
