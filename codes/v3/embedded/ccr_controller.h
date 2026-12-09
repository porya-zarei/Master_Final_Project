/* Portable C99 static-memory CCR v3 onboard controller interface (Part C4). */
#ifndef CCR_CONTROLLER_H
#define CCR_CONTROLLER_H

#include "ccr_icd.h"
#include "ccr_math.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    ccr_state_t state;
    uint8_t zero_residual;
    uint8_t int8_actor;
} ccr_controller_t;

void ccr_init(ccr_controller_t *ctrl, uint8_t zero_residual, uint8_t int8_actor);

void ccr_reset(
    ccr_controller_t *ctrl,
    const float q_ib_init[4],
    const float omega_init[3],
    double time_s
);

void ccr_step(
    ccr_controller_t *ctrl,
    const ccr_meas_t *meas,
    ccr_cmd_t *cmd_out
);

/* Analytical per-step nominal op count breakdown matching COMPUTE_INVENTORY.md. */
void ccr_get_step_op_counts(ccr_flop_counter_t *counts_out);

#ifdef __cplusplus
}
#endif

#endif /* CCR_CONTROLLER_H */
