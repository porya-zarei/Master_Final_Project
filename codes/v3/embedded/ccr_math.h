/* Portable C99 static-memory math library for CCR v3 onboard controller (no malloc, no BLAS). */
#ifndef CCR_MATH_H
#define CCR_MATH_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint64_t flops_add_sub;
    uint64_t flops_mul_div;
    uint64_t flops_transcendental;
} ccr_flop_counter_t;

void ccr_vec3_copy(float dst[3], const float src[3]);
void ccr_vec3_zero(float dst[3]);
float ccr_vec3_dot(const float a[3], const float b[3]);
float ccr_vec3_norm(const float a[3]);
void ccr_vec3_cross(const float a[3], const float b[3], float out[3]);
float ccr_clampf(float x, float lo, float hi);

void ccr_quat_norm(float q[4]);
void ccr_quat_canon(float q[4]);
void ccr_quat_conj(const float q[4], float out[4]);
void ccr_quat_mul(const float p[4], const float q[4], float out[4]);
void ccr_quat_to_dcm(const float q[4], float r[3][3]);
void ccr_quat_from_rotvec(const float rv[3], float q[4]);
void ccr_quat_err_rotvec(const float q_err[4], float rv[3]);

void ccr_mat6_mul(const float a[6][6], const float b[6][6], float c[6][6]);
void ccr_mat6_mul_bt(const float a[6][6], const float b[6][6], float c[6][6]);
int ccr_mat3_inv(const float a[3][3], float inv[3][3]);
int ccr_mat3_solve(const float a[3][3], const float b[3], float x[3]);

void ccr_solve_box_lsq3(
    const float b_mat[3][3],
    const float target[3],
    const float u_min[3],
    const float u_max[3],
    float reg,
    int max_iters,
    float u_out[3]
);

/* Compute smallest singular value & left singular vector of 3x3 diagonal/general matrix M. */
void ccr_min_sv_3x3(const float m[3][3], float *min_sv, float u_min_vec[3]);

uint32_t ccr_crc32(const uint8_t *data, size_t len);

#ifdef __cplusplus
}
#endif

#endif /* CCR_MATH_H */
