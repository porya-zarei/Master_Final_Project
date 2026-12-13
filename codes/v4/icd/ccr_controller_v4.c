/* Portable C99 static-memory single-precision float32 CCR v4 onboard controller.
 * Zero heap allocation, zero recursion, zero double-precision promotion.
 */
#include "ccr_controller_v4.h"

#ifdef CCR_USE_V4_WEIGHTS_HEADER
#include "ccr_weights_f32.h"
#else
#include "ccr_weights_seed90001.h"
#endif

#ifndef CCR_V4_PROF_NOW
#define CCR_V4_PROF_NOW() ((uint32_t)0u)
#else
extern uint32_t CCR_V4_PROF_NOW(void);
#endif

#include <math.h>
#include <string.h>

#define CCR_J_AXIS       16.6666666667f
#define CCR_ROTOR_J      0.0149f
#define CCR_TAU_LIM      0.15f
#define CCR_H_LIM        6.0f
#define CCR_TAU_C        0.1f
#define CCR_M_LIM        2.0f
#define CCR_KP           0.4968599999999992f
#define CCR_KD           6.04311260858781f
#define CCR_MAX_SLEW     0.08063808033421303f
#define CCR_MAX_TAU_REQ  0.45f
#define CCR_ESO_DIST_LIM 0.12f
#define CCR_EPS_G        0.015f

static const float s_mode_trust[5] = {1.0f, 0.6f, 0.85f, 0.0f, 0.5f};

static int vec3_isfinite(const float v[3]) {
    return isfinite(v[0]) && isfinite(v[1]) && isfinite(v[2]);
}

static int vec4_isfinite(const float v[4]) {
    return isfinite(v[0]) && isfinite(v[1]) && isfinite(v[2]) && isfinite(v[3]);
}

static void mat2_sym_update_rls(
    float P[2][2],
    float *g_hat,
    float *b_hat,
    float *res_ema,
    int32_t *dead_cnt,
    float *unexc_t,
    float u_eff,
    float tau_meas,
    float dt_f,
    float exc_thresh,
    float q_gain,
    float q_bias,
    float lam,
    float meas_noise,
    float tau_lim
) {
    int excited = (fabsf(u_eff) >= exc_thresh) ? 1 : 0;
    *unexc_t = excited ? 0.0f : (*unexc_t + dt_f);

    float pred = u_eff * (*g_hat) + (*b_hat);
    float resid = tau_meas - pred;
    *res_ema = 0.8f * (*res_ema) + 0.2f * fabsf(resid);

    int dead_sig = (excited && fabsf(tau_meas) < 0.015f * tau_lim &&
                    fabsf(u_eff + (*b_hat)) > 0.12f * tau_lim) ? 1 : 0;
    *dead_cnt = dead_sig ? (*dead_cnt + 1) : 0;

    float phi[2];
    if (*dead_cnt >= 3) {
        phi[0] = u_eff;
        phi[1] = 0.0f;
        *b_hat *= 0.85f;
    } else if (excited) {
        phi[0] = u_eff;
        phi[1] = 1.0f;
    } else {
        phi[0] = 0.0f;
        phi[1] = 1.0f;
    }

    float p_phi[2] = {
        P[0][0] * phi[0] + P[0][1] * phi[1],
        P[1][0] * phi[0] + P[1][1] * phi[1]
    };
    float denom = phi[0] * p_phi[0] + phi[1] * p_phi[1];
    float p_pred[2][2] = {{P[0][0], P[0][1]}, {P[1][0], P[1][1]}};
    if (denom > 1e-18f && lam < 1.0f) {
        float c = (1.0f - lam) / (lam * denom);
        p_pred[0][0] += c * p_phi[0] * p_phi[0];
        p_pred[0][1] += c * p_phi[0] * p_phi[1];
        p_pred[1][0] += c * p_phi[1] * p_phi[0];
        p_pred[1][1] += c * p_phi[1] * p_phi[1];
    }
    if (excited) {
        p_pred[0][0] += q_gain;
    }
    p_pred[1][1] += q_bias;
    if (p_pred[0][0] > 0.25f) p_pred[0][0] = 0.25f;
    float max_b_var = (0.5f * tau_lim) * (0.5f * tau_lim);
    if (p_pred[1][1] > max_b_var) p_pred[1][1] = max_b_var;

    if (fabsf(resid) > 0.16f * tau_lim && excited) {
        p_pred[0][0] += 0.08f;
        if (p_pred[0][0] > 0.25f) p_pred[0][0] = 0.25f;
        p_pred[1][1] += (0.15f * tau_lim) * (0.15f * tau_lim);
        if (p_pred[1][1] > max_b_var) p_pred[1][1] = max_b_var;
    }

    float r_var = meas_noise * meas_noise;
    float pp0 = p_pred[0][0] * phi[0] + p_pred[0][1] * phi[1];
    float pp1 = p_pred[1][0] * phi[0] + p_pred[1][1] * phi[1];
    float s_val = phi[0] * pp0 + phi[1] * pp1 + r_var;
    float k[2] = {pp0 / s_val, pp1 / s_val};

    *g_hat = ccr_clampf(*g_hat + k[0] * resid, 0.0f, 1.25f);
    *b_hat = ccr_clampf(*b_hat + k[1] * resid, -tau_lim, tau_lim);

    float ikh[2][2] = {
        {1.0f - k[0] * phi[0], -k[0] * phi[1]},
        {-k[1] * phi[0], 1.0f - k[1] * phi[1]}
    };
    float tmp[2][2];
    for (int r = 0; r < 2; ++r) {
        for (int c = 0; c < 2; ++c) {
            tmp[r][c] = ikh[r][0] * p_pred[0][c] + ikh[r][1] * p_pred[1][c];
        }
    }
    float p_upd[2][2];
    for (int r = 0; r < 2; ++r) {
        for (int c = 0; c < 2; ++c) {
            p_upd[r][c] = tmp[r][0] * ikh[c][0] + tmp[r][1] * ikh[c][1] + k[r] * k[c] * r_var;
        }
    }
    P[0][0] = p_upd[0][0];
    P[1][1] = p_upd[1][1];
    P[0][1] = 0.5f * (p_upd[0][1] + p_upd[1][0]);
    P[1][0] = P[0][1];
}

void ccr_v4_init(ccr_controller_v4_t *ctrl, uint8_t zero_residual, uint8_t int8_actor) {
    memset(ctrl, 0, sizeof(*ctrl));
    ctrl->zero_residual = zero_residual ? 1u : 0u;
    ctrl->int8_actor = int8_actor ? 1u : 0u;
    float q0[4] = {1.0f, 0.0f, 0.0f, 0.0f};
    float w0[3] = {0.0f, 0.0f, 0.0f};
    ccr_v4_reset(ctrl, q0, w0, 0.0f);
}

void ccr_v4_reset(
    ccr_controller_v4_t *ctrl,
    const float q_ib_init[4],
    const float omega_init[3],
    float time_s
) {
    uint8_t zr = ctrl->zero_residual;
    uint8_t i8 = ctrl->int8_actor;
    memset(&ctrl->state, 0, sizeof(ctrl->state));
    ctrl->zero_residual = zr;
    ctrl->int8_actor = i8;
    ccr_state_v4_t *s = &ctrl->state;

    for (int i = 0; i < 4; ++i) s->q_est[i] = q_ib_init[i];
    ccr_quat_norm(s->q_est);
    ccr_vec3_copy(s->omega_est, omega_init);
    for (int i = 0; i < 3; ++i) {
        s->P_mekf[i][i] = 0.02f * 0.02f;
        s->P_mekf[i + 3][i + 3] = 0.002f * 0.002f;
    }
    s->last_st_update_t = time_s;
    s->last_gyro_valid_t = time_s;

    float init_b_std = 0.015f * CCR_TAU_LIM;
    for (int i = 0; i < 3; ++i) {
        s->rls_theta[i][0] = 1.0f;
        s->rls_theta[i][1] = 0.0f;
        s->rls_P[i][0][0] = 0.05f * 0.05f;
        s->rls_P[i][1][1] = init_b_std * init_b_std;
    }
    s->last_rls_valid_t = 0.0f;
    s->sup_mode = CCR_MODE_M0_NOMINAL;
}

static void ccr_actor_forward(const float obs[CCR_OBS_DIM], float out_norm[CCR_ACTION_DIM]) {
    float h1[CCR_H1_DIM];
    float h2[CCR_H2_DIM];
    for (int i = 0; i < CCR_H1_DIM; ++i) {
        float acc = ccr_w_b1[i];
        for (int j = 0; j < CCR_OBS_DIM; ++j) {
            acc += obs[j] * ccr_w_w1[i][j];
        }
        h1[i] = (acc > 0.0f) ? acc : 0.0f;
    }
    for (int i = 0; i < CCR_H2_DIM; ++i) {
        float acc = ccr_w_b2[i];
        for (int j = 0; j < CCR_H1_DIM; ++j) {
            acc += h1[j] * ccr_w_w2[i][j];
        }
        h2[i] = (acc > 0.0f) ? acc : 0.0f;
    }
    for (int i = 0; i < CCR_ACTION_DIM; ++i) {
        float acc = ccr_w_bm[i];
        for (int j = 0; j < CCR_H2_DIM; ++j) {
            acc += h2[j] * ccr_w_wm[i][j];
        }
        out_norm[i] = ccr_clampf(tanhf(acc), -1.0f, 1.0f);
    }
}

void ccr_v4_step(
    ccr_controller_v4_t *ctrl,
    const ccr_meas_v4_t *m,
    ccr_v4_step_out_t *step_out
) {
    uint32_t t_step0 = CCR_V4_PROF_NOW();
    ccr_state_v4_t *s = &ctrl->state;
    ccr_cmd_t *out = &step_out->cmd;
    float dt_f = (m->dt_s > 1e-4f) ? m->dt_s : 1e-4f;
    float t = m->time_s;

    /* 1. MEKF Update */
    uint32_t t0 = CCR_V4_PROF_NOW();
    int gyro_ok = ((m->valid_mask & CCR_VALID_GYRO) && vec3_isfinite(m->gyro_rad_s)) ? 1 : 0;
    float st_norm = sqrtf(m->st_q_ib[0]*m->st_q_ib[0] + m->st_q_ib[1]*m->st_q_ib[1] +
                          m->st_q_ib[2]*m->st_q_ib[2] + m->st_q_ib[3]*m->st_q_ib[3]);
    int st_ok = ((m->valid_mask & CCR_VALID_ST) && vec4_isfinite(m->st_q_ib) && st_norm > 1e-6f) ? 1 : 0;
    int mag_ok = ((m->valid_mask & CCR_VALID_MAG) && vec3_isfinite(m->mag_body_t)) ? 1 : 0;

    if (gyro_ok) {
        float omega_hat[3], rv_step[3], q_step[4], q_next[4];
        for (int i = 0; i < 3; ++i) {
            omega_hat[i] = m->gyro_rad_s[i] - s->b_est[i];
            s->omega_est[i] = omega_hat[i];
            rv_step[i] = omega_hat[i] * dt_f;
        }
        s->last_gyro_valid_t = t;
        ccr_quat_from_rotvec(rv_step, q_step);
        ccr_quat_mul(s->q_est, q_step, q_next);
        ccr_quat_norm(q_next);
        for (int i = 0; i < 4; ++i) s->q_est[i] = q_next[i];

        float F[6][6], F2[6][6], Phi[6][6], PPhiT[6][6];
        memset(F, 0, sizeof(F));
        F[0][1] = omega_hat[2];  F[0][2] = -omega_hat[1];
        F[1][0] = -omega_hat[2]; F[1][2] = omega_hat[0];
        F[2][0] = omega_hat[1];  F[2][1] = -omega_hat[0];
        F[0][3] = -1.0f; F[1][4] = -1.0f; F[2][5] = -1.0f;
        ccr_mat6_mul(F, F, F2);
        float dt2 = dt_f * dt_f;
        for (int r = 0; r < 6; ++r) {
            for (int c = 0; c < 6; ++c) {
                Phi[r][c] = ((r == c) ? 1.0f : 0.0f) + F[r][c] * dt_f + 0.5f * F2[r][c] * dt2;
            }
        }
        ccr_mat6_mul(Phi, s->P_mekf, PPhiT);
        ccr_mat6_mul_bt(PPhiT, Phi, s->P_mekf);

        float sv2 = 3e-4f * 3e-4f;
        float su2 = 3e-5f * 3e-5f;
        float q_aa = sv2 * dt2 + (1.0f / 3.0f) * su2 * dt2 * dt_f;
        float q_ab = -0.5f * su2 * dt2;
        float q_bb = su2 * dt_f;
        for (int i = 0; i < 3; ++i) {
            s->P_mekf[i][i] += q_aa;
            s->P_mekf[i][i + 3] += q_ab;
            s->P_mekf[i + 3][i] += q_ab;
            s->P_mekf[i + 3][i + 3] += q_bb;
        }
    } else {
        float rv_step[3], q_step[4], q_next[4];
        for (int i = 0; i < 3; ++i) rv_step[i] = s->omega_est[i] * dt_f;
        ccr_quat_from_rotvec(rv_step, q_step);
        ccr_quat_mul(s->q_est, q_step, q_next);
        ccr_quat_norm(q_next);
        for (int i = 0; i < 4; ++i) s->q_est[i] = q_next[i];
        float pa = (0.05f * dt_f) * (0.05f * dt_f);
        float pb = (0.01f * dt_f) * (0.01f * dt_f);
        for (int i = 0; i < 3; ++i) {
            s->P_mekf[i][i] += pa;
            s->P_mekf[i + 3][i + 3] += pb;
        }
    }

    float innov_norm = 0.0f;
    int rejected = 0;
    if (st_ok) {
        float q_st[4] = {m->st_q_ib[0], m->st_q_ib[1], m->st_q_ib[2], m->st_q_ib[3]};
        ccr_quat_norm(q_st);
        float qc[4], qi[4], y[3];
        ccr_quat_conj(s->q_est, qc);
        ccr_quat_mul(qc, q_st, qi);
        ccr_quat_canon(qi);
        ccr_quat_err_rotvec(qi, y);

        float age_pos = (m->st_age_s > 0.0f) ? m->st_age_s : 0.0f;
        float r_diag = (6e-4f * 6e-4f) * (1.0f + 2.0f * age_pos);
        float S[3][3], Sinv[3][3], s_inv_y[3];
        for (int r = 0; r < 3; ++r) {
            for (int c = 0; c < 3; ++c) {
                S[r][c] = s->P_mekf[r][c] + ((r == c) ? r_diag : 0.0f);
            }
        }
        float maha2;
        if (ccr_mat3_solve(S, y, s_inv_y) == 0) {
            maha2 = ccr_vec3_dot(y, s_inv_y);
            innov_norm = sqrtf(maha2 > 0.0f ? maha2 : 0.0f);
        } else {
            maha2 = 1e30f;
            innov_norm = 50.0f;
        }
        float min_inn = (innov_norm < 50.0f) ? innov_norm : 50.0f;
        s->innov_ema = 0.75f * s->innov_ema + 0.25f * min_inn;

        int st_kin_ok = 0;
        if (s->has_prev_st) {
            float rvp[3], qp[4], qps[4], qp_c[4], qdiff[4], dvec[3];
            for (int i = 0; i < 3; ++i) rvp[i] = s->omega_est[i] * dt_f;
            ccr_quat_from_rotvec(rvp, qp);
            ccr_quat_mul(s->prev_st_q, qp, qps);
            ccr_quat_norm(qps);
            ccr_quat_conj(qps, qp_c);
            ccr_quat_mul(qp_c, q_st, qdiff);
            ccr_quat_canon(qdiff);
            ccr_quat_err_rotvec(qdiff, dvec);
            st_kin_ok = (ccr_vec3_norm(dvec) < 0.04f) ? 1 : 0;
        }
        for (int i = 0; i < 4; ++i) s->prev_st_q[i] = q_st[i];
        s->has_prev_st = 1u;

        float innov_ang = ccr_vec3_norm(y);
        int stale_outage = ((t - s->last_st_update_t) > 2.0f) ? 1 : 0;
        if (maha2 > 25.0f && st_kin_ok && stale_outage && innov_ang < 0.45f) {
            s->consistent_reacq_count += 1;
        } else {
            s->consistent_reacq_count = 0;
        }
        int reacquire = (s->consistent_reacq_count >= 3) ? 1 : 0;
        if (reacquire) {
            float a2 = (innov_ang > 0.05f ? innov_ang : 0.05f);
            a2 *= a2;
            for (int r = 0; r < 3; ++r) {
                for (int c = 0; c < 3; ++c) {
                    s->P_mekf[r][c + 3] = 0.0f;
                    s->P_mekf[r + 3][c] = 0.0f;
                }
                s->P_mekf[r][r] += a2;
                s->P_mekf[r + 3][r + 3] += 0.005f * 0.005f;
            }
            for (int r = 0; r < 3; ++r)
                for (int c = 0; c < 3; ++c)
                    S[r][c] = s->P_mekf[r][c] + ((r == c) ? r_diag : 0.0f);
        }

        if ((maha2 <= 25.0f || reacquire || !gyro_ok) && (ccr_mat3_inv(S, Sinv) == 0)) {
            float K[6][3];
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 3; ++c) {
                    K[r][c] = s->P_mekf[r][0]*Sinv[0][c] + s->P_mekf[r][1]*Sinv[1][c] + s->P_mekf[r][2]*Sinv[2][c];
                }
            }
            float dx[6];
            for (int r = 0; r < 6; ++r) dx[r] = K[r][0]*y[0] + K[r][1]*y[1] + K[r][2]*y[2];
            float q_dx[4], q_nx[4];
            ccr_quat_from_rotvec(dx, q_dx);
            ccr_quat_mul(s->q_est, q_dx, q_nx);
            ccr_quat_norm(q_nx);
            for (int i = 0; i < 4; ++i) s->q_est[i] = q_nx[i];
            for (int i = 0; i < 3; ++i) s->b_est[i] += dx[i + 3];

            float IKH[6][6], tmpP[6][6], Pnew[6][6];
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 6; ++c) {
                    float kh = (c < 3) ? K[r][c] : 0.0f;
                    IKH[r][c] = ((r == c) ? 1.0f : 0.0f) - kh;
                }
            }
            ccr_mat6_mul(IKH, s->P_mekf, tmpP);
            ccr_mat6_mul_bt(tmpP, IKH, Pnew);
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 6; ++c) {
                    Pnew[r][c] += r_diag * (K[r][0]*K[c][0] + K[r][1]*K[c][1] + K[r][2]*K[c][2]);
                }
            }
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 6; ++c) {
                    s->P_mekf[r][c] = 0.5f * (Pnew[r][c] + Pnew[c][r]);
                }
            }
            s->last_st_update_t = t - age_pos;
            s->consecutive_rejects = 0;
            s->consistent_reacq_count = 0;
            if (!gyro_ok) {
                float ddt = (dt_f > 1e-3f) ? dt_f : 1e-3f;
                for (int i = 0; i < 3; ++i) s->omega_est[i] = 0.8f * s->omega_est[i] + 0.2f * (y[i] / ddt);
            }
        } else {
            rejected = 1;
            s->consecutive_rejects += 1;
        }
    }

    float data_age_s = (t > s->last_st_update_t) ? (t - s->last_st_update_t) : 0.0f;
    int blackout = ((!gyro_ok && !st_ok) || (data_age_s > 120.0f && !gyro_ok)) ? 1 : 0;
    int est_valid = (!blackout && vec4_isfinite(s->q_est) && vec3_isfinite(s->omega_est)) ? 1 : 0;
    float att_var_sum = 0.0f;
    for (int i = 0; i < 3; ++i) {
        float v = (s->P_mekf[i][i] > 0.0f) ? s->P_mekf[i][i] : 0.0f;
        att_var_sum += v;
    }
    float att_std_rms = sqrtf(att_var_sum / 3.0f);
    float gamma_obs = 0.0f;
    if (est_valid) {
        int st_acc = (st_ok && !rejected) ? 1 : 0;
        if (gyro_ok || st_acc) {
            float f_cov = expf(-fmaxf(0.0f, att_std_rms - 0.003f) / 0.025f);
            float f_age = expf(-fmaxf(0.0f, data_age_s - 0.6f) / 6.0f);
            float f_inn = expf(-fmaxf(0.0f, s->innov_ema - 3.5f) / 8.0f);
            float f_sens = (gyro_ok && st_acc) ? 1.0f : (gyro_ok ? 0.65f : 0.35f);
            gamma_obs = ccr_clampf(f_cov * f_age * f_inn * f_sens, 0.0f, 1.0f);
        }
    }
    uint32_t t1 = CCR_V4_PROF_NOW();
    step_out->block_time[0] = (uint32_t)(t1 - t0);

    /* 2. Kulhavy Online RLS Capability Estimator */
    uint8_t rw_valid[3] = {
        ((m->valid_mask & CCR_VALID_RW0) && isfinite(m->rw_speed_rad_s[0])) ? 1u : 0u,
        ((m->valid_mask & CCR_VALID_RW1) && isfinite(m->rw_speed_rad_s[1])) ? 1u : 0u,
        ((m->valid_mask & CCR_VALID_RW2) && isfinite(m->rw_speed_rad_s[2])) ? 1u : 0u
    };
    int any_rw_valid = (rw_valid[0] || rw_valid[1] || rw_valid[2]) && vec3_isfinite(m->rw_speed_rad_s);
    if (any_rw_valid) s->last_rls_valid_t = t;

    if (s->has_last_cmd && s->has_prev_rw_speed && any_rw_valid) {
        float u_cmd[3], u_avg[3];
        float decay = expf(-dt_f / CCR_TAU_C);
        float c_lag = (CCR_TAU_C / dt_f) * (1.0f - decay);
        for (int i = 0; i < 3; ++i) {
            u_cmd[i] = ccr_clampf(s->last_cmd_rw[i], -CCR_TAU_LIM, CCR_TAU_LIM);
            u_avg[i] = u_cmd[i] + (s->pred_tau_lag[i] - u_cmd[i]) * c_lag;
            s->pred_tau_lag[i] = u_cmd[i] + (s->pred_tau_lag[i] - u_cmd[i]) * decay;
        }
        float wall_tol = 0.003f * CCR_H_LIM;
        for (int i = 0; i < 3; ++i) {
            if (!rw_valid[i]) {
                s->rls_P[i][0][0] = fminf(0.25f, s->rls_P[i][0][0] + 0.01f);
                continue;
            }
            float h_now = CCR_ROTOR_J * m->rw_speed_rad_s[i];
            float h_prev = CCR_ROTOR_J * s->prev_rw_speed[i];
            if (fabsf(h_now) >= CCR_H_LIM - wall_tol && fabsf(h_prev) >= CCR_H_LIM - wall_tol) {
                continue;
            }
            float tau_meas = -CCR_ROTOR_J * (m->rw_speed_rad_s[i] - s->prev_rw_speed[i]) / dt_f;
            mat2_sym_update_rls(
                s->rls_P[i],
                &s->rls_theta[i][0],
                &s->rls_theta[i][1],
                &s->rls_residual_ema[i],
                &s->dead_count[i],
                &s->unexcited_time_s[i],
                u_avg[i],
                tau_meas,
                dt_f,
                0.0075f,
                1.5e-4f,
                0.0015f * 0.0015f,
                0.96f,
                0.006f,
                CCR_TAU_LIM
            );
        }
    }
    if (any_rw_valid) {
        ccr_vec3_copy(s->prev_rw_speed, m->rw_speed_rad_s);
        s->has_prev_rw_speed = 1u;
    }

    int cap_stale = ((t - s->last_rls_valid_t) > 5.0f) ? 1 : 0;
    int cap_valid = (any_rw_valid && !cap_stale) ? 1 : 0;

    float g_hat[3], b_hat[3], pos_cap[3], neg_cap[3], m_dir[3];
    float cap_conf_sum = 0.0f;
    float b_cons[3][3] = {{0}};
    for (int i = 0; i < 3; ++i) {
        g_hat[i] = s->rls_theta[i][0];
        b_hat[i] = s->rls_theta[i][1];
        float g_std = sqrtf(fmaxf(0.0f, s->rls_P[i][0][0]));
        float b_std = sqrtf(fmaxf(0.0f, s->rls_P[i][1][1]));
        float g_min = ccr_clampf(g_hat[i] - 2.0f * g_std, 0.0f, 1.0f);
        float b_bnd = fminf(CCR_TAU_LIM, 2.0f * b_std);
        float h_i = rw_valid[i] ? (CCR_ROTOR_J * m->rw_speed_rad_s[i]) : 0.0f;
        float pf = (h_i < -CCR_H_LIM + 0.24f) ? ccr_clampf((CCR_H_LIM + h_i) / 0.24f, 0.0f, 1.0f) : 1.0f;
        float nf = (h_i > CCR_H_LIM - 0.24f) ? ccr_clampf((CCR_H_LIM - h_i) / 0.24f, 0.0f, 1.0f) : 1.0f;
        pos_cap[i] = CCR_TAU_LIM * g_hat[i] * pf;
        neg_cap[i] = CCR_TAU_LIM * g_hat[i] * nf;

        float rn = s->rls_residual_ema[i] / CCR_TAU_LIM;
        float ci = expf(-g_std / 0.20f) * expf(-fmaxf(0.0f, rn - 0.07f) / 0.25f);
        if (s->unexcited_time_s[i] > 10.0f && g_hat[i] > 0.5f) ci = fminf(ci, 0.85f);
        if (!rw_valid[i] || cap_stale) ci = 0.0f;
        cap_conf_sum += ccr_clampf(ci, 0.0f, 1.0f);

        if (rw_valid[i] && !cap_stale) {
            float ratio = (g_hat[i] > 1e-6f) ? fminf(1.0f, g_min / g_hat[i]) : 0.0f;
            float hc = fminf(fmaxf(0.0f, pos_cap[i] * ratio - b_bnd), fmaxf(0.0f, neg_cap[i] * ratio - b_bnd));
            m_dir[i] = ccr_clampf(hc / CCR_TAU_LIM, 0.0f, 1.0f);
            b_cons[i][i] = g_min;
        } else {
            m_dir[i] = 0.0f;
        }
    }
    float cap_conf = cap_valid ? ccr_clampf(cap_conf_sum / 3.0f, 0.0f, 1.0f) : 0.0f;
    int eff_rank = 0;
    for (int i = 0; i < 3; ++i) if (b_cons[i][i] > 0.05f) eff_rank++;
    uint32_t t2 = CCR_V4_PROF_NOW();
    step_out->block_time[1] = (uint32_t)(t2 - t1);

    /* 3. Reference Attitude Error, ESO + LQR Backbone & Underactuated Latch */
    float wheel_h_est[3];
    for (int i = 0; i < 3; ++i) wheel_h_est[i] = CCR_ROTOR_J * m->rw_speed_rad_s[i];
    float q_ir[4] = {m->ref_q_ir[0], m->ref_q_ir[1], m->ref_q_ir[2], m->ref_q_ir[3]};
    ccr_quat_norm(q_ir);
    float q_ir_c[4], q_rb[4], rotvec_err[3], R_rb[3][3], omega_ref_b[3], omega_err[3];
    ccr_quat_conj(q_ir, q_ir_c);
    ccr_quat_mul(q_ir_c, s->q_est, q_rb);
    ccr_quat_canon(q_rb);
    ccr_quat_err_rotvec(q_rb, rotvec_err);
    float ang_err = 2.0f * acosf(ccr_clampf(fabsf(q_rb[0]), 0.0f, 1.0f));
    ccr_quat_to_dcm(q_rb, R_rb);
    for (int i = 0; i < 3; ++i) {
        omega_ref_b[i] = R_rb[0][i]*m->ref_omega_r[0] + R_rb[1][i]*m->ref_omega_r[1] + R_rb[2][i]*m->ref_omega_r[2];
        omega_err[i] = s->omega_est[i] - omega_ref_b[i];
    }
    float rate_err_norm = ccr_vec3_norm(omega_err);

    float dec_eso = expf(-dt_f / CCR_TAU_C);
    float c_eso = (CCR_TAU_C / dt_f) * (1.0f - dec_eso);
    float tau_avg[3];
    for (int i = 0; i < 3; ++i) {
        tau_avg[i] = s->last_allocated_tau[i] + (s->eso_tau_lag[i] - s->last_allocated_tau[i]) * c_eso;
        s->eso_tau_lag[i] = s->last_allocated_tau[i] + (s->eso_tau_lag[i] - s->last_allocated_tau[i]) * dec_eso;
    }
    if (!est_valid || !vec3_isfinite(s->omega_est)) {
        float sc = expf(-0.5f * dt_f);
        for (int i = 0; i < 3; ++i) s->eso_d_hat[i] *= sc;
    } else if (!s->eso_initialized) {
        ccr_vec3_copy(s->eso_omega_hat, s->omega_est);
        ccr_vec3_zero(s->eso_d_hat);
        s->eso_initialized = 1u;
    } else if (gamma_obs < 0.35f) {
        ccr_vec3_copy(s->eso_omega_hat, s->omega_est);
        float sc = expf(-0.2f * dt_f);
        for (int i = 0; i < 3; ++i) s->eso_d_hat[i] *= sc;
    } else {
        float err_e[3], h_tot_e[3], gyro_e[3], domega_h[3], dd_h[3];
        for (int i = 0; i < 3; ++i) {
            err_e[i] = s->omega_est[i] - s->eso_omega_hat[i];
            h_tot_e[i] = CCR_J_AXIS * s->eso_omega_hat[i] + wheel_h_est[i];
        }
        ccr_vec3_cross(s->eso_omega_hat, h_tot_e, gyro_e);
        for (int i = 0; i < 3; ++i) {
            domega_h[i] = (tau_avg[i] - gyro_e[i] + s->eso_d_hat[i]) / CCR_J_AXIS + 1.5f * err_e[i];
            dd_h[i] = 0.5625f * (CCR_J_AXIS * err_e[i]) - 0.02f * s->eso_d_hat[i];
            s->eso_omega_hat[i] += domega_h[i] * dt_f;
            s->eso_d_hat[i] = ccr_clampf(s->eso_d_hat[i] + dd_h[i] * dt_f, -CCR_ESO_DIST_LIM, CCR_ESO_DIST_LIM);
        }
    }
    uint32_t t3 = CCR_V4_PROF_NOW();
    step_out->block_time[2] = (uint32_t)(t3 - t2);

    float kp_s = ccr_clampf(0.45f + 0.55f * gamma_obs, 0.45f, 1.0f);
    float kd_s = ccr_clampf(0.85f + 0.15f * gamma_obs, 0.85f, 1.0f);
    float kp_eff = kp_s * CCR_KP, kd_eff = kd_s * CCR_KD;
    float tau_p[3], w_des[3], h_tot_b[3], tau_ff[3], tau_lqr[3];
    for (int i = 0; i < 3; ++i) tau_p[i] = -kp_eff * rotvec_err[i];
    for (int i = 0; i < 3; ++i) w_des[i] = tau_p[i] / kd_eff;
    float wd_norm = ccr_vec3_norm(w_des);
    if (wd_norm > CCR_MAX_SLEW) {
        float sc = CCR_MAX_SLEW / wd_norm;
        for (int i = 0; i < 3; ++i) tau_p[i] = kd_eff * (w_des[i] * sc);
    }
    for (int i = 0; i < 3; ++i) h_tot_b[i] = CCR_J_AXIS * s->omega_est[i] + wheel_h_est[i];
    ccr_vec3_cross(s->omega_est, h_tot_b, tau_ff);
    for (int i = 0; i < 3; ++i) tau_lqr[i] = tau_p[i] - kd_eff * omega_err[i] + tau_ff[i];
    float tl_n = ccr_vec3_norm(tau_lqr);
    if (tl_n > CCR_MAX_TAU_REQ) {
        float sc = CCR_MAX_TAU_REQ / tl_n;
        for (int i = 0; i < 3; ++i) tau_lqr[i] *= sc;
    }

    int has_det_ua = 0;
    float det_axis[3] = {0.0f, 0.0f, 0.0f};
    if (cap_valid) {
        float b_eff_d[3][3] = {{0}};
        for (int i = 0; i < 3; ++i) b_eff_d[i][i] = rw_valid[i] ? ccr_clampf(g_hat[i], 0.0f, 1.0f) : 0.0f;
        float min_sv = 0.0f;
        ccr_min_sv_3x3(b_eff_d, &min_sv, det_axis);
        if (min_sv < 0.08f) {
            int max_idx = 0;
            for (int i = 1; i < 3; ++i) if (fabsf(det_axis[i]) > fabsf(det_axis[max_idx])) max_idx = i;
            if (det_axis[max_idx] < 0.0f) for (int i = 0; i < 3; ++i) det_axis[i] = -det_axis[i];
            float dn = ccr_vec3_norm(det_axis);
            if (dn > 1e-12f) for (int i = 0; i < 3; ++i) det_axis[i] /= dn;
            has_det_ua = 1;
        }
    }
    if (has_det_ua) {
        s->underactuated_count += 1;
        s->underactuated_clear_count = 0;
        if (s->has_underactuated_axis || s->underactuated_count >= 5) {
            ccr_vec3_copy(s->underactuated_axis, det_axis);
            s->has_underactuated_axis = 1u;
        }
    } else {
        s->underactuated_count = 0;
        if (s->has_underactuated_axis) {
            s->underactuated_clear_count += 1;
            if (s->underactuated_clear_count >= 2) {
                s->has_underactuated_axis = 0u;
                s->underactuated_clear_count = 0;
            }
        }
    }

    float tau_base[3];
    if (s->has_underactuated_axis) {
        float dd = ccr_vec3_dot(s->eso_d_hat, s->underactuated_axis);
        for (int i = 0; i < 3; ++i) tau_base[i] = tau_lqr[i] - (s->eso_d_hat[i] - dd * s->underactuated_axis[i]);
        float tau_mtq_typ = CCR_M_LIM * 3.5e-5f;
        float a_brk = 0.30f * (tau_mtq_typ / CCR_J_AXIS);
        float th_d = ccr_vec3_dot(rotvec_err, s->underactuated_axis);
        float om_d = ccr_vec3_dot(omega_err, s->underactuated_axis);
        float om_max = fminf(0.015f, sqrtf(2.0f * a_brk * 0.6f));
        float om_lin = sqrtf(2.0f * a_brk * 0.04f);
        float om_des_d = (fabsf(th_d) <= 0.04f)
            ? -(om_lin / 0.04f) * th_d
            : -copysignf(fminf(om_max, sqrtf(2.0f * a_brk * fabsf(th_d))), th_d);
        float k_d_mag = tau_mtq_typ / fmaxf(0.00018f, 0.25f * om_lin);
        float g_ff_d = ccr_vec3_dot(tau_ff, s->underactuated_axis);
        float tau_d_m = ccr_clampf(-k_d_mag * (om_d - om_des_d) + g_ff_d, -4.0f * tau_mtq_typ, 4.0f * tau_mtq_typ);
        float tb_d = ccr_vec3_dot(tau_base, s->underactuated_axis);
        for (int i = 0; i < 3; ++i) tau_base[i] += (tau_d_m - tb_d) * s->underactuated_axis[i];
    } else {
        for (int i = 0; i < 3; ++i) tau_base[i] = tau_lqr[i] - s->eso_d_hat[i];
    }
    float tb_n = ccr_vec3_norm(tau_base);
    if (tb_n > CCR_MAX_TAU_REQ) {
        float sc = CCR_MAX_TAU_REQ / tb_n;
        for (int i = 0; i < 3; ++i) tau_base[i] *= sc;
    }
    uint32_t t4 = CCR_V4_PROF_NOW();
    step_out->block_time[3] = (uint32_t)(t4 - t3);

    /* 4. Symptoms */
    int rw_all_v = (rw_valid[0] && rw_valid[1] && rw_valid[2]) ? 1 : 0;
    if (s->has_last_cmd && s->sym_has_prev_rw && rw_all_v) {
        float u_exp_t[3];
        for (int i = 0; i < 3; ++i) {
            float uc = ccr_clampf(s->last_cmd_rw[i], -CCR_TAU_LIM, CCR_TAU_LIM);
            u_exp_t[i] = cap_valid ? (g_hat[i] * uc + b_hat[i]) : uc;
            float uea = u_exp_t[i] + (s->sym_expected_tau_rw[i] - u_exp_t[i]) * c_eso;
            s->sym_expected_tau_rw[i] = u_exp_t[i] + (s->sym_expected_tau_rw[i] - u_exp_t[i]) * dec_eso;
            float tm = -CCR_ROTOR_J * (m->rw_speed_rad_s[i] - s->sym_prev_rw_speed[i]) / dt_f;
            float rn = fabsf(uea - tm) / CCR_TAU_LIM;
            s->sym_resid_ema[i] = 0.75f * s->sym_resid_ema[i] + 0.25f * ccr_clampf(rn, 0.0f, 2.0f);
        }
    }
    if (rw_all_v) {
        ccr_vec3_copy(s->sym_prev_rw_speed, m->rw_speed_rad_s);
        s->sym_has_prev_rw = 1u;
    }
    if (s->has_last_cmd) {
        float df[3] = {s->last_cmd_tau_req[0] - s->last_cmd_tau_alloc[0],
                       s->last_cmd_tau_req[1] - s->last_cmd_tau_alloc[1],
                       s->last_cmd_tau_req[2] - s->last_cmd_tau_alloc[2]};
        float di = ccr_vec3_norm(df) / CCR_TAU_LIM;
        if (isfinite(di)) s->sym_deficit_ema = 0.75f * s->sym_deficit_ema + 0.25f * fminf(di, 3.0f);
    }

    float max_res = fmaxf(s->sym_resid_ema[0], fmaxf(s->sym_resid_ema[1], s->sym_resid_ema[2]));
    float min_margin = cap_valid ? fminf(m_dir[0], fminf(m_dir[1], m_dir[2])) : 0.0f;
    float deg_ind = fmaxf(ccr_clampf(1.0f - min_margin, 0.0f, 1.0f), max_res);

    if (est_valid && gamma_obs >= 0.5f && vec3_isfinite(s->eso_d_hat)) {
        for (int i = 0; i < 3; ++i) s->sym_dist_ema[i] = 0.94f * s->sym_dist_ema[i] + 0.06f * s->eso_d_hat[i];
    }

    float b_nom_m[3][3] = {{0}};
    float min_nom_sv = 0.0f;
    if (cap_valid) {
        float dummy_u[3];
        for (int i = 0; i < 3; ++i) b_nom_m[i][i] = rw_valid[i] ? ccr_clampf(g_hat[i], 0.0f, 1.0f) : 0.0f;
        ccr_min_sv_3x3(b_nom_m, &min_nom_sv, dummy_u);
    }

    float b_use[3] = {mag_ok ? m->mag_body_t[0] : 0.0f, mag_ok ? m->mag_body_t[1] : 0.0f, mag_ok ? m->mag_body_t[2] : 0.0f};
    float mtq_caps[3] = {0.0f, 0.0f, 0.0f};
    float min_tm = -1.0f;
    if (cap_valid) {
        int inc_dist = (ang_err > 0.025f && ang_err < 0.35f && rate_err_norm < 0.06f) ? 1 : 0;
        min_tm = 1.0f;
        for (int i = 0; i < 3; ++i) {
            if (!rw_valid[i]) {
                min_tm = -1.0f;
                continue;
            }
            float mc = 0.0f;
            if (mag_ok) {
                for (int j = 0; j < 3; ++j) {
                    float ej[3] = {0.0f, 0.0f, 0.0f}, tv[3];
                    ej[j] = 1.0f;
                    ccr_vec3_cross(ej, b_use, tv);
                    mc += fabsf(tv[i] * CCR_M_LIM);
                }
            }
            mtq_caps[i] = mc;
            float tn = CCR_TAU_LIM * ccr_clampf(g_hat[i], 0.0f, 1.0f);
            float d_i = inc_dist ? s->sym_dist_ema[i] : 0.0f;
            float axm = (tn - fabsf(b_hat[i] + d_i) + mc) / CCR_TAU_LIM;
            if (axm < min_tm) min_tm = axm;
        }
        min_tm = ccr_clampf(min_tm, -1.0f, 1.0f);
    }

    int est_ok_mom = (rw_all_v && est_valid && gamma_obs >= 0.70f && vec4_isfinite(s->q_est) && vec3_isfinite(s->omega_est)) ? 1 : 0;
    if (est_ok_mom) {
        float hb[3], R_ib[3][3], hi[3];
        for (int i = 0; i < 3; ++i) hb[i] = CCR_J_AXIS * s->omega_est[i] + wheel_h_est[i];
        ccr_quat_to_dcm(s->q_est, R_ib);
        for (int r = 0; r < 3; ++r) hi[r] = R_ib[r][0]*hb[0] + R_ib[r][1]*hb[1] + R_ib[r][2]*hb[2];
        if (s->sym_hist_count > 0) {
            int last_idx = (s->sym_hist_head + s->sym_hist_count - 1) % CCR_SYM_HIST_LEN;
            if ((t - s->sym_h_tot_hist_t[last_idx]) > 2.0f) {
                s->sym_hist_count = 0;
                s->sym_hist_head = 0;
            }
        }
        if (s->sym_hist_count == CCR_SYM_HIST_LEN) {
            s->sym_hist_head = (s->sym_hist_head + 1) % CCR_SYM_HIST_LEN;
            s->sym_hist_count--;
        }
        int ins_idx = (s->sym_hist_head + s->sym_hist_count) % CCR_SYM_HIST_LEN;
        s->sym_h_tot_hist_t[ins_idx] = t;
        ccr_vec3_copy(s->sym_h_tot_hist_vals[ins_idx], hi);
        s->sym_hist_count++;
        while (s->sym_hist_count > 2) {
            int sec_idx = (s->sym_hist_head + 1) % CCR_SYM_HIST_LEN;
            if ((t - s->sym_h_tot_hist_t[sec_idx]) >= 10.0f) {
                s->sym_hist_head = sec_idx;
                s->sym_hist_count--;
            } else break;
        }
        float span_s = t - s->sym_h_tot_hist_t[s->sym_hist_head];
        if (span_s >= 8.0f && ang_err < 0.35f && rate_err_norm < 0.04f) {
            float tei[3], teb[3];
            for (int i = 0; i < 3; ++i) tei[i] = (hi[i] - s->sym_h_tot_hist_vals[s->sym_hist_head][i]) / span_s;
            for (int i = 0; i < 3; ++i) teb[i] = R_ib[0][i]*tei[0] + R_ib[1][i]*tei[1] + R_ib[2][i]*tei[2];
            for (int i = 0; i < 3; ++i) s->sym_h_dot_ext_ema[i] = 0.85f * s->sym_h_dot_ext_ema[i] + 0.15f * teb[i];
        } else {
            for (int i = 0; i < 3; ++i) s->sym_h_dot_ext_ema[i] *= 0.95f;
        }
    } else {
        s->sym_hist_count = 0;
        s->sym_hist_head = 0;
        for (int i = 0; i < 3; ++i) s->sym_h_dot_ext_ema[i] *= 0.95f;
    }

    float min_mm = -1.0f;
    if (rw_all_v) {
        min_mm = 1.0f;
        for (int i = 0; i < 3; ++i) {
            float h_i = wheel_h_est[i];
            float sh = (h_i >= 0.0f) ? 1.0f : -1.0f;
            float d_o = fmaxf(0.0f, sh * s->sym_h_dot_ext_ema[i] - fmaxf(mtq_caps[i], 0.002f));
            float mm = (CCR_H_LIM - (fabsf(h_i) + d_o * 35.0f)) / CCR_H_LIM;
            if (mm < min_mm) min_mm = mm;
        }
        min_mm = ccr_clampf(min_mm, -1.0f, 1.0f);
    }

    float wall_def = 0.0f;
    if (s->has_last_cmd && cap_valid) {
        for (int i = 0; i < 3; ++i) {
            float h_i = rw_valid[i] ? wheel_h_est[i] : 0.0f;
            if (fabsf(h_i) >= 0.96f * CCR_H_LIM) {
                float ri = s->last_cmd_tau_req[i];
                float ai = s->last_cmd_tau_alloc[i];
                if (h_i > 0.0f && ri < -0.004f) wall_def = fmaxf(wall_def, fmaxf(0.0f, ai - ri) / CCR_TAU_LIM);
                else if (h_i < 0.0f && ri > 0.004f) wall_def = fmaxf(wall_def, fmaxf(0.0f, ri - ai) / CCR_TAU_LIM);
            }
        }
    }
    if (isfinite(wall_def)) s->sym_wall_deficit_ema = 0.75f * s->sym_wall_deficit_ema + 0.25f * fminf(wall_def, 3.0f);

    float s_comb = ccr_clampf((0.20f - fminf(min_tm, min_mm)) / 0.35f, 0.0f, 1.0f);
    float s_sv = ccr_clampf((0.12f - min_nom_sv) / 0.08f, 0.0f, 1.0f);
    float s_wall = ccr_clampf(s->sym_wall_deficit_ema / 0.25f, 0.0f, 1.0f);
    float raw_inf = ccr_clampf(fmaxf(s_comb, fmaxf(s_sv, 0.65f * s_wall)), 0.0f, 1.0f);
    s->sym_infeas_score_ema = 0.96f * s->sym_infeas_score_ema + 0.04f * raw_inf;
    uint32_t t5 = CCR_V4_PROF_NOW();
    step_out->block_time[4] = (uint32_t)(t5 - t4);

    /* 5. 30-dim Observation & Actor MLP */
    float obs[CCR_OBS_DIM];
    for (int i = 0; i < 3; ++i) {
        obs[0 + i]  = ccr_clampf(rotvec_err[i] / 0.5f, -3.0f, 3.0f);
        obs[3 + i]  = ccr_clampf(omega_err[i] / 0.05f, -3.0f, 3.0f);
        obs[6 + i]  = ccr_clampf(tau_base[i] / CCR_TAU_LIM, -3.0f, 3.0f);
        obs[9 + i]  = ccr_clampf(s->prev_tau_rl_gated[i] / CCR_EPS_G, -2.0f, 2.0f);
        obs[12 + i] = ccr_clampf(wheel_h_est[i] / CCR_H_LIM, -1.2f, 1.2f);
        obs[15 + i] = ccr_clampf(b_use[i] / 5.0e-5f, -2.0f, 2.0f);
        obs[18 + i] = cap_valid ? ccr_clampf(m_dir[i], 0.0f, 1.0f) : 0.0f;
        obs[21 + i] = cap_valid ? ccr_clampf(g_hat[i], 0.0f, 1.25f) : 0.0f;
        obs[26 + i] = ccr_clampf(s->sym_resid_ema[i], 0.0f, 2.0f);
    }
    obs[24] = ccr_clampf(gamma_obs, 0.0f, 1.0f);
    obs[25] = cap_conf;
    obs[29] = ccr_clampf(att_std_rms / 0.02f, 0.0f, 3.0f);
    for (int i = 0; i < CCR_OBS_DIM; ++i) if (!isfinite(obs[i])) obs[i] = 0.0f;

    float raw_act[3] = {0.0f, 0.0f, 0.0f};
    if (!ctrl->zero_residual) ccr_actor_forward(obs, raw_act);
    uint32_t t_obs_end = CCR_V4_PROF_NOW();
    uint32_t dt_actor = (uint32_t)(t_obs_end - t5);

    /* 6. Supervisor M0-M4 */
    int hard_unsafe = (!est_valid || gamma_obs < 0.25f || data_age_s > 15.0f ||
                       !cap_valid || cap_stale || eff_rank == 0 || !vec3_isfinite(raw_act)) ? 1 : 0;
    int rl_permitted = 0;
    float mode_trust = 0.0f;
    if (hard_unsafe) {
        s->sup_mode = CCR_MODE_M3_UNSAFE;
        s->sup_healthy_count = 0;
        s->sup_recovery_hold_count = 0;
    } else {
        int fc = (min_nom_sv < 0.08f || min_tm < -0.005f) ? 1 : 0;
        int mc = (min_mm < -0.01f) ? 1 : 0;
        int wc = (s->sym_wall_deficit_ema > 0.08f) ? 1 : 0;
        s->sup_infeasible_count = fc ? (s->sup_infeasible_count + 1) : ((s->sup_infeasible_count > 0) ? (s->sup_infeasible_count - 1) : 0);
        s->sup_mom_infeasible_count = mc ? (s->sup_mom_infeasible_count + 1) : ((s->sup_mom_infeasible_count > 0) ? (s->sup_mom_infeasible_count - 1) : 0);
        s->sup_wall_infeasible_count = wc ? (s->sup_wall_infeasible_count + 1) : ((s->sup_wall_infeasible_count > 0) ? (s->sup_wall_infeasible_count - 1) : 0);
        if (s->sup_infeasible_count >= 15 || s->sup_mom_infeasible_count >= 25 || s->sup_wall_infeasible_count >= 130) {
            s->sup_infeasible_latched = 1u;
        } else if (s->sup_infeasible_count == 0 && s->sup_mom_infeasible_count == 0 && s->sup_wall_infeasible_count == 0) {
            s->sup_infeasible_latched = 0u;
        }
        if (s->sup_infeasible_latched) {
            s->sup_mode = CCR_MODE_M3_UNSAFE;
            s->sup_healthy_count = 0;
            s->sup_recovery_hold_count = 0;
        } else {
            int contr = (max_res > 0.45f && cap_conf < 0.25f) ? 1 : 0;
            s->sup_contradict_count = contr ? (s->sup_contradict_count + 1) : ((s->sup_contradict_count > 0) ? (s->sup_contradict_count - 1) : 0);
            if (s->sup_contradict_count >= 10) {
                s->sup_mode = CCR_MODE_M3_UNSAFE;
                s->sup_healthy_count = 0;
                s->sup_recovery_hold_count = 0;
            } else {
                int susp = (deg_ind > 0.15f || gamma_obs < 0.75f) ? 1 : 0;
                int conf = (deg_ind > 0.25f && cap_conf >= 0.35f) ? 1 : 0;
                int clr  = (deg_ind < 0.08f && gamma_obs >= 0.65f) ? 1 : 0;
                if (s->sup_mode == CCR_MODE_M3_UNSAFE) {
                    if (gamma_obs >= 0.65f) {
                        if (++s->sup_healthy_count >= 10) {
                            s->sup_mode = CCR_MODE_M4_RECOVERY;
                            s->sup_recovery_hold_count = 0;
                            s->sup_healthy_count = 0;
                        }
                    } else s->sup_healthy_count = 0;
                } else if (s->sup_mode == CCR_MODE_M0_NOMINAL) {
                    if (susp) {
                        if (++s->sup_suspect_count >= 3) {
                            s->sup_mode = CCR_MODE_M1_SUSPECT;
                            s->sup_suspect_count = 0;
                            s->sup_confirm_count = 0;
                        }
                    } else s->sup_suspect_count = 0;
                } else if (s->sup_mode == CCR_MODE_M1_SUSPECT) {
                    if (conf) {
                        s->sup_healthy_count = 0;
                        if (++s->sup_confirm_count >= 8) {
                            s->sup_mode = CCR_MODE_M2_CONFIRM;
                            s->sup_confirm_count = 0;
                        }
                    } else if (clr) {
                        s->sup_confirm_count = 0;
                        if (++s->sup_healthy_count >= 15) {
                            s->sup_mode = CCR_MODE_M4_RECOVERY;
                            s->sup_recovery_hold_count = 0;
                            s->sup_healthy_count = 0;
                        }
                    } else {
                        if (s->sup_confirm_count > 0) s->sup_confirm_count--;
                        s->sup_healthy_count = 0;
                    }
                } else if (s->sup_mode == CCR_MODE_M2_CONFIRM) {
                    if (clr) {
                        if (++s->sup_healthy_count >= 15) {
                            s->sup_mode = CCR_MODE_M4_RECOVERY;
                            s->sup_recovery_hold_count = 0;
                            s->sup_healthy_count = 0;
                        }
                    } else s->sup_healthy_count = 0;
                } else if (s->sup_mode == CCR_MODE_M4_RECOVERY) {
                    if (susp) {
                        s->sup_recovery_hold_count = 0;
                        if (++s->sup_suspect_count >= 3) {
                            s->sup_mode = CCR_MODE_M1_SUSPECT;
                            s->sup_suspect_count = 0;
                        }
                    } else {
                        s->sup_suspect_count = 0;
                        if (++s->sup_recovery_hold_count >= 15) {
                            s->sup_mode = CCR_MODE_M0_NOMINAL;
                            s->sup_recovery_hold_count = 0;
                        }
                    }
                }
                rl_permitted = (s->sup_mode != CCR_MODE_M3_UNSAFE) ? 1 : 0;
                mode_trust = s_mode_trust[s->sup_mode];
            }
        }
    }
    uint32_t t_sup_end = CCR_V4_PROF_NOW();
    step_out->block_time[5] = (uint32_t)(t_sup_end - t_obs_end);

    /* 7. Deterministic Gate */
    float rho = 0.0f, alpha = 0.0f, tau_rl_gated[3] = {0.0f, 0.0f, 0.0f};
    if (s->sup_mode == CCR_MODE_M3_UNSAFE || !rl_permitted) {
        s->gate_alpha_filtered = 0.0f;
    } else {
        float sc = fmaxf(0.0f, fabsf(ang_err) - 0.0035f) / 0.08f
                 + fmaxf(0.0f, fabsf(rate_err_norm) - 0.0012f) / 0.015f
                 + fmaxf(0.0f, max_res - 0.045f) / 0.35f;
        rho = ccr_clampf((sc - 0.06f) / 0.94f, 0.0f, 1.0f);
        float t_obs = ccr_clampf(gamma_obs, 0.0f, 1.0f);
        float t_cov = expf(-fmaxf(0.0f, att_std_rms - 0.004f) / 0.03f);
        float t_ood = expf(-fmaxf(0.0f, ccr_vec3_norm(s->omega_est) - 0.12f) / 0.15f);
        float a_tgt = ccr_clampf(mode_trust * fminf(t_obs, t_cov) * cap_conf * t_ood, 0.0f, 1.0f);
        if (a_tgt <= 0.0f) s->gate_alpha_filtered = 0.0f;
        else if (a_tgt < s->gate_alpha_filtered) s->gate_alpha_filtered = fmaxf(a_tgt, s->gate_alpha_filtered - 2.5f * dt_f);
        else s->gate_alpha_filtered = fminf(a_tgt, s->gate_alpha_filtered + 0.35f * dt_f);
        alpha = ccr_clampf(s->gate_alpha_filtered, 0.0f, 1.0f);

        float tau_raw[3] = {raw_act[0] * CCR_EPS_G, raw_act[1] * CCR_EPS_G, raw_act[2] * CCR_EPS_G};
        float rn = ccr_vec3_norm(tau_raw);
        float rb[3] = {tau_raw[0], tau_raw[1], tau_raw[2]};
        if (rn > CCR_EPS_G) for (int i = 0; i < 3; ++i) rb[i] *= (CCR_EPS_G / rn);
        for (int i = 0; i < 3; ++i) tau_rl_gated[i] = rho * alpha * (m_dir[i] * rb[i]);
        float gn = ccr_vec3_norm(tau_rl_gated);
        if (gn > CCR_EPS_G) for (int i = 0; i < 3; ++i) tau_rl_gated[i] *= (CCR_EPS_G / gn);
    }
    uint32_t t_gate_end = CCR_V4_PROF_NOW();
    step_out->block_time[6] = dt_actor + (uint32_t)(t_gate_end - t_sup_end);

    /* 8. Capability-Aware Allocator */
    float tau_req[3];
    for (int i = 0; i < 3; ++i) tau_req[i] = tau_base[i] + tau_rl_gated[i];
    float req_n = ccr_vec3_norm(tau_req);
    if (req_n > CCR_MAX_TAU_REQ) for (int i = 0; i < 3; ++i) tau_req[i] *= (CCR_MAX_TAU_REQ / req_n);

    float b_eff[3][3] = {{0}}, bias_b[3] = {0.0f, 0.0f, 0.0f}, u_min[3], u_max[3];
    for (int i = 0; i < 3; ++i) {
        u_min[i] = -CCR_TAU_LIM;
        u_max[i] = CCR_TAU_LIM;
        b_eff[i][i] = 1.0f;
    }
    if (cap_valid) {
        for (int i = 0; i < 3; ++i) {
            if (!rw_valid[i]) {
                b_eff[i][i] = 0.0f; u_min[i] = 0.0f; u_max[i] = 0.0f;
                continue;
            }
            float gi = ccr_clampf(g_hat[i], 0.0f, 1.5f);
            b_eff[i][i] = gi;
            if (gi < 1e-3f) {
                u_min[i] = 0.0f; u_max[i] = 0.0f;
            } else {
                u_max[i] = fminf(CCR_TAU_LIM, fmaxf(0.0f, pos_cap[i] / gi));
                u_min[i] = fmaxf(-CCR_TAU_LIM, -fmaxf(0.0f, neg_cap[i] / gi));
            }
            bias_b[i] = b_hat[i];
        }
    }

    float b_norm2 = ccr_vec3_dot(b_use, b_use);
    float u_rw[3], m_cmd[3] = {0.0f, 0.0f, 0.0f}, tau_rw[3], tau_mtq[3];
    float a_mtq[3][3] = {{0}};
    if (mag_ok) { a_mtq[0][0] = 1.0f; a_mtq[1][1] = 1.0f; a_mtq[2][2] = 1.0f; }

    if (s->has_underactuated_axis && b_norm2 > 1e-12f && mag_ok) {
        float gd[3];
        ccr_vec3_cross(b_use, s->underactuated_axis, gd);
        float gn2 = ccr_vec3_dot(gd, gd);
        float td = ccr_vec3_dot(tau_req, s->underactuated_axis);
        float m_des[3] = {0.0f, 0.0f, 0.0f};
        if (gn2 > 1e-14f) for (int i = 0; i < 3; ++i) m_des[i] = (td / gn2) * gd[i];
        float h_d = ccr_vec3_dot(wheel_h_est, s->underactuated_axis), h_hl[3], hb_cr[3], m_unl[3];
        for (int i = 0; i < 3; ++i) h_hl[i] = wheel_h_est[i] - h_d * s->underactuated_axis[i];
        ccr_vec3_cross(h_hl, b_use, hb_cr);
        for (int i = 0; i < 3; ++i) m_unl[i] = (2.0f * 0.004f / b_norm2) * hb_cr[i];
        if (gn2 > 1e-14f) {
            float gn = sqrtf(gn2), gh[3];
            for (int i = 0; i < 3; ++i) gh[i] = gd[i] / gn;
            float mud = ccr_vec3_dot(m_unl, gh);
            for (int i = 0; i < 3; ++i) m_unl[i] -= mud * gh[i];
        }
        for (int i = 0; i < 3; ++i) m_cmd[i] = ccr_clampf(m_des[i] + m_unl[i], -CCR_M_LIM, CCR_M_LIM);
        ccr_vec3_cross(m_cmd, b_use, tau_mtq);
        float rw_tgt[3] = {tau_req[0] - bias_b[0] - tau_mtq[0],
                           tau_req[1] - bias_b[1] - tau_mtq[1],
                           tau_req[2] - bias_b[2] - tau_mtq[2]};
        ccr_solve_box_lsq3(b_eff, rw_tgt, u_min, u_max, 1e-6f, 30, u_rw);
        for (int i = 0; i < 3; ++i) tau_rw[i] = b_eff[i][i] * u_rw[i] + bias_b[i];
    } else {
        float rw_tgt[3] = {tau_req[0] - bias_b[0], tau_req[1] - bias_b[1], tau_req[2] - bias_b[2]};
        ccr_solve_box_lsq3(b_eff, rw_tgt, u_min, u_max, 1e-6f, 30, u_rw);
        for (int i = 0; i < 3; ++i) tau_rw[i] = b_eff[i][i] * u_rw[i] + bias_b[i];
        if (b_norm2 > 1e-12f && mag_ok) {
            float m_des[3] = {0.0f, 0.0f, 0.0f};
            float tdef[3] = {tau_req[0] - tau_rw[0], tau_req[1] - tau_rw[1], tau_req[2] - tau_rw[2]};
            if (ccr_vec3_norm(tdef) > 1e-7f) {
                float crd[3];
                ccr_vec3_cross(b_use, tdef, crd);
                for (int i = 0; i < 3; ++i) m_des[i] += crd[i] / b_norm2;
            }
            float hcr[3];
            ccr_vec3_cross(wheel_h_est, b_use, hcr);
            for (int i = 0; i < 3; ++i) m_des[i] += (0.004f / b_norm2) * hcr[i];
            float m_lo[3] = {-CCR_M_LIM, -CCR_M_LIM, -CCR_M_LIM};
            float m_hi[3] = {CCR_M_LIM, CCR_M_LIM, CCR_M_LIM};
            ccr_solve_box_lsq3(a_mtq, m_des, m_lo, m_hi, 1e-8f, 15, m_cmd);
        }
        ccr_vec3_cross(m_cmd, b_use, tau_mtq);
    }

    float tau_total[3] = {tau_rw[0] + tau_mtq[0], tau_rw[1] + tau_mtq[1], tau_rw[2] + tau_mtq[2]};
    ccr_vec3_copy(s->last_cmd_rw, u_rw);
    ccr_vec3_copy(s->last_cmd_tau_req, tau_req);
    ccr_vec3_copy(s->last_cmd_tau_alloc, tau_total);
    ccr_vec3_copy(s->last_allocated_tau, tau_total);
    ccr_vec3_copy(s->prev_tau_rl_gated, tau_rl_gated);
    s->has_last_cmd = 1u;

    ccr_vec3_copy(out->rw_torque_cmd_nm, u_rw);
    ccr_vec3_copy(out->mtq_dipole_cmd_am2, m_cmd);
    ccr_vec3_copy(out->tau_request_nm, tau_req);
    ccr_vec3_copy(out->tau_allocated_nm, tau_total);
    ccr_vec3_copy(out->tau_rl_gated_nm, tau_rl_gated);
    out->rho = rho;
    out->alpha = alpha;
    out->gamma_obs = gamma_obs;
    out->cap_conf = cap_conf;
    out->mode = s->sup_mode;
    out->authority_infeasible = s->sup_infeasible_latched;
    out->rl_enabled = (alpha > 1e-9f && rho > 1e-9f && !ctrl->zero_residual) ? 1u : 0u;
    out->status_flags = (s->sup_mode == CCR_MODE_M3_UNSAFE) ? CCR_STATUS_M3_ACTIVE : 0u;
    ccr_vec3_copy(step_out->g_hat, g_hat);
    ccr_vec3_copy(step_out->b_hat, b_hat);
    uint32_t t_end = CCR_V4_PROF_NOW();
    step_out->block_time[7] = (uint32_t)(t_end - t_gate_end);
    step_out->block_time[8] = (uint32_t)(t_end - t_step0);
}
