/* Pure single-precision float32 CCR v4 onboard controller interface (zero soft-double). */
#ifndef CCR_CONTROLLER_V4_H
#define CCR_CONTROLLER_V4_H

#include "ccr_icd.h"
#include "ccr_math.h"
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float    time_s;
    float    dt_s;
    uint32_t valid_mask;
    uint32_t reserved;
    float    gyro_rad_s[3];
    float    st_q_ib[4];
    float    st_age_s;
    float    mag_body_t[3];
    float    rw_speed_rad_s[3];
    float    ref_q_ir[4];
    float    ref_omega_r[3];
} ccr_meas_v4_t;

typedef struct {
    /* MEKF */
    float q_est[4];
    float b_est[3];
    float omega_est[3];
    float P_mekf[6][6];
    float prev_st_q[4];
    float innov_ema;
    float last_st_update_t;
    float last_gyro_valid_t;
    int32_t consecutive_rejects;
    int32_t consistent_reacq_count;
    uint8_t has_prev_st;

    /* Kulhavy (1987) Online RLS Capability Estimator */
    float rls_theta[3][2];
    float rls_P[3][2][2];
    float prev_rw_speed[3];
    float pred_tau_lag[3];
    float rls_residual_ema[3];
    float unexcited_time_s[3];
    int32_t dead_count[3];
    float last_rls_valid_t;
    uint8_t has_prev_rw_speed;

    /* ESO + LQR + Underactuated Latch */
    float eso_omega_hat[3];
    float eso_d_hat[3];
    float eso_tau_lag[3];
    float last_allocated_tau[3];
    float err_integral[3];
    int32_t underactuated_count;
    int32_t underactuated_clear_count;
    float underactuated_axis[3];
    uint8_t eso_initialized;
    uint8_t has_underactuated_axis;

    /* Fault Symptom Extractor + M0-M4 Supervisor */
    float sym_prev_rw_speed[3];
    float sym_resid_ema[3];
    float sym_expected_tau_rw[3];
    float sym_deficit_ema;
    float sym_wall_deficit_ema;
    float sym_dist_ema[3];
    float sym_h_dot_ext_ema[3];
    float sym_infeas_score_ema;
    float sym_h_tot_hist_vals[CCR_SYM_HIST_LEN][3];
    float sym_h_tot_hist_t[CCR_SYM_HIST_LEN];
    int32_t sym_hist_head;
    int32_t sym_hist_count;
    uint8_t sym_has_prev_rw;

    uint8_t sup_mode;
    int32_t sup_suspect_count;
    int32_t sup_confirm_count;
    int32_t sup_contradict_count;
    int32_t sup_healthy_count;
    int32_t sup_recovery_hold_count;
    int32_t sup_infeasible_count;
    int32_t sup_mom_infeasible_count;
    int32_t sup_wall_infeasible_count;
    uint8_t sup_infeasible_latched;

    /* Gate + Last Command */
    float gate_alpha_filtered;
    float prev_tau_rl_gated[3];
    float last_cmd_rw[3];
    float last_cmd_tau_req[3];
    float last_cmd_tau_alloc[3];
    uint8_t has_last_cmd;
} ccr_state_v4_t;

typedef struct {
    ccr_state_v4_t state;
    uint8_t zero_residual;
    uint8_t int8_actor;
} ccr_controller_v4_t;

typedef struct {
    ccr_cmd_t cmd;
    float g_hat[3];
    float b_hat[3];
    /* [0] MEKF, [1] RLS, [2] LVLH+ESO, [3] LQR, [4] Symptoms, [5] M3, [6] Actor+Gate, [7] Allocator, [8] Total */
    uint32_t block_time[9];
} ccr_v4_step_out_t;

void ccr_v4_init(ccr_controller_v4_t *ctrl, uint8_t zero_residual, uint8_t int8_actor);

void ccr_v4_reset(
    ccr_controller_v4_t *ctrl,
    const float q_ib_init[4],
    const float omega_init[3],
    float time_s
);

void ccr_v4_step(
    ccr_controller_v4_t *ctrl,
    const ccr_meas_v4_t *meas,
    ccr_v4_step_out_t *out
);

#ifdef __cplusplus
}
#endif

#endif /* CCR_CONTROLLER_V4_H */
