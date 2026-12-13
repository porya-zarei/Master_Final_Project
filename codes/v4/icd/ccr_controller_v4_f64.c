/* Portable C99 static-memory double-precision (float64) CCR v4 controller for T2 (RPi 5).
 * Exact double-precision counterpart of ccr_controller_v4.c + v3 Python CCRController(float64).
 */
#include "ccr_controller_v4_f64.h"
#include "ccr_weights_f64.h"

#ifndef CCR_V4_PROF_NOW
#define CCR_V4_PROF_NOW() ((uint32_t)0u)
#else
extern uint32_t CCR_V4_PROF_NOW(void);
#endif

#include <math.h>
#include <string.h>

#define CCR64_J_AXIS       16.6666666667
#define CCR64_ROTOR_J      0.0149
#define CCR64_TAU_LIM      0.15
#define CCR64_H_LIM        6.0
#define CCR64_TAU_C        0.1
#define CCR64_M_LIM        2.0
#define CCR64_KP           0.4968599999999992
#define CCR64_KD           6.04311260858781
#define CCR64_MAX_SLEW     0.08063808033421303
#define CCR64_MAX_TAU_REQ  0.45
#define CCR64_ESO_DIST_LIM 0.12
#define CCR64_EPS_G        0.015

static const double s_mode_trust64[5] = {1.0, 0.6, 0.85, 0.0, 0.5};

static double f64_clamp(double x, double lo, double hi) {
    if (x < lo) return lo;
    if (x > hi) return hi;
    return x;
}

static void f64_vec3_copy(double dst[3], const double src[3]) {
    dst[0] = src[0];
    dst[1] = src[1];
    dst[2] = src[2];
}

static void f64_vec3_zero(double dst[3]) {
    dst[0] = 0.0;
    dst[1] = 0.0;
    dst[2] = 0.0;
}

static double f64_vec3_dot(const double a[3], const double b[3]) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

static double f64_vec3_norm(const double a[3]) {
    return sqrt(f64_vec3_dot(a, a));
}

static void f64_vec3_cross(const double a[3], const double b[3], double out[3]) {
    double x = a[1] * b[2] - a[2] * b[1];
    double y = a[2] * b[0] - a[0] * b[2];
    double z = a[0] * b[1] - a[1] * b[0];
    out[0] = x;
    out[1] = y;
    out[2] = z;
}

static int f64_vec3_isfinite(const double v[3]) {
    return isfinite(v[0]) && isfinite(v[1]) && isfinite(v[2]);
}

static int f64_vec4_isfinite(const double v[4]) {
    return isfinite(v[0]) && isfinite(v[1]) && isfinite(v[2]) && isfinite(v[3]);
}

static void f64_quat_norm(double q[4]) {
    double n = sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]);
    if (n > 1e-15) {
        double inv = 1.0 / n;
        q[0] *= inv;
        q[1] *= inv;
        q[2] *= inv;
        q[3] *= inv;
    } else {
        q[0] = 1.0;
        q[1] = 0.0;
        q[2] = 0.0;
        q[3] = 0.0;
    }
}

static void f64_quat_canon(double q[4]) {
    f64_quat_norm(q);
    if (q[0] < 0.0) {
        q[0] = -q[0];
        q[1] = -q[1];
        q[2] = -q[2];
        q[3] = -q[3];
    }
}

static void f64_quat_conj(const double q[4], double out[4]) {
    out[0] = q[0];
    out[1] = -q[1];
    out[2] = -q[2];
    out[3] = -q[3];
}

static void f64_quat_mul(const double p[4], const double q[4], double out[4]) {
    double w = p[0] * q[0] - p[1] * q[1] - p[2] * q[2] - p[3] * q[3];
    double x = p[0] * q[1] + p[1] * q[0] + p[2] * q[3] - p[3] * q[2];
    double y = p[0] * q[2] - p[1] * q[3] + p[2] * q[0] + p[3] * q[1];
    double z = p[0] * q[3] + p[1] * q[2] - p[2] * q[1] + p[3] * q[0];
    out[0] = w;
    out[1] = x;
    out[2] = y;
    out[3] = z;
}

static void f64_quat_to_dcm(const double q[4], double r[3][3]) {
    double qn[4] = {q[0], q[1], q[2], q[3]};
    f64_quat_norm(qn);
    double w = qn[0], x = qn[1], y = qn[2], z = qn[3];
    r[0][0] = 1.0 - 2.0 * (y * y + z * z);
    r[0][1] = 2.0 * (x * y - w * z);
    r[0][2] = 2.0 * (x * z + w * y);
    r[1][0] = 2.0 * (x * y + w * z);
    r[1][1] = 1.0 - 2.0 * (x * x + z * z);
    r[1][2] = 2.0 * (y * z - w * x);
    r[2][0] = 2.0 * (x * z - w * y);
    r[2][1] = 2.0 * (y * z + w * x);
    r[2][2] = 1.0 - 2.0 * (x * x + y * y);
}

static void f64_quat_from_rotvec(const double rv[3], double q[4]) {
    double ang = f64_vec3_norm(rv);
    if (ang < 1e-8) {
        q[0] = 1.0;
        q[1] = 0.5 * rv[0];
        q[2] = 0.5 * rv[1];
        q[3] = 0.5 * rv[2];
        f64_quat_norm(q);
        return;
    }
    double half = 0.5 * ang;
    double s = sin(half) / ang;
    q[0] = cos(half);
    q[1] = s * rv[0];
    q[2] = s * rv[1];
    q[3] = s * rv[2];
    f64_quat_norm(q);
}

static void f64_quat_err_rotvec(const double q_err[4], double rv[3]) {
    double qc[4] = {q_err[0], q_err[1], q_err[2], q_err[3]};
    f64_quat_canon(qc);
    double vn = sqrt(qc[1] * qc[1] + qc[2] * qc[2] + qc[3] * qc[3]);
    if (vn < 1e-10) {
        rv[0] = 2.0 * qc[1];
        rv[1] = 2.0 * qc[2];
        rv[2] = 2.0 * qc[3];
        return;
    }
    double ang = 2.0 * atan2(vn, qc[0]);
    double s = ang / vn;
    rv[0] = s * qc[1];
    rv[1] = s * qc[2];
    rv[2] = s * qc[3];
}

static void f64_mat6_mul(const double a[6][6], const double b[6][6], double c[6][6]) {
    for (int i = 0; i < 6; ++i) {
        for (int j = 0; j < 6; ++j) {
            double s = 0.0;
            for (int k = 0; k < 6; ++k) s += a[i][k] * b[k][j];
            c[i][j] = s;
        }
    }
}

static void f64_mat6_mul_bt(const double a[6][6], const double b[6][6], double c[6][6]) {
    for (int i = 0; i < 6; ++i) {
        for (int j = 0; j < 6; ++j) {
            double s = 0.0;
            for (int k = 0; k < 6; ++k) s += a[i][k] * b[j][k];
            c[i][j] = s;
        }
    }
}

static int f64_mat3_inv(const double a[3][3], double inv[3][3]) {
    double c00 = a[1][1] * a[2][2] - a[1][2] * a[2][1];
    double c01 = -(a[1][0] * a[2][2] - a[1][2] * a[2][0]);
    double c02 = a[1][0] * a[2][1] - a[1][1] * a[2][0];
    double det = a[0][0] * c00 + a[0][1] * c01 + a[0][2] * c02;
    if (!isfinite(det) || fabs(det) <= 1e-30) return -1;
    double id = 1.0 / det;
    inv[0][0] = c00 * id;
    inv[0][1] = -(a[0][1] * a[2][2] - a[0][2] * a[2][1]) * id;
    inv[0][2] = (a[0][1] * a[1][2] - a[0][2] * a[1][1]) * id;
    inv[1][0] = c01 * id;
    inv[1][1] = (a[0][0] * a[2][2] - a[0][2] * a[2][0]) * id;
    inv[1][2] = -(a[0][0] * a[1][2] - a[0][2] * a[1][0]) * id;
    inv[2][0] = c02 * id;
    inv[2][1] = -(a[0][0] * a[2][1] - a[0][1] * a[2][0]) * id;
    inv[2][2] = (a[0][0] * a[1][1] - a[0][1] * a[1][0]) * id;
    return 0;
}

static int f64_mat3_solve(const double a[3][3], const double b[3], double x[3]) {
    double inv[3][3];
    if (f64_mat3_inv(a, inv) != 0) {
        x[0] = 0.0;
        x[1] = 0.0;
        x[2] = 0.0;
        return -1;
    }
    for (int i = 0; i < 3; ++i) {
        x[i] = inv[i][0] * b[0] + inv[i][1] * b[1] + inv[i][2] * b[2];
    }
    return 0;
}

static void f64_solve_box_lsq3(
    const double b_mat[3][3],
    const double target[3],
    const double u_min[3],
    const double u_max[3],
    double reg,
    int max_iters,
    double u_out[3]
) {
    double h[3][3];
    double g[3];
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) {
            double s = (i == j) ? reg : 0.0;
            for (int k = 0; k < 3; ++k) s += b_mat[k][i] * b_mat[k][j];
            h[i][j] = s;
        }
        double sg = 0.0;
        for (int k = 0; k < 3; ++k) sg += b_mat[k][i] * target[k];
        g[i] = sg;
    }

    double u[3] = {0.0, 0.0, 0.0};
    (void)f64_mat3_solve(h, g, u);
    for (int i = 0; i < 3; ++i) u[i] = f64_clamp(u[i], u_min[i], u_max[i]);

    for (int it = 0; it < max_iters; ++it) {
        double max_delta = 0.0;
        for (int i = 0; i < 3; ++i) {
            double di = h[i][i];
            if (di <= 1e-15 || u_max[i] <= u_min[i] + 1e-15) {
                u[i] = f64_clamp(u[i], u_min[i], u_max[i]);
                continue;
            }
            double dot_hu = h[i][0] * u[0] + h[i][1] * u[1] + h[i][2] * u[2];
            double r_i = g[i] - dot_hu + di * u[i];
            double u_new = f64_clamp(r_i / di, u_min[i], u_max[i]);
            double d = fabs(u_new - u[i]);
            if (d > max_delta) max_delta = d;
            u[i] = u_new;
        }
        if (max_delta < 1e-12) break;
    }
    f64_vec3_copy(u_out, u);
}

static void f64_min_sv_3x3(const double m[3][3], double *min_sv, double u_min_vec[3]) {
    double a[3][3];
    double v[3][3];
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) {
            v[i][j] = (i == j) ? 1.0 : 0.0;
            double s = 0.0;
            for (int k = 0; k < 3; ++k) s += m[i][k] * m[j][k];
            a[i][j] = s;
        }
    }
    for (int sweep = 0; sweep < 20; ++sweep) {
        for (int p = 0; p < 2; ++p) {
            for (int q = p + 1; q < 3; ++q) {
                double apq = a[p][q];
                if (fabs(apq) <= 1e-24) continue;
                double tau = (a[q][q] - a[p][p]) / (2.0 * apq);
                double t = (tau >= 0.0) ? (1.0 / (tau + sqrt(1.0 + tau * tau)))
                                        : (-1.0 / (-tau + sqrt(1.0 + tau * tau)));
                double c = 1.0 / sqrt(1.0 + t * t);
                double s = t * c;
                double app = a[p][p] - t * apq;
                double aqq = a[q][q] + t * apq;
                a[p][p] = app;
                a[q][q] = aqq;
                a[p][q] = 0.0;
                a[q][p] = 0.0;
                for (int r = 0; r < 3; ++r) {
                    if (r != p && r != q) {
                        double arp = a[r][p];
                        double arq = a[r][q];
                        a[r][p] = c * arp - s * arq;
                        a[p][r] = a[r][p];
                        a[r][q] = s * arp + c * arq;
                        a[q][r] = a[r][q];
                    }
                    double vrp = v[r][p];
                    double vrq = v[r][q];
                    v[r][p] = c * vrp - s * vrq;
                    v[r][q] = s * vrp + c * vrq;
                }
            }
        }
    }
    int min_idx = 0;
    for (int i = 1; i < 3; ++i) {
        if (a[i][i] < a[min_idx][min_idx]) min_idx = i;
    }
    double ev = a[min_idx][min_idx];
    *min_sv = (ev > 0.0) ? sqrt(ev) : 0.0;
    u_min_vec[0] = v[0][min_idx];
    u_min_vec[1] = v[1][min_idx];
    u_min_vec[2] = v[2][min_idx];
}

static void f64_mat2_sym_update_rls(
    double P[2][2],
    double *g_hat,
    double *b_hat,
    double *res_ema,
    int32_t *dead_cnt,
    double *unexc_t,
    double u_eff,
    double tau_meas,
    double dt_f,
    double exc_thresh,
    double q_gain,
    double q_bias,
    double lam,
    double meas_noise,
    double tau_lim
) {
    int excited = (fabs(u_eff) >= exc_thresh) ? 1 : 0;
    *unexc_t = excited ? 0.0 : (*unexc_t + dt_f);

    double pred = u_eff * (*g_hat) + (*b_hat);
    double resid = tau_meas - pred;
    *res_ema = 0.8 * (*res_ema) + 0.2 * fabs(resid);

    int dead_sig = (excited && fabs(tau_meas) < 0.015 * tau_lim &&
                    fabs(u_eff + (*b_hat)) > 0.12 * tau_lim) ? 1 : 0;
    *dead_cnt = dead_sig ? (*dead_cnt + 1) : 0;

    double phi[2];
    if (*dead_cnt >= 3) {
        phi[0] = u_eff;
        phi[1] = 0.0;
        *b_hat *= 0.85;
    } else if (excited) {
        phi[0] = u_eff;
        phi[1] = 1.0;
    } else {
        phi[0] = 0.0;
        phi[1] = 1.0;
    }

    double p_phi[2] = {
        P[0][0] * phi[0] + P[0][1] * phi[1],
        P[1][0] * phi[0] + P[1][1] * phi[1]
    };
    double denom = phi[0] * p_phi[0] + phi[1] * p_phi[1];
    double p_pred[2][2] = {{P[0][0], P[0][1]}, {P[1][0], P[1][1]}};
    if (denom > 1e-18 && lam < 1.0) {
        double c = (1.0 - lam) / (lam * denom);
        p_pred[0][0] += c * p_phi[0] * p_phi[0];
        p_pred[0][1] += c * p_phi[0] * p_phi[1];
        p_pred[1][0] += c * p_phi[1] * p_phi[0];
        p_pred[1][1] += c * p_phi[1] * p_phi[1];
    }
    if (excited) p_pred[0][0] += q_gain;
    p_pred[1][1] += q_bias;
    if (p_pred[0][0] > 0.25) p_pred[0][0] = 0.25;
    double max_b_var = (0.5 * tau_lim) * (0.5 * tau_lim);
    if (p_pred[1][1] > max_b_var) p_pred[1][1] = max_b_var;

    if (fabs(resid) > 0.16 * tau_lim && excited) {
        p_pred[0][0] += 0.08;
        if (p_pred[0][0] > 0.25) p_pred[0][0] = 0.25;
        p_pred[1][1] += (0.15 * tau_lim) * (0.15 * tau_lim);
        if (p_pred[1][1] > max_b_var) p_pred[1][1] = max_b_var;
    }

    double r_var = meas_noise * meas_noise;
    double pp0 = p_pred[0][0] * phi[0] + p_pred[0][1] * phi[1];
    double pp1 = p_pred[1][0] * phi[0] + p_pred[1][1] * phi[1];
    double s_val = phi[0] * pp0 + phi[1] * pp1 + r_var;
    double k[2] = {pp0 / s_val, pp1 / s_val};

    *g_hat = f64_clamp(*g_hat + k[0] * resid, 0.0, 1.25);
    *b_hat = f64_clamp(*b_hat + k[1] * resid, -tau_lim, tau_lim);

    double ikh[2][2] = {
        {1.0 - k[0] * phi[0], -k[0] * phi[1]},
        {-k[1] * phi[0], 1.0 - k[1] * phi[1]}
    };
    double tmp[2][2];
    for (int r = 0; r < 2; ++r) {
        for (int c = 0; c < 2; ++c) {
            tmp[r][c] = ikh[r][0] * p_pred[0][c] + ikh[r][1] * p_pred[1][c];
        }
    }
    double p_upd[2][2];
    for (int r = 0; r < 2; ++r) {
        for (int c = 0; c < 2; ++c) {
            p_upd[r][c] = tmp[r][0] * ikh[c][0] + tmp[r][1] * ikh[c][1] + k[r] * k[c] * r_var;
        }
    }
    P[0][0] = p_upd[0][0];
    P[1][1] = p_upd[1][1];
    P[0][1] = 0.5 * (p_upd[0][1] + p_upd[1][0]);
    P[1][0] = P[0][1];
}

void ccr_v4_f64_init(ccr_controller_v4_f64_t *ctrl, uint8_t zero_residual, uint8_t int8_actor) {
    memset(ctrl, 0, sizeof(*ctrl));
    ctrl->zero_residual = zero_residual ? 1u : 0u;
    ctrl->int8_actor = int8_actor ? 1u : 0u;
    double q0[4] = {1.0, 0.0, 0.0, 0.0};
    double w0[3] = {0.0, 0.0, 0.0};
    ccr_v4_f64_reset(ctrl, q0, w0, 0.0);
}

void ccr_v4_f64_reset(
    ccr_controller_v4_f64_t *ctrl,
    const double q_ib_init[4],
    const double omega_init[3],
    double time_s
) {
    uint8_t zr = ctrl->zero_residual;
    uint8_t i8 = ctrl->int8_actor;
    memset(&ctrl->state, 0, sizeof(ctrl->state));
    ctrl->zero_residual = zr;
    ctrl->int8_actor = i8;
    ccr_state_v4_f64_t *s = &ctrl->state;

    for (int i = 0; i < 4; ++i) s->q_est[i] = q_ib_init[i];
    f64_quat_norm(s->q_est);
    f64_vec3_copy(s->omega_est, omega_init);
    for (int i = 0; i < 3; ++i) {
        s->P_mekf[i][i] = 0.02 * 0.02;
        s->P_mekf[i + 3][i + 3] = 0.002 * 0.002;
    }
    s->last_st_update_t = time_s;
    s->last_gyro_valid_t = time_s;

    double init_b_std = 0.015 * CCR64_TAU_LIM;
    for (int i = 0; i < 3; ++i) {
        s->rls_theta[i][0] = 1.0;
        s->rls_theta[i][1] = 0.0;
        s->rls_P[i][0][0] = 0.05 * 0.05;
        s->rls_P[i][1][1] = init_b_std * init_b_std;
    }
    s->last_rls_valid_t = 0.0;
    s->sup_mode = CCR_MODE_M0_NOMINAL;
}

static void f64_actor_forward(const double obs[CCR_OBS_DIM], double out_norm[CCR_ACTION_DIM]) {
    double h1[CCR_H1_DIM];
    double h2[CCR_H2_DIM];
    for (int i = 0; i < CCR_H1_DIM; ++i) {
        double acc = ccr_w_b1[i];
        for (int j = 0; j < CCR_OBS_DIM; ++j) acc += obs[j] * ccr_w_w1[i][j];
        h1[i] = (acc > 0.0) ? acc : 0.0;
    }
    for (int i = 0; i < CCR_H2_DIM; ++i) {
        double acc = ccr_w_b2[i];
        for (int j = 0; j < CCR_H1_DIM; ++j) acc += h1[j] * ccr_w_w2[i][j];
        h2[i] = (acc > 0.0) ? acc : 0.0;
    }
    for (int i = 0; i < CCR_ACTION_DIM; ++i) {
        double acc = ccr_w_bm[i];
        for (int j = 0; j < CCR_H2_DIM; ++j) acc += h2[j] * ccr_w_wm[i][j];
        out_norm[i] = f64_clamp(tanh(acc), -1.0, 1.0);
    }
}

void ccr_v4_f64_step(
    ccr_controller_v4_f64_t *ctrl,
    const ccr_meas_v4_f64_t *m,
    ccr_v4_f64_step_out_t *step_out
) {
    uint32_t t_step0 = CCR_V4_PROF_NOW();
    ccr_state_v4_f64_t *s = &ctrl->state;
    ccr_cmd_f64_t *out = &step_out->cmd;
    double dt_f = (m->dt_s > 1e-4) ? m->dt_s : 1e-4;
    double t = m->time_s;

    /* 1. MEKF Update */
    uint32_t t0 = CCR_V4_PROF_NOW();
    int gyro_ok = ((m->valid_mask & CCR_VALID_GYRO) && f64_vec3_isfinite(m->gyro_rad_s)) ? 1 : 0;
    double st_norm = sqrt(m->st_q_ib[0]*m->st_q_ib[0] + m->st_q_ib[1]*m->st_q_ib[1] +
                          m->st_q_ib[2]*m->st_q_ib[2] + m->st_q_ib[3]*m->st_q_ib[3]);
    int st_ok = ((m->valid_mask & CCR_VALID_ST) && f64_vec4_isfinite(m->st_q_ib) && st_norm > 1e-6) ? 1 : 0;
    int mag_ok = ((m->valid_mask & CCR_VALID_MAG) && f64_vec3_isfinite(m->mag_body_t)) ? 1 : 0;

    if (gyro_ok) {
        double omega_hat[3], rv_step[3], q_step[4], q_next[4];
        for (int i = 0; i < 3; ++i) {
            omega_hat[i] = m->gyro_rad_s[i] - s->b_est[i];
            s->omega_est[i] = omega_hat[i];
            rv_step[i] = omega_hat[i] * dt_f;
        }
        s->last_gyro_valid_t = t;
        f64_quat_from_rotvec(rv_step, q_step);
        f64_quat_mul(s->q_est, q_step, q_next);
        f64_quat_norm(q_next);
        for (int i = 0; i < 4; ++i) s->q_est[i] = q_next[i];

        double F[6][6], F2[6][6], Phi[6][6], PPhiT[6][6];
        memset(F, 0, sizeof(F));
        F[0][1] = omega_hat[2];  F[0][2] = -omega_hat[1];
        F[1][0] = -omega_hat[2]; F[1][2] = omega_hat[0];
        F[2][0] = omega_hat[1];  F[2][1] = -omega_hat[0];
        F[0][3] = -1.0; F[1][4] = -1.0; F[2][5] = -1.0;
        f64_mat6_mul(F, F, F2);
        double dt2 = dt_f * dt_f;
        for (int r = 0; r < 6; ++r) {
            for (int c = 0; c < 6; ++c) {
                Phi[r][c] = ((r == c) ? 1.0 : 0.0) + F[r][c] * dt_f + 0.5 * F2[r][c] * dt2;
            }
        }
        f64_mat6_mul(Phi, s->P_mekf, PPhiT);
        f64_mat6_mul_bt(PPhiT, Phi, s->P_mekf);

        double sv2 = 3e-4 * 3e-4;
        double su2 = 3e-5 * 3e-5;
        double q_aa = sv2 * dt2 + (1.0 / 3.0) * su2 * dt2 * dt_f;
        double q_ab = -0.5 * su2 * dt2;
        double q_bb = su2 * dt_f;
        for (int i = 0; i < 3; ++i) {
            s->P_mekf[i][i] += q_aa;
            s->P_mekf[i][i + 3] += q_ab;
            s->P_mekf[i + 3][i] += q_ab;
            s->P_mekf[i + 3][i + 3] += q_bb;
        }
    } else {
        double rv_step[3], q_step[4], q_next[4];
        for (int i = 0; i < 3; ++i) rv_step[i] = s->omega_est[i] * dt_f;
        f64_quat_from_rotvec(rv_step, q_step);
        f64_quat_mul(s->q_est, q_step, q_next);
        f64_quat_norm(q_next);
        for (int i = 0; i < 4; ++i) s->q_est[i] = q_next[i];
        double pa = (0.05 * dt_f) * (0.05 * dt_f);
        double pb = (0.01 * dt_f) * (0.01 * dt_f);
        for (int i = 0; i < 3; ++i) {
            s->P_mekf[i][i] += pa;
            s->P_mekf[i + 3][i + 3] += pb;
        }
    }

    double innov_norm = 0.0;
    int rejected = 0;
    if (st_ok) {
        double q_st[4] = {m->st_q_ib[0], m->st_q_ib[1], m->st_q_ib[2], m->st_q_ib[3]};
        f64_quat_norm(q_st);
        double qc[4], qi[4], y[3];
        f64_quat_conj(s->q_est, qc);
        f64_quat_mul(qc, q_st, qi);
        f64_quat_canon(qi);
        f64_quat_err_rotvec(qi, y);

        double age_pos = (m->st_age_s > 0.0) ? m->st_age_s : 0.0;
        double r_diag = (6e-4 * 6e-4) * (1.0 + 2.0 * age_pos);
        double S[3][3], Sinv[3][3], s_inv_y[3];
        for (int r = 0; r < 3; ++r) {
            for (int c = 0; c < 3; ++c) {
                S[r][c] = s->P_mekf[r][c] + ((r == c) ? r_diag : 0.0);
            }
        }
        double maha2;
        if (f64_mat3_solve(S, y, s_inv_y) == 0) {
            maha2 = f64_vec3_dot(y, s_inv_y);
            innov_norm = sqrt(maha2 > 0.0 ? maha2 : 0.0);
        } else {
            maha2 = 1e30;
            innov_norm = 50.0;
        }
        double min_inn = (innov_norm < 50.0) ? innov_norm : 50.0;
        s->innov_ema = 0.75 * s->innov_ema + 0.25 * min_inn;

        int st_kin_ok = 0;
        if (s->has_prev_st) {
            double rvp[3], qp[4], qps[4], qp_c[4], qdiff[4], dvec[3];
            for (int i = 0; i < 3; ++i) rvp[i] = s->omega_est[i] * dt_f;
            f64_quat_from_rotvec(rvp, qp);
            f64_quat_mul(s->prev_st_q, qp, qps);
            f64_quat_norm(qps);
            f64_quat_conj(qps, qp_c);
            f64_quat_mul(qp_c, q_st, qdiff);
            f64_quat_canon(qdiff);
            f64_quat_err_rotvec(qdiff, dvec);
            st_kin_ok = (f64_vec3_norm(dvec) < 0.04) ? 1 : 0;
        }
        for (int i = 0; i < 4; ++i) s->prev_st_q[i] = q_st[i];
        s->has_prev_st = 1u;

        double innov_ang = f64_vec3_norm(y);
        int stale_outage = ((t - s->last_st_update_t) > 2.0) ? 1 : 0;
        if (maha2 > 25.0 && st_kin_ok && stale_outage && innov_ang < 0.45) {
            s->consistent_reacq_count += 1;
        } else {
            s->consistent_reacq_count = 0;
        }
        int reacquire = (s->consistent_reacq_count >= 3) ? 1 : 0;
        if (reacquire) {
            double a2 = (innov_ang > 0.05 ? innov_ang : 0.05);
            a2 *= a2;
            for (int r = 0; r < 3; ++r) {
                for (int c = 0; c < 3; ++c) {
                    s->P_mekf[r][c + 3] = 0.0;
                    s->P_mekf[r + 3][c] = 0.0;
                }
                s->P_mekf[r][r] += a2;
                s->P_mekf[r + 3][r + 3] += 0.005 * 0.005;
            }
            for (int r = 0; r < 3; ++r)
                for (int c = 0; c < 3; ++c)
                    S[r][c] = s->P_mekf[r][c] + ((r == c) ? r_diag : 0.0);
        }

        if ((maha2 <= 25.0 || reacquire || !gyro_ok) && (f64_mat3_inv(S, Sinv) == 0)) {
            double K[6][3];
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 3; ++c) {
                    K[r][c] = s->P_mekf[r][0]*Sinv[0][c] + s->P_mekf[r][1]*Sinv[1][c] + s->P_mekf[r][2]*Sinv[2][c];
                }
            }
            double dx[6];
            for (int r = 0; r < 6; ++r) dx[r] = K[r][0]*y[0] + K[r][1]*y[1] + K[r][2]*y[2];
            double q_dx[4], q_nx[4];
            f64_quat_from_rotvec(dx, q_dx);
            f64_quat_mul(s->q_est, q_dx, q_nx);
            f64_quat_norm(q_nx);
            for (int i = 0; i < 4; ++i) s->q_est[i] = q_nx[i];
            for (int i = 0; i < 3; ++i) s->b_est[i] += dx[i + 3];

            double IKH[6][6], tmpP[6][6], Pnew[6][6];
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 6; ++c) {
                    double kh = (c < 3) ? K[r][c] : 0.0;
                    IKH[r][c] = ((r == c) ? 1.0 : 0.0) - kh;
                }
            }
            f64_mat6_mul(IKH, s->P_mekf, tmpP);
            f64_mat6_mul_bt(tmpP, IKH, Pnew);
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 6; ++c) {
                    Pnew[r][c] += r_diag * (K[r][0]*K[c][0] + K[r][1]*K[c][1] + K[r][2]*K[c][2]);
                }
            }
            for (int r = 0; r < 6; ++r) {
                for (int c = 0; c < 6; ++c) {
                    s->P_mekf[r][c] = 0.5 * (Pnew[r][c] + Pnew[c][r]);
                }
            }
            s->last_st_update_t = t - age_pos;
            s->consecutive_rejects = 0;
            s->consistent_reacq_count = 0;
            if (!gyro_ok) {
                double ddt = (dt_f > 1e-3) ? dt_f : 1e-3;
                for (int i = 0; i < 3; ++i) s->omega_est[i] = 0.8 * s->omega_est[i] + 0.2 * (y[i] / ddt);
            }
        } else {
            rejected = 1;
            s->consecutive_rejects += 1;
        }
    }

    double data_age_s = (t > s->last_st_update_t) ? (t - s->last_st_update_t) : 0.0;
    int blackout = ((!gyro_ok && !st_ok) || (data_age_s > 120.0 && !gyro_ok)) ? 1 : 0;
    int est_valid = (!blackout && f64_vec4_isfinite(s->q_est) && f64_vec3_isfinite(s->omega_est)) ? 1 : 0;
    double att_var_sum = 0.0;
    for (int i = 0; i < 3; ++i) {
        double v = (s->P_mekf[i][i] > 0.0) ? s->P_mekf[i][i] : 0.0;
        att_var_sum += v;
    }
    double att_std_rms = sqrt(att_var_sum / 3.0);
    double gamma_obs = 0.0;
    if (est_valid) {
        int st_acc = (st_ok && !rejected) ? 1 : 0;
        if (gyro_ok || st_acc) {
            double f_cov = exp(-fmax(0.0, att_std_rms - 0.003) / 0.025);
            double f_age = exp(-fmax(0.0, data_age_s - 0.6) / 6.0);
            double f_inn = exp(-fmax(0.0, s->innov_ema - 3.5) / 8.0);
            double f_sens = (gyro_ok && st_acc) ? 1.0 : (gyro_ok ? 0.65 : 0.35);
            gamma_obs = f64_clamp(f_cov * f_age * f_inn * f_sens, 0.0, 1.0);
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
    int any_rw_valid = (rw_valid[0] || rw_valid[1] || rw_valid[2]) && f64_vec3_isfinite(m->rw_speed_rad_s);
    if (any_rw_valid) s->last_rls_valid_t = t;

    if (s->has_last_cmd && s->has_prev_rw_speed && any_rw_valid) {
        double u_cmd[3], u_avg[3];
        double decay = exp(-dt_f / CCR64_TAU_C);
        double c_lag = (CCR64_TAU_C / dt_f) * (1.0 - decay);
        for (int i = 0; i < 3; ++i) {
            u_cmd[i] = f64_clamp(s->last_cmd_rw[i], -CCR64_TAU_LIM, CCR64_TAU_LIM);
            u_avg[i] = u_cmd[i] + (s->pred_tau_lag[i] - u_cmd[i]) * c_lag;
            s->pred_tau_lag[i] = u_cmd[i] + (s->pred_tau_lag[i] - u_cmd[i]) * decay;
        }
        double wall_tol = 0.003 * CCR64_H_LIM;
        for (int i = 0; i < 3; ++i) {
            if (!rw_valid[i]) {
                s->rls_P[i][0][0] = fmin(0.25, s->rls_P[i][0][0] + 0.01);
                continue;
            }
            double h_now = CCR64_ROTOR_J * m->rw_speed_rad_s[i];
            double h_prev = CCR64_ROTOR_J * s->prev_rw_speed[i];
            if (fabs(h_now) >= CCR64_H_LIM - wall_tol && fabs(h_prev) >= CCR64_H_LIM - wall_tol) {
                continue;
            }
            double tau_meas = -CCR64_ROTOR_J * (m->rw_speed_rad_s[i] - s->prev_rw_speed[i]) / dt_f;
            f64_mat2_sym_update_rls(
                s->rls_P[i],
                &s->rls_theta[i][0],
                &s->rls_theta[i][1],
                &s->rls_residual_ema[i],
                &s->dead_count[i],
                &s->unexcited_time_s[i],
                u_avg[i],
                tau_meas,
                dt_f,
                0.0075,
                1.5e-4,
                0.0015 * 0.0015,
                0.96,
                0.006,
                CCR64_TAU_LIM
            );
        }
    }
    if (any_rw_valid) {
        f64_vec3_copy(s->prev_rw_speed, m->rw_speed_rad_s);
        s->has_prev_rw_speed = 1u;
    }

    int cap_stale = ((t - s->last_rls_valid_t) > 5.0) ? 1 : 0;
    int cap_valid = (any_rw_valid && !cap_stale) ? 1 : 0;

    double g_hat[3], b_hat[3], pos_cap[3], neg_cap[3], m_dir[3];
    double cap_conf_sum = 0.0;
    double b_cons[3][3] = {{0}};
    for (int i = 0; i < 3; ++i) {
        g_hat[i] = s->rls_theta[i][0];
        b_hat[i] = s->rls_theta[i][1];
        double g_std = sqrt(fmax(0.0, s->rls_P[i][0][0]));
        double b_std = sqrt(fmax(0.0, s->rls_P[i][1][1]));
        double g_min = f64_clamp(g_hat[i] - 2.0 * g_std, 0.0, 1.0);
        double b_bnd = fmin(CCR64_TAU_LIM, 2.0 * b_std);
        double h_i = rw_valid[i] ? (CCR64_ROTOR_J * m->rw_speed_rad_s[i]) : 0.0;
        double pf = (h_i < -CCR64_H_LIM + 0.24) ? f64_clamp((CCR64_H_LIM + h_i) / 0.24, 0.0, 1.0) : 1.0;
        double nf = (h_i > CCR64_H_LIM - 0.24) ? f64_clamp((CCR64_H_LIM - h_i) / 0.24, 0.0, 1.0) : 1.0;
        pos_cap[i] = CCR64_TAU_LIM * g_hat[i] * pf;
        neg_cap[i] = CCR64_TAU_LIM * g_hat[i] * nf;

        double rn = s->rls_residual_ema[i] / CCR64_TAU_LIM;
        double ci = exp(-g_std / 0.20) * exp(-fmax(0.0, rn - 0.07) / 0.25);
        if (s->unexcited_time_s[i] > 10.0 && g_hat[i] > 0.5) ci = fmin(ci, 0.85);
        if (!rw_valid[i] || cap_stale) ci = 0.0;
        cap_conf_sum += f64_clamp(ci, 0.0, 1.0);

        if (rw_valid[i] && !cap_stale) {
            double ratio = (g_hat[i] > 1e-6) ? fmin(1.0, g_min / g_hat[i]) : 0.0;
            double hc = fmin(fmax(0.0, pos_cap[i] * ratio - b_bnd), fmax(0.0, neg_cap[i] * ratio - b_bnd));
            m_dir[i] = f64_clamp(hc / CCR64_TAU_LIM, 0.0, 1.0);
            b_cons[i][i] = g_min;
        } else {
            m_dir[i] = 0.0;
        }
    }
    double cap_conf = cap_valid ? f64_clamp(cap_conf_sum / 3.0, 0.0, 1.0) : 0.0;
    int eff_rank = 0;
    for (int i = 0; i < 3; ++i) if (b_cons[i][i] > 0.05) eff_rank++;
    uint32_t t2 = CCR_V4_PROF_NOW();
    step_out->block_time[1] = (uint32_t)(t2 - t1);

    /* 3. Reference Attitude Error, ESO + LQR Backbone & Underactuated Latch */
    double wheel_h_est[3];
    for (int i = 0; i < 3; ++i) wheel_h_est[i] = CCR64_ROTOR_J * m->rw_speed_rad_s[i];
    double q_ir[4] = {m->ref_q_ir[0], m->ref_q_ir[1], m->ref_q_ir[2], m->ref_q_ir[3]};
    f64_quat_norm(q_ir);
    double q_ir_c[4], q_rb[4], rotvec_err[3], R_rb[3][3], omega_ref_b[3], omega_err[3];
    f64_quat_conj(q_ir, q_ir_c);
    f64_quat_mul(q_ir_c, s->q_est, q_rb);
    f64_quat_canon(q_rb);
    f64_quat_err_rotvec(q_rb, rotvec_err);
    double ang_err = 2.0 * acos(f64_clamp(fabs(q_rb[0]), 0.0, 1.0));
    f64_quat_to_dcm(q_rb, R_rb);
    for (int i = 0; i < 3; ++i) {
        omega_ref_b[i] = R_rb[0][i]*m->ref_omega_r[0] + R_rb[1][i]*m->ref_omega_r[1] + R_rb[2][i]*m->ref_omega_r[2];
        omega_err[i] = s->omega_est[i] - omega_ref_b[i];
    }
    double rate_err_norm = f64_vec3_norm(omega_err);

    double dec_eso = exp(-dt_f / CCR64_TAU_C);
    double c_eso = (CCR64_TAU_C / dt_f) * (1.0 - dec_eso);
    double tau_avg[3];
    for (int i = 0; i < 3; ++i) {
        tau_avg[i] = s->last_allocated_tau[i] + (s->eso_tau_lag[i] - s->last_allocated_tau[i]) * c_eso;
        s->eso_tau_lag[i] = s->last_allocated_tau[i] + (s->eso_tau_lag[i] - s->last_allocated_tau[i]) * dec_eso;
    }
    if (!est_valid || !f64_vec3_isfinite(s->omega_est)) {
        double sc = exp(-0.5 * dt_f);
        for (int i = 0; i < 3; ++i) s->eso_d_hat[i] *= sc;
    } else if (!s->eso_initialized) {
        f64_vec3_copy(s->eso_omega_hat, s->omega_est);
        f64_vec3_zero(s->eso_d_hat);
        s->eso_initialized = 1u;
    } else if (gamma_obs < 0.35) {
        f64_vec3_copy(s->eso_omega_hat, s->omega_est);
        double sc = exp(-0.2 * dt_f);
        for (int i = 0; i < 3; ++i) s->eso_d_hat[i] *= sc;
    } else {
        double err_e[3], h_tot_e[3], gyro_e[3], domega_h[3], dd_h[3];
        for (int i = 0; i < 3; ++i) {
            err_e[i] = s->omega_est[i] - s->eso_omega_hat[i];
            h_tot_e[i] = CCR64_J_AXIS * s->eso_omega_hat[i] + wheel_h_est[i];
        }
        f64_vec3_cross(s->eso_omega_hat, h_tot_e, gyro_e);
        for (int i = 0; i < 3; ++i) {
            domega_h[i] = (tau_avg[i] - gyro_e[i] + s->eso_d_hat[i]) / CCR64_J_AXIS + 1.5 * err_e[i];
            dd_h[i] = 0.5625 * (CCR64_J_AXIS * err_e[i]) - 0.02 * s->eso_d_hat[i];
            s->eso_omega_hat[i] += domega_h[i] * dt_f;
            s->eso_d_hat[i] = f64_clamp(s->eso_d_hat[i] + dd_h[i] * dt_f, -CCR64_ESO_DIST_LIM, CCR64_ESO_DIST_LIM);
        }
    }
    uint32_t t3 = CCR_V4_PROF_NOW();
    step_out->block_time[2] = (uint32_t)(t3 - t2);

    double kp_s = f64_clamp(0.45 + 0.55 * gamma_obs, 0.45, 1.0);
    double kd_s = f64_clamp(0.85 + 0.15 * gamma_obs, 0.85, 1.0);
    double kp_eff = kp_s * CCR64_KP, kd_eff = kd_s * CCR64_KD;
    double tau_p[3], w_des[3], h_tot_b[3], tau_ff[3], tau_lqr[3];
    for (int i = 0; i < 3; ++i) tau_p[i] = -kp_eff * rotvec_err[i];
    for (int i = 0; i < 3; ++i) w_des[i] = tau_p[i] / kd_eff;
    double wd_norm = f64_vec3_norm(w_des);
    if (wd_norm > CCR64_MAX_SLEW) {
        double sc = CCR64_MAX_SLEW / wd_norm;
        for (int i = 0; i < 3; ++i) tau_p[i] = kd_eff * (w_des[i] * sc);
    }
    for (int i = 0; i < 3; ++i) h_tot_b[i] = CCR64_J_AXIS * s->omega_est[i] + wheel_h_est[i];
    f64_vec3_cross(s->omega_est, h_tot_b, tau_ff);
    for (int i = 0; i < 3; ++i) tau_lqr[i] = tau_p[i] - kd_eff * omega_err[i] + tau_ff[i];
    double tl_n = f64_vec3_norm(tau_lqr);
    if (tl_n > CCR64_MAX_TAU_REQ) {
        double sc = CCR64_MAX_TAU_REQ / tl_n;
        for (int i = 0; i < 3; ++i) tau_lqr[i] *= sc;
    }

    int has_det_ua = 0;
    double det_axis[3] = {0.0, 0.0, 0.0};
    if (cap_valid) {
        double b_eff_d[3][3] = {{0}};
        for (int i = 0; i < 3; ++i) b_eff_d[i][i] = rw_valid[i] ? f64_clamp(g_hat[i], 0.0, 1.0) : 0.0;
        double min_sv = 0.0;
        f64_min_sv_3x3(b_eff_d, &min_sv, det_axis);
        if (min_sv < 0.08) {
            int max_idx = 0;
            for (int i = 1; i < 3; ++i) if (fabs(det_axis[i]) > fabs(det_axis[max_idx])) max_idx = i;
            if (det_axis[max_idx] < 0.0) for (int i = 0; i < 3; ++i) det_axis[i] = -det_axis[i];
            double dn = f64_vec3_norm(det_axis);
            if (dn > 1e-12) for (int i = 0; i < 3; ++i) det_axis[i] /= dn;
            has_det_ua = 1;
        }
    }
    if (has_det_ua) {
        s->underactuated_count += 1;
        s->underactuated_clear_count = 0;
        if (s->has_underactuated_axis || s->underactuated_count >= 5) {
            f64_vec3_copy(s->underactuated_axis, det_axis);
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

    double tau_base[3];
    if (s->has_underactuated_axis) {
        double dd = f64_vec3_dot(s->eso_d_hat, s->underactuated_axis);
        for (int i = 0; i < 3; ++i) tau_base[i] = tau_lqr[i] - (s->eso_d_hat[i] - dd * s->underactuated_axis[i]);
        double tau_mtq_typ = CCR64_M_LIM * 3.5e-5;
        double a_brk = 0.30 * (tau_mtq_typ / CCR64_J_AXIS);
        double th_d = f64_vec3_dot(rotvec_err, s->underactuated_axis);
        double om_d = f64_vec3_dot(omega_err, s->underactuated_axis);
        double om_max = fmin(0.015, sqrt(2.0 * a_brk * 0.6));
        double om_lin = sqrt(2.0 * a_brk * 0.04);
        double om_des_d = (fabs(th_d) <= 0.04)
            ? -(om_lin / 0.04) * th_d
            : -copysign(fmin(om_max, sqrt(2.0 * a_brk * fabs(th_d))), th_d);
        double k_d_mag = tau_mtq_typ / fmax(0.00018, 0.25 * om_lin);
        double g_ff_d = f64_vec3_dot(tau_ff, s->underactuated_axis);
        double tau_d_m = f64_clamp(-k_d_mag * (om_d - om_des_d) + g_ff_d, -4.0 * tau_mtq_typ, 4.0 * tau_mtq_typ);
        double tb_d = f64_vec3_dot(tau_base, s->underactuated_axis);
        for (int i = 0; i < 3; ++i) tau_base[i] += (tau_d_m - tb_d) * s->underactuated_axis[i];
    } else {
        for (int i = 0; i < 3; ++i) tau_base[i] = tau_lqr[i] - s->eso_d_hat[i];
    }
    double tb_n = f64_vec3_norm(tau_base);
    if (tb_n > CCR64_MAX_TAU_REQ) {
        double sc = CCR64_MAX_TAU_REQ / tb_n;
        for (int i = 0; i < 3; ++i) tau_base[i] *= sc;
    }
    uint32_t t4 = CCR_V4_PROF_NOW();
    step_out->block_time[3] = (uint32_t)(t4 - t3);

    /* 4. Symptoms */
    int rw_all_v = (rw_valid[0] && rw_valid[1] && rw_valid[2]) ? 1 : 0;
    if (s->has_last_cmd && s->sym_has_prev_rw && rw_all_v) {
        double u_exp_t[3];
        for (int i = 0; i < 3; ++i) {
            double uc = f64_clamp(s->last_cmd_rw[i], -CCR64_TAU_LIM, CCR64_TAU_LIM);
            u_exp_t[i] = cap_valid ? (g_hat[i] * uc + b_hat[i]) : uc;
            double uea = u_exp_t[i] + (s->sym_expected_tau_rw[i] - u_exp_t[i]) * c_eso;
            s->sym_expected_tau_rw[i] = u_exp_t[i] + (s->sym_expected_tau_rw[i] - u_exp_t[i]) * dec_eso;
            double tm = -CCR64_ROTOR_J * (m->rw_speed_rad_s[i] - s->sym_prev_rw_speed[i]) / dt_f;
            double rn = fabs(uea - tm) / CCR64_TAU_LIM;
            s->sym_resid_ema[i] = 0.75 * s->sym_resid_ema[i] + 0.25 * f64_clamp(rn, 0.0, 2.0);
        }
    }
    if (rw_all_v) {
        f64_vec3_copy(s->sym_prev_rw_speed, m->rw_speed_rad_s);
        s->sym_has_prev_rw = 1u;
    }
    if (s->has_last_cmd) {
        double df[3] = {s->last_cmd_tau_req[0] - s->last_cmd_tau_alloc[0],
                        s->last_cmd_tau_req[1] - s->last_cmd_tau_alloc[1],
                        s->last_cmd_tau_req[2] - s->last_cmd_tau_alloc[2]};
        double di = f64_vec3_norm(df) / CCR64_TAU_LIM;
        if (isfinite(di)) s->sym_deficit_ema = 0.75 * s->sym_deficit_ema + 0.25 * fmin(di, 3.0);
    }

    double max_res = fmax(s->sym_resid_ema[0], fmax(s->sym_resid_ema[1], s->sym_resid_ema[2]));
    double min_margin = cap_valid ? fmin(m_dir[0], fmin(m_dir[1], m_dir[2])) : 0.0;
    double deg_ind = fmax(f64_clamp(1.0 - min_margin, 0.0, 1.0), max_res);

    if (est_valid && gamma_obs >= 0.5 && f64_vec3_isfinite(s->eso_d_hat)) {
        for (int i = 0; i < 3; ++i) s->sym_dist_ema[i] = 0.94 * s->sym_dist_ema[i] + 0.06 * s->eso_d_hat[i];
    }

    double b_nom_m[3][3] = {{0}};
    double min_nom_sv = 0.0;
    if (cap_valid) {
        double dummy_u[3];
        for (int i = 0; i < 3; ++i) b_nom_m[i][i] = rw_valid[i] ? f64_clamp(g_hat[i], 0.0, 1.0) : 0.0;
        f64_min_sv_3x3(b_nom_m, &min_nom_sv, dummy_u);
    }

    double b_use[3] = {mag_ok ? m->mag_body_t[0] : 0.0, mag_ok ? m->mag_body_t[1] : 0.0, mag_ok ? m->mag_body_t[2] : 0.0};
    double mtq_caps[3] = {0.0, 0.0, 0.0};
    double min_tm = -1.0;
    if (cap_valid) {
        int inc_dist = (ang_err > 0.025 && ang_err < 0.35 && rate_err_norm < 0.06) ? 1 : 0;
        min_tm = 1.0;
        for (int i = 0; i < 3; ++i) {
            if (!rw_valid[i]) {
                min_tm = -1.0;
                continue;
            }
            double mc = 0.0;
            if (mag_ok) {
                for (int j = 0; j < 3; ++j) {
                    double ej[3] = {0.0, 0.0, 0.0}, tv[3];
                    ej[j] = 1.0;
                    f64_vec3_cross(ej, b_use, tv);
                    mc += fabs(tv[i] * CCR64_M_LIM);
                }
            }
            mtq_caps[i] = mc;
            double tn = CCR64_TAU_LIM * f64_clamp(g_hat[i], 0.0, 1.0);
            double d_i = inc_dist ? s->sym_dist_ema[i] : 0.0;
            double axm = (tn - fabs(b_hat[i] + d_i) + mc) / CCR64_TAU_LIM;
            if (axm < min_tm) min_tm = axm;
        }
        min_tm = f64_clamp(min_tm, -1.0, 1.0);
    }

    int est_ok_mom = (rw_all_v && est_valid && gamma_obs >= 0.70 && f64_vec4_isfinite(s->q_est) && f64_vec3_isfinite(s->omega_est)) ? 1 : 0;
    if (est_ok_mom) {
        double hb[3], R_ib[3][3], hi[3];
        for (int i = 0; i < 3; ++i) hb[i] = CCR64_J_AXIS * s->omega_est[i] + wheel_h_est[i];
        f64_quat_to_dcm(s->q_est, R_ib);
        for (int r = 0; r < 3; ++r) hi[r] = R_ib[r][0]*hb[0] + R_ib[r][1]*hb[1] + R_ib[r][2]*hb[2];
        if (s->sym_hist_count > 0) {
            int last_idx = (s->sym_hist_head + s->sym_hist_count - 1) % (int)CCR_SYM_HIST_LEN;
            if ((t - s->sym_h_tot_hist_t[last_idx]) > 2.0) {
                s->sym_hist_count = 0;
                s->sym_hist_head = 0;
            }
        }
        if (s->sym_hist_count == (int)CCR_SYM_HIST_LEN) {
            s->sym_hist_head = (s->sym_hist_head + 1) % (int)CCR_SYM_HIST_LEN;
            s->sym_hist_count--;
        }
        int ins_idx = (s->sym_hist_head + s->sym_hist_count) % (int)CCR_SYM_HIST_LEN;
        s->sym_h_tot_hist_t[ins_idx] = t;
        f64_vec3_copy(s->sym_h_tot_hist_vals[ins_idx], hi);
        s->sym_hist_count++;
        while (s->sym_hist_count > 2) {
            int sec_idx = (s->sym_hist_head + 1) % (int)CCR_SYM_HIST_LEN;
            if ((t - s->sym_h_tot_hist_t[sec_idx]) >= 10.0) {
                s->sym_hist_head = sec_idx;
                s->sym_hist_count--;
            } else break;
        }
        double span_s = t - s->sym_h_tot_hist_t[s->sym_hist_head];
        if (span_s >= 8.0 && ang_err < 0.35 && rate_err_norm < 0.04) {
            double tei[3], teb[3];
            for (int i = 0; i < 3; ++i) tei[i] = (hi[i] - s->sym_h_tot_hist_vals[s->sym_hist_head][i]) / span_s;
            for (int i = 0; i < 3; ++i) teb[i] = R_ib[0][i]*tei[0] + R_ib[1][i]*tei[1] + R_ib[2][i]*tei[2];
            for (int i = 0; i < 3; ++i) s->sym_h_dot_ext_ema[i] = 0.85 * s->sym_h_dot_ext_ema[i] + 0.15 * teb[i];
        } else {
            for (int i = 0; i < 3; ++i) s->sym_h_dot_ext_ema[i] *= 0.95;
        }
    } else {
        s->sym_hist_count = 0;
        s->sym_hist_head = 0;
        for (int i = 0; i < 3; ++i) s->sym_h_dot_ext_ema[i] *= 0.95;
    }

    double min_mm = -1.0;
    if (rw_all_v) {
        min_mm = 1.0;
        for (int i = 0; i < 3; ++i) {
            double h_i = wheel_h_est[i];
            double sh = (h_i >= 0.0) ? 1.0 : -1.0;
            double d_o = fmax(0.0, sh * s->sym_h_dot_ext_ema[i] - fmax(mtq_caps[i], 0.002));
            double mm = (CCR64_H_LIM - (fabs(h_i) + d_o * 35.0)) / CCR64_H_LIM;
            if (mm < min_mm) min_mm = mm;
        }
        min_mm = f64_clamp(min_mm, -1.0, 1.0);
    }

    double wall_def = 0.0;
    if (s->has_last_cmd && cap_valid) {
        for (int i = 0; i < 3; ++i) {
            double h_i = rw_valid[i] ? wheel_h_est[i] : 0.0;
            if (fabs(h_i) >= 0.96 * CCR64_H_LIM) {
                double ri = s->last_cmd_tau_req[i];
                double ai = s->last_cmd_tau_alloc[i];
                if (h_i > 0.0 && ri < -0.004) wall_def = fmax(wall_def, fmax(0.0, ai - ri) / CCR64_TAU_LIM);
                else if (h_i < 0.0 && ri > 0.004) wall_def = fmax(wall_def, fmax(0.0, ri - ai) / CCR64_TAU_LIM);
            }
        }
    }
    if (isfinite(wall_def)) s->sym_wall_deficit_ema = 0.75 * s->sym_wall_deficit_ema + 0.25 * fmin(wall_def, 3.0);

    double s_comb = f64_clamp((0.20 - fmin(min_tm, min_mm)) / 0.35, 0.0, 1.0);
    double s_sv = f64_clamp((0.12 - min_nom_sv) / 0.08, 0.0, 1.0);
    double s_wall = f64_clamp(s->sym_wall_deficit_ema / 0.25, 0.0, 1.0);
    double raw_inf = f64_clamp(fmax(s_comb, fmax(s_sv, 0.65 * s_wall)), 0.0, 1.0);
    s->sym_infeas_score_ema = 0.96 * s->sym_infeas_score_ema + 0.04 * raw_inf;
    uint32_t t5 = CCR_V4_PROF_NOW();
    step_out->block_time[4] = (uint32_t)(t5 - t4);

    /* 5. 30-dim Observation & Actor MLP */
    double obs[CCR_OBS_DIM];
    for (int i = 0; i < 3; ++i) {
        obs[0 + i]  = f64_clamp(rotvec_err[i] / 0.5, -3.0, 3.0);
        obs[3 + i]  = f64_clamp(omega_err[i] / 0.05, -3.0, 3.0);
        obs[6 + i]  = f64_clamp(tau_base[i] / CCR64_TAU_LIM, -3.0, 3.0);
        obs[9 + i]  = f64_clamp(s->prev_tau_rl_gated[i] / CCR64_EPS_G, -2.0, 2.0);
        obs[12 + i] = f64_clamp(wheel_h_est[i] / CCR64_H_LIM, -1.2, 1.2);
        obs[15 + i] = f64_clamp(b_use[i] / 5.0e-5, -2.0, 2.0);
        obs[18 + i] = cap_valid ? f64_clamp(m_dir[i], 0.0, 1.0) : 0.0;
        obs[21 + i] = cap_valid ? f64_clamp(g_hat[i], 0.0, 1.25) : 0.0;
        obs[26 + i] = f64_clamp(s->sym_resid_ema[i], 0.0, 2.0);
    }
    obs[24] = f64_clamp(gamma_obs, 0.0, 1.0);
    obs[25] = cap_conf;
    obs[29] = f64_clamp(att_std_rms / 0.02, 0.0, 3.0);
    for (int i = 0; i < CCR_OBS_DIM; ++i) if (!isfinite(obs[i])) obs[i] = 0.0;

    double raw_act[3] = {0.0, 0.0, 0.0};
    if (!ctrl->zero_residual) f64_actor_forward(obs, raw_act);
    uint32_t t_obs_end = CCR_V4_PROF_NOW();
    uint32_t dt_actor = (uint32_t)(t_obs_end - t5);

    /* 6. Supervisor M0-M4 */
    int hard_unsafe = (!est_valid || gamma_obs < 0.25 || data_age_s > 15.0 ||
                       !cap_valid || cap_stale || eff_rank == 0 || !f64_vec3_isfinite(raw_act)) ? 1 : 0;
    int rl_permitted = 0;
    double mode_trust = 0.0;
    if (hard_unsafe) {
        s->sup_mode = CCR_MODE_M3_UNSAFE;
        s->sup_healthy_count = 0;
        s->sup_recovery_hold_count = 0;
    } else {
        int fc = (min_nom_sv < 0.08 || min_tm < -0.005) ? 1 : 0;
        int mc = (min_mm < -0.01) ? 1 : 0;
        int wc = (s->sym_wall_deficit_ema > 0.08) ? 1 : 0;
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
            int contr = (max_res > 0.45 && cap_conf < 0.25) ? 1 : 0;
            s->sup_contradict_count = contr ? (s->sup_contradict_count + 1) : ((s->sup_contradict_count > 0) ? (s->sup_contradict_count - 1) : 0);
            if (s->sup_contradict_count >= 10) {
                s->sup_mode = CCR_MODE_M3_UNSAFE;
                s->sup_healthy_count = 0;
                s->sup_recovery_hold_count = 0;
            } else {
                int susp = (deg_ind > 0.15 || gamma_obs < 0.75) ? 1 : 0;
                int conf = (deg_ind > 0.25 && cap_conf >= 0.35) ? 1 : 0;
                int clr  = (deg_ind < 0.08 && gamma_obs >= 0.65) ? 1 : 0;
                if (s->sup_mode == CCR_MODE_M3_UNSAFE) {
                    if (gamma_obs >= 0.65) {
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
                mode_trust = s_mode_trust64[s->sup_mode];
            }
        }
    }
    uint32_t t_sup_end = CCR_V4_PROF_NOW();
    step_out->block_time[5] = (uint32_t)(t_sup_end - t_obs_end);

    /* 7. Deterministic Gate */
    double rho = 0.0, alpha = 0.0, tau_rl_gated[3] = {0.0, 0.0, 0.0};
    if (s->sup_mode == CCR_MODE_M3_UNSAFE || !rl_permitted) {
        s->gate_alpha_filtered = 0.0;
    } else {
        double sc = fmax(0.0, fabs(ang_err) - 0.0035) / 0.08
                  + fmax(0.0, fabs(rate_err_norm) - 0.0012) / 0.015
                  + fmax(0.0, max_res - 0.045) / 0.35;
        rho = f64_clamp((sc - 0.06) / 0.94, 0.0, 1.0);
        double t_obs = f64_clamp(gamma_obs, 0.0, 1.0);
        double t_cov = exp(-fmax(0.0, att_std_rms - 0.004) / 0.03);
        double t_ood = exp(-fmax(0.0, f64_vec3_norm(s->omega_est) - 0.12) / 0.15);
        double a_tgt = f64_clamp(mode_trust * fmin(t_obs, t_cov) * cap_conf * t_ood, 0.0, 1.0);
        if (a_tgt <= 0.0) s->gate_alpha_filtered = 0.0;
        else if (a_tgt < s->gate_alpha_filtered) s->gate_alpha_filtered = fmax(a_tgt, s->gate_alpha_filtered - 2.5 * dt_f);
        else s->gate_alpha_filtered = fmin(a_tgt, s->gate_alpha_filtered + 0.35 * dt_f);
        alpha = f64_clamp(s->gate_alpha_filtered, 0.0, 1.0);

        double tau_raw[3] = {raw_act[0] * CCR64_EPS_G, raw_act[1] * CCR64_EPS_G, raw_act[2] * CCR64_EPS_G};
        double rn = f64_vec3_norm(tau_raw);
        double rb[3] = {tau_raw[0], tau_raw[1], tau_raw[2]};
        if (rn > CCR64_EPS_G) for (int i = 0; i < 3; ++i) rb[i] *= (CCR64_EPS_G / rn);
        for (int i = 0; i < 3; ++i) tau_rl_gated[i] = rho * alpha * (m_dir[i] * rb[i]);
        double gn = f64_vec3_norm(tau_rl_gated);
        if (gn > CCR64_EPS_G) for (int i = 0; i < 3; ++i) tau_rl_gated[i] *= (CCR64_EPS_G / gn);
    }
    uint32_t t_gate_end = CCR_V4_PROF_NOW();
    step_out->block_time[6] = dt_actor + (uint32_t)(t_gate_end - t_sup_end);

    /* 8. Capability-Aware Allocator */
    double tau_req[3];
    for (int i = 0; i < 3; ++i) tau_req[i] = tau_base[i] + tau_rl_gated[i];
    double req_n = f64_vec3_norm(tau_req);
    if (req_n > CCR64_MAX_TAU_REQ) for (int i = 0; i < 3; ++i) tau_req[i] *= (CCR64_MAX_TAU_REQ / req_n);

    double b_eff[3][3] = {{0}}, bias_b[3] = {0.0, 0.0, 0.0}, u_min[3], u_max[3];
    for (int i = 0; i < 3; ++i) {
        u_min[i] = -CCR64_TAU_LIM;
        u_max[i] = CCR64_TAU_LIM;
        b_eff[i][i] = 1.0;
    }
    if (cap_valid) {
        for (int i = 0; i < 3; ++i) {
            if (!rw_valid[i]) {
                b_eff[i][i] = 0.0; u_min[i] = 0.0; u_max[i] = 0.0;
                continue;
            }
            double gi = f64_clamp(g_hat[i], 0.0, 1.5);
            b_eff[i][i] = gi;
            if (gi < 1e-3) {
                u_min[i] = 0.0; u_max[i] = 0.0;
            } else {
                u_max[i] = fmin(CCR64_TAU_LIM, fmax(0.0, pos_cap[i] / gi));
                u_min[i] = fmax(-CCR64_TAU_LIM, -fmax(0.0, neg_cap[i] / gi));
            }
            bias_b[i] = b_hat[i];
        }
    }

    double b_norm2 = f64_vec3_dot(b_use, b_use);
    double u_rw[3], m_cmd[3] = {0.0, 0.0, 0.0}, tau_rw[3], tau_mtq[3];
    double a_mtq[3][3] = {{0}};
    if (mag_ok) { a_mtq[0][0] = 1.0; a_mtq[1][1] = 1.0; a_mtq[2][2] = 1.0; }

    if (s->has_underactuated_axis && b_norm2 > 1e-12 && mag_ok) {
        double gd[3];
        f64_vec3_cross(b_use, s->underactuated_axis, gd);
        double gn2 = f64_vec3_dot(gd, gd);
        double td = f64_vec3_dot(tau_req, s->underactuated_axis);
        double m_des[3] = {0.0, 0.0, 0.0};
        if (gn2 > 1e-14) for (int i = 0; i < 3; ++i) m_des[i] = (td / gn2) * gd[i];
        double h_d = f64_vec3_dot(wheel_h_est, s->underactuated_axis), h_hl[3], hb_cr[3], m_unl[3];
        for (int i = 0; i < 3; ++i) h_hl[i] = wheel_h_est[i] - h_d * s->underactuated_axis[i];
        f64_vec3_cross(h_hl, b_use, hb_cr);
        for (int i = 0; i < 3; ++i) m_unl[i] = (2.0 * 0.004 / b_norm2) * hb_cr[i];
        if (gn2 > 1e-14) {
            double gn = sqrt(gn2), gh[3];
            for (int i = 0; i < 3; ++i) gh[i] = gd[i] / gn;
            double mud = f64_vec3_dot(m_unl, gh);
            for (int i = 0; i < 3; ++i) m_unl[i] -= mud * gh[i];
        }
        for (int i = 0; i < 3; ++i) m_cmd[i] = f64_clamp(m_des[i] + m_unl[i], -CCR64_M_LIM, CCR64_M_LIM);
        f64_vec3_cross(m_cmd, b_use, tau_mtq);
        double rw_tgt[3] = {tau_req[0] - bias_b[0] - tau_mtq[0],
                            tau_req[1] - bias_b[1] - tau_mtq[1],
                            tau_req[2] - bias_b[2] - tau_mtq[2]};
        f64_solve_box_lsq3(b_eff, rw_tgt, u_min, u_max, 1e-6, 30, u_rw);
        for (int i = 0; i < 3; ++i) tau_rw[i] = b_eff[i][i] * u_rw[i] + bias_b[i];
    } else {
        double rw_tgt[3] = {tau_req[0] - bias_b[0], tau_req[1] - bias_b[1], tau_req[2] - bias_b[2]};
        f64_solve_box_lsq3(b_eff, rw_tgt, u_min, u_max, 1e-6, 30, u_rw);
        for (int i = 0; i < 3; ++i) tau_rw[i] = b_eff[i][i] * u_rw[i] + bias_b[i];
        if (b_norm2 > 1e-12 && mag_ok) {
            double m_des[3] = {0.0, 0.0, 0.0};
            double tdef[3] = {tau_req[0] - tau_rw[0], tau_req[1] - tau_rw[1], tau_req[2] - tau_rw[2]};
            if (f64_vec3_norm(tdef) > 1e-7) {
                double crd[3];
                f64_vec3_cross(b_use, tdef, crd);
                for (int i = 0; i < 3; ++i) m_des[i] += crd[i] / b_norm2;
            }
            double hcr[3];
            f64_vec3_cross(wheel_h_est, b_use, hcr);
            for (int i = 0; i < 3; ++i) m_des[i] += (0.004 / b_norm2) * hcr[i];
            double m_lo[3] = {-CCR64_M_LIM, -CCR64_M_LIM, -CCR64_M_LIM};
            double m_hi[3] = {CCR64_M_LIM, CCR64_M_LIM, CCR64_M_LIM};
            f64_solve_box_lsq3(a_mtq, m_des, m_lo, m_hi, 1e-8, 15, m_cmd);
        }
        f64_vec3_cross(m_cmd, b_use, tau_mtq);
    }

    double tau_total[3] = {tau_rw[0] + tau_mtq[0], tau_rw[1] + tau_mtq[1], tau_rw[2] + tau_mtq[2]};
    f64_vec3_copy(s->last_cmd_rw, u_rw);
    f64_vec3_copy(s->last_cmd_tau_req, tau_req);
    f64_vec3_copy(s->last_cmd_tau_alloc, tau_total);
    f64_vec3_copy(s->last_allocated_tau, tau_total);
    f64_vec3_copy(s->prev_tau_rl_gated, tau_rl_gated);
    s->has_last_cmd = 1u;

    f64_vec3_copy(out->rw_torque_cmd_nm, u_rw);
    f64_vec3_copy(out->mtq_dipole_cmd_am2, m_cmd);
    f64_vec3_copy(out->tau_request_nm, tau_req);
    f64_vec3_copy(out->tau_allocated_nm, tau_total);
    f64_vec3_copy(out->tau_rl_gated_nm, tau_rl_gated);
    out->rho = rho;
    out->alpha = alpha;
    out->gamma_obs = gamma_obs;
    out->cap_conf = cap_conf;
    out->mode = s->sup_mode;
    out->authority_infeasible = s->sup_infeasible_latched;
    out->rl_enabled = (alpha > 1e-9 && rho > 1e-9 && !ctrl->zero_residual) ? 1u : 0u;
    out->status_flags = (s->sup_mode == CCR_MODE_M3_UNSAFE) ? CCR_STATUS_M3_ACTIVE : 0u;
    f64_vec3_copy(step_out->g_hat, g_hat);
    f64_vec3_copy(step_out->b_hat, b_hat);
    uint32_t t_end = CCR_V4_PROF_NOW();
    step_out->block_time[7] = (uint32_t)(t_end - t_gate_end);
    step_out->block_time[8] = (uint32_t)(t_end - t_step0);
}
