/* Portable C99 static-memory math primitives for CCR v3 onboard controller. */
#include "ccr_math.h"

#include <math.h>
#include <stddef.h>

float ccr_clampf(float x, float lo, float hi) {
    if (x < lo) {
        return lo;
    }
    if (x > hi) {
        return hi;
    }
    return x;
}

void ccr_vec3_copy(float dst[3], const float src[3]) {
    dst[0] = src[0];
    dst[1] = src[1];
    dst[2] = src[2];
}

void ccr_vec3_zero(float dst[3]) {
    dst[0] = 0.0f;
    dst[1] = 0.0f;
    dst[2] = 0.0f;
}

float ccr_vec3_dot(const float a[3], const float b[3]) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

float ccr_vec3_norm(const float a[3]) {
    return sqrtf(ccr_vec3_dot(a, a));
}

void ccr_vec3_cross(const float a[3], const float b[3], float out[3]) {
    float x = a[1] * b[2] - a[2] * b[1];
    float y = a[2] * b[0] - a[0] * b[2];
    float z = a[0] * b[1] - a[1] * b[0];
    out[0] = x;
    out[1] = y;
    out[2] = z;
}

void ccr_quat_norm(float q[4]) {
    float n = sqrtf(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]);
    if (n > 1e-15f) {
        float inv = 1.0f / n;
        q[0] *= inv;
        q[1] *= inv;
        q[2] *= inv;
        q[3] *= inv;
    } else {
        q[0] = 1.0f;
        q[1] = 0.0f;
        q[2] = 0.0f;
        q[3] = 0.0f;
    }
}

void ccr_quat_canon(float q[4]) {
    ccr_quat_norm(q);
    if (q[0] < 0.0f) {
        q[0] = -q[0];
        q[1] = -q[1];
        q[2] = -q[2];
        q[3] = -q[3];
    }
}

void ccr_quat_conj(const float q[4], float out[4]) {
    out[0] = q[0];
    out[1] = -q[1];
    out[2] = -q[2];
    out[3] = -q[3];
}

void ccr_quat_mul(const float p[4], const float q[4], float out[4]) {
    float w = p[0] * q[0] - p[1] * q[1] - p[2] * q[2] - p[3] * q[3];
    float x = p[0] * q[1] + p[1] * q[0] + p[2] * q[3] - p[3] * q[2];
    float y = p[0] * q[2] - p[1] * q[3] + p[2] * q[0] + p[3] * q[1];
    float z = p[0] * q[3] + p[1] * q[2] - p[2] * q[1] + p[3] * q[0];
    out[0] = w;
    out[1] = x;
    out[2] = y;
    out[3] = z;
}

void ccr_quat_to_dcm(const float q[4], float r[3][3]) {
    float qn[4] = {q[0], q[1], q[2], q[3]};
    ccr_quat_norm(qn);
    float w = qn[0], x = qn[1], y = qn[2], z = qn[3];
    r[0][0] = 1.0f - 2.0f * (y * y + z * z);
    r[0][1] = 2.0f * (x * y - w * z);
    r[0][2] = 2.0f * (x * z + w * y);
    r[1][0] = 2.0f * (x * y + w * z);
    r[1][1] = 1.0f - 2.0f * (x * x + z * z);
    r[1][2] = 2.0f * (y * z - w * x);
    r[2][0] = 2.0f * (x * z - w * y);
    r[2][1] = 2.0f * (y * z + w * x);
    r[2][2] = 1.0f - 2.0f * (x * x + y * y);
}

void ccr_quat_from_rotvec(const float rv[3], float q[4]) {
    float ang = ccr_vec3_norm(rv);
    if (ang < 1e-8f) {
        q[0] = 1.0f;
        q[1] = 0.5f * rv[0];
        q[2] = 0.5f * rv[1];
        q[3] = 0.5f * rv[2];
        ccr_quat_norm(q);
        return;
    }
    float half = 0.5f * ang;
    float s = sinf(half) / ang;
    q[0] = cosf(half);
    q[1] = s * rv[0];
    q[2] = s * rv[1];
    q[3] = s * rv[2];
    ccr_quat_norm(q);
}

void ccr_quat_err_rotvec(const float q_err[4], float rv[3]) {
    float qc[4] = {q_err[0], q_err[1], q_err[2], q_err[3]};
    ccr_quat_canon(qc);
    float vn = sqrtf(qc[1] * qc[1] + qc[2] * qc[2] + qc[3] * qc[3]);
    if (vn < 1e-10f) {
        rv[0] = 2.0f * qc[1];
        rv[1] = 2.0f * qc[2];
        rv[2] = 2.0f * qc[3];
        return;
    }
    float ang = 2.0f * atan2f(vn, qc[0]);
    float s = ang / vn;
    rv[0] = s * qc[1];
    rv[1] = s * qc[2];
    rv[2] = s * qc[3];
}

void ccr_mat6_mul(const float a[6][6], const float b[6][6], float c[6][6]) {
    int i, j, k;
    for (i = 0; i < 6; ++i) {
        for (j = 0; j < 6; ++j) {
            float s = 0.0f;
            for (k = 0; k < 6; ++k) {
                s += a[i][k] * b[k][j];
            }
            c[i][j] = s;
        }
    }
}

void ccr_mat6_mul_bt(const float a[6][6], const float b[6][6], float c[6][6]) {
    int i, j, k;
    for (i = 0; i < 6; ++i) {
        for (j = 0; j < 6; ++j) {
            float s = 0.0f;
            for (k = 0; k < 6; ++k) {
                s += a[i][k] * b[j][k];
            }
            c[i][j] = s;
        }
    }
}

int ccr_mat3_inv(const float a[3][3], float inv[3][3]) {
    float c00 = a[1][1] * a[2][2] - a[1][2] * a[2][1];
    float c01 = -(a[1][0] * a[2][2] - a[1][2] * a[2][0]);
    float c02 = a[1][0] * a[2][1] - a[1][1] * a[2][0];
    float det = a[0][0] * c00 + a[0][1] * c01 + a[0][2] * c02;
    if (!isfinite(det) || fabsf(det) <= 1e-30f) {
        return -1;
    }
    float id = 1.0f / det;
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

int ccr_mat3_solve(const float a[3][3], const float b[3], float x[3]) {
    float inv[3][3];
    if (ccr_mat3_inv(a, inv) != 0) {
        x[0] = 0.0f;
        x[1] = 0.0f;
        x[2] = 0.0f;
        return -1;
    }
    for (int i = 0; i < 3; ++i) {
        x[i] = inv[i][0] * b[0] + inv[i][1] * b[1] + inv[i][2] * b[2];
    }
    return 0;
}

void ccr_solve_box_lsq3(
    const float b_mat[3][3],
    const float target[3],
    const float u_min[3],
    const float u_max[3],
    float reg,
    int max_iters,
    float u_out[3]
) {
    float h[3][3];
    float g[3];
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) {
            float s = (i == j) ? reg : 0.0f;
            for (int k = 0; k < 3; ++k) {
                s += b_mat[k][i] * b_mat[k][j];
            }
            h[i][j] = s;
        }
        float sg = 0.0f;
        for (int k = 0; k < 3; ++k) {
            sg += b_mat[k][i] * target[k];
        }
        g[i] = sg;
    }

    float u[3] = {0.0f, 0.0f, 0.0f};
    (void)ccr_mat3_solve(h, g, u);
    for (int i = 0; i < 3; ++i) {
        u[i] = ccr_clampf(u[i], u_min[i], u_max[i]);
    }

    for (int it = 0; it < max_iters; ++it) {
        float max_delta = 0.0f;
        for (int i = 0; i < 3; ++i) {
            float di = h[i][i];
            if (di <= 1e-15f || u_max[i] <= u_min[i] + 1e-15f) {
                u[i] = ccr_clampf(u[i], u_min[i], u_max[i]);
                continue;
            }
            float dot_hu = h[i][0] * u[0] + h[i][1] * u[1] + h[i][2] * u[2];
            float r_i = g[i] - dot_hu + di * u[i];
            float u_new = ccr_clampf(r_i / di, u_min[i], u_max[i]);
            float d = fabsf(u_new - u[i]);
            if (d > max_delta) {
                max_delta = d;
            }
            u[i] = u_new;
        }
        if (max_delta < 1e-11f) {
            break;
        }
    }
    ccr_vec3_copy(u_out, u);
}

void ccr_min_sv_3x3(const float m[3][3], float *min_sv, float u_min_vec[3]) {
    /* M M^T symmetric 3x3 Jacobi eigensolver -> eigenvalues are sigma_k^2, eigenvectors U */
    float a[3][3];
    float v[3][3];
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) {
            v[i][j] = (i == j) ? 1.0f : 0.0f;
            float s = 0.0f;
            for (int k = 0; k < 3; ++k) {
                s += m[i][k] * m[j][k];
            }
            a[i][j] = s;
        }
    }
    for (int sweep = 0; sweep < 20; ++sweep) {
        for (int p = 0; p < 2; ++p) {
            for (int q = p + 1; q < 3; ++q) {
                float apq = a[p][q];
                if (fabsf(apq) <= 1e-20f) {
                    continue;
                }
                float tau = (a[q][q] - a[p][p]) / (2.0f * apq);
                float t = (tau >= 0.0f) ? (1.0f / (tau + sqrtf(1.0f + tau * tau)))
                                        : (-1.0f / (-tau + sqrtf(1.0f + tau * tau)));
                float c = 1.0f / sqrtf(1.0f + t * t);
                float s = t * c;
                float app = a[p][p] - t * apq;
                float aqq = a[q][q] + t * apq;
                a[p][p] = app;
                a[q][q] = aqq;
                a[p][q] = 0.0f;
                a[q][p] = 0.0f;
                for (int r = 0; r < 3; ++r) {
                    if (r != p && r != q) {
                        float arp = a[r][p];
                        float arq = a[r][q];
                        a[r][p] = c * arp - s * arq;
                        a[p][r] = a[r][p];
                        a[r][q] = s * arp + c * arq;
                        a[q][r] = a[r][q];
                    }
                    float vrp = v[r][p];
                    float vrq = v[r][q];
                    v[r][p] = c * vrp - s * vrq;
                    v[r][q] = s * vrp + c * vrq;
                }
            }
        }
    }
    int min_idx = 0;
    for (int i = 1; i < 3; ++i) {
        if (a[i][i] < a[min_idx][min_idx]) {
            min_idx = i;
        }
    }
    float ev = a[min_idx][min_idx];
    *min_sv = (ev > 0.0f) ? sqrtf(ev) : 0.0f;
    u_min_vec[0] = v[0][min_idx];
    u_min_vec[1] = v[1][min_idx];
    u_min_vec[2] = v[2][min_idx];
}

uint32_t ccr_crc32(const uint8_t *data, size_t len) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= (uint32_t)data[i];
        for (int b = 0; b < 8; ++b) {
            uint32_t mask = (uint32_t)(-(int32_t)(crc & 1u));
            crc = (crc >> 1) ^ (0xEDB88320u & mask);
        }
    }
    return ~crc;
}
