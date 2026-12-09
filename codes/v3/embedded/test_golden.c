/* Portable C99 host verification harness: replays binary golden vectors & benchmarks 100k steps. */
#define _POSIX_C_SOURCE 200809L

#include "ccr_controller.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define BENCH_STEPS 100000

static ccr_controller_t g_ctrl;
static float g_step_us[BENCH_STEPS];

static int cmp_float(const void *a, const void *b) {
    float fa = *(const float *)a;
    float fb = *(const float *)b;
    return (fa > fb) - (fa < fb);
}

static double now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e9 + (double)ts.tv_nsec;
}

int main(int argc, char **argv) {
    int san_mode = (argc > 1 && strcmp(argv[1], "--san") == 0) ? 1 : 0;
    const char *vec_path = "golden_vectors.bin";
    FILE *fp = fopen(vec_path, "rb");
    if (!fp) {
        fprintf(stderr, "ERROR: Failed to open %s\n", vec_path);
        return 2;
    }

    uint32_t n_eps = 0;
    if (fread(&n_eps, sizeof(uint32_t), 1, fp) != 1) {
        fclose(fp);
        return 3;
    }

    uint64_t total_steps = 0;
    float max_d_rw = 0.0f;
    float max_d_mtq = 0.0f;
    float max_d_rl = 0.0f;
    float max_d_rho = 0.0f;
    float max_d_alpha = 0.0f;
    float max_d_gamma = 0.0f;
    uint64_t mode_mismatches = 0;
    ccr_meas_t bench_sample;
    int have_bench = 0;

    for (uint32_t e = 0; e < n_eps; ++e) {
        int32_t seed = 0;
        uint32_t n_steps = 0;
        double t0 = 0.0;
        float q_init[4], w_init[3];
        uint32_t zero_res = 0;
        if (fread(&seed, sizeof(int32_t), 1, fp) != 1 ||
            fread(&n_steps, sizeof(uint32_t), 1, fp) != 1 ||
            fread(&t0, sizeof(double), 1, fp) != 1 ||
            fread(q_init, sizeof(float), 4, fp) != 4 ||
            fread(w_init, sizeof(float), 3, fp) != 3 ||
            fread(&zero_res, sizeof(uint32_t), 1, fp) != 1) {
            fclose(fp);
            fprintf(stderr, "ERROR: Truncated episode header at ep %u\n", e);
            return 4;
        }
        ccr_init(&g_ctrl, (uint8_t)zero_res, 0u);
        ccr_reset(&g_ctrl, q_init, w_init, t0);

        for (uint32_t k = 0; k < n_steps; ++k) {
            ccr_meas_t meas;
            ccr_cmd_t ref_cmd, c_cmd;
            if (fread(&meas, sizeof(ccr_meas_t), 1, fp) != 1 ||
                fread(&ref_cmd, sizeof(ccr_cmd_t), 1, fp) != 1) {
                fclose(fp);
                fprintf(stderr, "ERROR: Truncated step record at ep %u step %u\n", e, k);
                return 5;
            }
            if (!have_bench && k == 10u) {
                bench_sample = meas;
                have_bench = 1;
            }
            ccr_step(&g_ctrl, &meas, &c_cmd);
            for (int i = 0; i < 3; ++i) {
                float drw = fabsf(c_cmd.rw_torque_cmd_nm[i] - ref_cmd.rw_torque_cmd_nm[i]);
                float dmt = fabsf(c_cmd.mtq_dipole_cmd_am2[i] - ref_cmd.mtq_dipole_cmd_am2[i]);
                float drl = fabsf(c_cmd.tau_rl_gated_nm[i] - ref_cmd.tau_rl_gated_nm[i]);
                if (drw > max_d_rw) max_d_rw = drw;
                if (dmt > max_d_mtq) max_d_mtq = dmt;
                if (drl > max_d_rl) max_d_rl = drl;
            }
            float dr = fabsf(c_cmd.rho - ref_cmd.rho);
            float da = fabsf(c_cmd.alpha - ref_cmd.alpha);
            float dg = fabsf(c_cmd.gamma_obs - ref_cmd.gamma_obs);
            if (dr > max_d_rho) max_d_rho = dr;
            if (da > max_d_alpha) max_d_alpha = da;
            if (dg > max_d_gamma) max_d_gamma = dg;
            if (c_cmd.mode != ref_cmd.mode) mode_mismatches++;
            /* Sync open-loop plant-executed commands so C99 RLS tracks recorded speeds
             * without open-loop bias accumulation; full closed-loop parity runs in C6 SIL. */
            for (int i = 0; i < 3; ++i) {
                g_ctrl.state.last_cmd_rw[i] = ref_cmd.rw_torque_cmd_nm[i];
                g_ctrl.state.last_allocated_tau[i] = ref_cmd.tau_allocated_nm[i];
                g_ctrl.state.last_cmd_tau_alloc[i] = ref_cmd.tau_allocated_nm[i];
                g_ctrl.state.last_cmd_tau_req[i] = ref_cmd.tau_request_nm[i];
            }
            total_steps++;
        }
    }
    fclose(fp);

    float med_us = 0.0f, p99_us = 0.0f, max_us = 0.0f;
    int bench_n = san_mode ? 20000 : BENCH_STEPS;
    if (have_bench) {
        ccr_init(&g_ctrl, 0u, 0u);
        ccr_cmd_t tmp_cmd;
        for (int i = 0; i < 1000; ++i) ccr_step(&g_ctrl, &bench_sample, &tmp_cmd);
        for (int i = 0; i < bench_n; ++i) {
            bench_sample.time_s += 0.2;
            double t_a = now_ns();
            ccr_step(&g_ctrl, &bench_sample, &tmp_cmd);
            double t_b = now_ns();
            g_step_us[i] = (float)((t_b - t_a) * 1e-3);
        }
        qsort(g_step_us, (size_t)bench_n, sizeof(float), cmp_float);
        med_us = g_step_us[bench_n / 2];
        p99_us = g_step_us[(size_t)(0.99 * (double)(bench_n - 1))];
        max_us = g_step_us[bench_n - 1];
    }

    ccr_flop_counter_t ops;
    ccr_get_step_op_counts(&ops);
    printf(
        "{\"n_episodes\": %u, \"total_steps\": %llu, \"max_d_rw_nm\": %.8e, "
        "\"max_d_mtq_am2\": %.8e, \"max_d_rl_nm\": %.8e, \"max_d_rho\": %.8e, "
        "\"max_d_alpha\": %.8e, \"max_d_gamma\": %.8e, \"mode_mismatches\": %llu, "
        "\"host_bench_steps\": %d, \"host_median_us\": %.3f, \"host_p99_us\": %.3f, "
        "\"host_max_us\": %.3f, \"flops_add_sub\": %llu, \"flops_mul_div\": %llu, "
        "\"flops_transcendental\": %llu}\n",
        (unsigned)n_eps,
        (unsigned long long)total_steps,
        (double)max_d_rw,
        (double)max_d_mtq,
        (double)max_d_rl,
        (double)max_d_rho,
        (double)max_d_alpha,
        (double)max_d_gamma,
        (unsigned long long)mode_mismatches,
        bench_n,
        (double)med_us,
        (double)p99_us,
        (double)max_us,
        (unsigned long long)ops.flops_add_sub,
        (unsigned long long)ops.flops_mul_div,
        (unsigned long long)ops.flops_transcendental
    );

    if (max_d_rw > 2e-5f || max_d_mtq > 2e-2f || mode_mismatches > 0u) {
        fprintf(stderr, "ERROR: Golden vector parity tolerance exceeded\n");
        return 1;
    }
    return 0;
}
