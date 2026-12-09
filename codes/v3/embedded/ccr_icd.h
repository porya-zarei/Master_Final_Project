/* Header-only Interface Control Document (ICD) for CCR v3 C99 controller (`ICD_V3.md`). */
#ifndef CCR_ICD_H
#define CCR_ICD_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CCR_FRAME_MAGIC       0xAA55u
#define CCR_FRAME_VERSION     1u

#define CCR_MSG_RESET_REQ     1u
#define CCR_MSG_STEP_REQ      2u
#define CCR_MSG_STEP_RESP     3u
#define CCR_MSG_PING          4u

#define CCR_WIRE_FLAG_ZERO_RESIDUAL (1u << 0)
#define CCR_WIRE_FLAG_INT8_ACTOR    (1u << 1)

#define CCR_VALID_GYRO        (1u << 0)
#define CCR_VALID_ST          (1u << 1)
#define CCR_VALID_MAG         (1u << 2)
#define CCR_VALID_RW0         (1u << 3)
#define CCR_VALID_RW1         (1u << 4)
#define CCR_VALID_RW2         (1u << 5)
#define CCR_VALID_REF         (1u << 6)

#define CCR_STATUS_SAFE_FALLBACK (1u << 0)
#define CCR_STATUS_M3_ACTIVE     (1u << 1)
#define CCR_STATUS_NONFINITE_IN  (1u << 2)

#define CCR_MODE_M0_NOMINAL   0u
#define CCR_MODE_M1_SUSPECT   1u
#define CCR_MODE_M2_CONFIRM   2u
#define CCR_MODE_M3_UNSAFE    3u
#define CCR_MODE_M4_RECOVERY  4u

#define CCR_SYM_HIST_LEN      65u

typedef struct {
    uint16_t magic;       /* 0xAA55 */
    uint8_t  version;     /* 1 */
    uint8_t  msg_type;    /* CCR_MSG_* */
    uint16_t flags;       /* CCR_WIRE_FLAG_* */
    uint16_t payload_len; /* bytes excluding header and CRC-32 */
    uint32_t seq_num;     /* monotonic sequence id */
} ccr_frame_header_t;     /* 12 bytes */

typedef struct {
    double   time_s;
    float    q_init[4];
    float    omega_init[3];
    uint32_t reserved;
} ccr_reset_t;            /* 40 bytes */

typedef struct {
    double   time_s;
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
} ccr_meas_t;             /* 104 bytes */

typedef struct {
    float   rw_torque_cmd_nm[3];
    float   mtq_dipole_cmd_am2[3];
    float   tau_request_nm[3];
    float   tau_allocated_nm[3];
    float   tau_rl_gated_nm[3];
    float   rho;
    float   alpha;
    float   gamma_obs;
    float   cap_conf;
    uint8_t mode;
    uint8_t authority_infeasible;
    uint8_t rl_enabled;
    uint8_t status_flags;
} ccr_cmd_t;              /* 80 bytes */

typedef struct {
    /* MEKF */
    float q_est[4];
    float b_est[3];
    float omega_est[3];
    float P_mekf[6][6];
    float prev_st_q[4];
    float innov_ema;
    double last_st_update_t;
    double last_gyro_valid_t;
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
    double last_rls_valid_t;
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
    float gate_alpha_filtered;
    float prev_tau_rl_gated[3];
    float last_cmd_rw[3];
    float last_cmd_tau_req[3];
    float last_cmd_tau_alloc[3];
    uint8_t has_last_cmd;
} ccr_state_t;

/* Compile-time layout assertions (C99-portable typedef trick) */
typedef char ccr_chk_hdr_size[(sizeof(ccr_frame_header_t) == 12u) ? 1 : -1];
typedef char ccr_chk_rst_size[(sizeof(ccr_reset_t) == 40u) ? 1 : -1];
typedef char ccr_chk_meas_size[(sizeof(ccr_meas_t) == 104u) ? 1 : -1];
typedef char ccr_chk_cmd_size[(sizeof(ccr_cmd_t) == 80u) ? 1 : -1];

#ifdef __cplusplus
}
#endif

#endif /* CCR_ICD_H */
