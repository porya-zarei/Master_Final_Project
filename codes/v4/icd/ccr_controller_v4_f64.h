/* Portable double-precision (float64) CCR v4 onboard controller interface for T2 (RPi 5). */
#ifndef CCR_CONTROLLER_V4_F64_H
#define CCR_CONTROLLER_V4_F64_H

#include "ccr_icd.h"
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    double   time_s;
    double   dt_s;
    uint32_t valid_mask;
    uint32_t reserved;
    double   gyro_rad_s[3];
    double   st_q_ib[4];
    double   st_age_s;
    double   mag_body_t[3];
    double   rw_speed_rad_s[3];
    double   ref_q_ir[4];
    double   ref_omega_r[3];
} ccr_meas_v4_f64_t;

typedef struct {
    double  rw_torque_cmd_nm[3];
    double  mtq_dipole_cmd_am2[3];
    double  tau_request_nm[3];
    double  tau_allocated_nm[3];
    double  tau_rl_gated_nm[3];
    double  rho;
    double  alpha;
    double  gamma_obs;
    double  cap_conf;
    uint8_t mode;
    uint8_t authority_infeasible;
    uint8_t rl_enabled;
    uint8_t status_flags;
} ccr_cmd_f64_t;

typedef struct {
    /* MEKF */
    double q_est[4];
    double b_est[3];
    double omega_est[3];
    double P_mekf[6][6];
    double prev_st_q[4];
    double innov_ema;
    double last_st_update_t;
    double last_gyro_valid_t;
    int32_t consecutive_rejects;
    int32_t consistent_reacq_count;
    uint8_t has_prev_st;

    /* Kulhavy (1987) Online RLS Capability Estimator */
    double rls_theta[3][2];
    double rls_P[3][2][2];
    double prev_rw_speed[3];
    double pred_tau_lag[3];
    double rls_residual_ema[3];
    double unexcited_time_s[3];
    int32_t dead_count[3];
    double last_rls_valid_t;
    uint8_t has_prev_rw_speed;

    /* ESO + LQR + Underactuated Latch */
    double eso_omega_hat[3];
    double eso_d_hat[3];
    double eso_tau_lag[3];
    double last_allocated_tau[3];
    double err_integral[3];
    int32_t underactuated_count;
    int32_t underactuated_clear_count;
    double underactuated_axis[3];
    uint8_t eso_initialized;
    uint8_t has_underactuated_axis;

    /* Fault Symptom Extractor + M0-M4 Supervisor */
    double sym_prev_rw_speed[3];
    double sym_resid_ema[3];
    double sym_expected_tau_rw[3];
    double sym_deficit_ema;
    double sym_wall_deficit_ema;
    double sym_dist_ema[3];
    double sym_h_dot_ext_ema[3];
    double sym_infeas_score_ema;
    double sym_h_tot_hist_vals[CCR_SYM_HIST_LEN][3];
    double sym_h_tot_hist_t[CCR_SYM_HIST_LEN];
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
    double gate_alpha_filtered;
    double prev_tau_rl_gated[3];
    double last_cmd_rw[3];
    double last_cmd_tau_req[3];
    double last_cmd_tau_alloc[3];
    uint8_t has_last_cmd;
} ccr_state_v4_f64_t;

typedef struct {
    ccr_state_v4_f64_t state;
    uint8_t zero_residual;
    uint8_t int8_actor;
} ccr_controller_v4_f64_t;

typedef struct {
    ccr_cmd_f64_t cmd;
    double g_hat[3];
    double b_hat[3];
    /* [0] MEKF, [1] RLS, [2] LVLH+ESO, [3] LQR, [4] Symptoms, [5] M3, [6] Actor+Gate, [7] Allocator, [8] Total */
    uint32_t block_time[9];
} ccr_v4_f64_step_out_t;

void ccr_v4_f64_init(ccr_controller_v4_f64_t *ctrl, uint8_t zero_residual, uint8_t int8_actor);

void ccr_v4_f64_reset(
    ccr_controller_v4_f64_t *ctrl,
    const double q_ib_init[4],
    const double omega_init[3],
    double time_s
);

void ccr_v4_f64_step(
    ccr_controller_v4_f64_t *ctrl,
    const ccr_meas_v4_f64_t *meas,
    ccr_v4_f64_step_out_t *out
);

#ifdef __cplusplus
}
#endif

#endif /* CCR_CONTROLLER_V4_F64_H */
