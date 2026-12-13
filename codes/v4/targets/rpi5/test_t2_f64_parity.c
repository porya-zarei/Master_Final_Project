/* Pure float64 P-H6 parity harness reading packed double frames on stdin and writing stdout. */
#include "ccr_controller_v4_f64.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#pragma pack(push, 1)
typedef struct {
    uint8_t zero_residual;
    uint8_t pad[7];
    double  t0_s;
    double  q_init[4];
    double  omega_init[3];
} f64_reset_rec_t; /* 72 B */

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
} f64_step_in_t; /* 184 B */

typedef struct {
    double  rw_torque_cmd_nm[3];
    double  mtq_dipole_cmd_am2[3];
    double  tau_rl_gated_nm[3];
    double  tau_allocated_nm[3];
    uint8_t mode;
    uint8_t pad[7];
} f64_step_out_t; /* 104 B */
#pragma pack(pop)

int main(void) {
    ccr_controller_v4_f64_t ctrl;
    ccr_v4_f64_init(&ctrl, 0u, 0u);

    uint8_t tag = 0u;
    while (fread(&tag, 1u, 1u, stdin) == 1u) {
        if (tag == (uint8_t)'R') {
            f64_reset_rec_t r;
            if (fread(&r, sizeof(r), 1u, stdin) != 1u) return 1;
            ccr_v4_f64_init(&ctrl, r.zero_residual ? 1u : 0u, 0u);
            ccr_v4_f64_reset(&ctrl, r.q_init, r.omega_init, r.t0_s);
        } else if (tag == (uint8_t)'S') {
            f64_step_in_t si;
            if (fread(&si, sizeof(si), 1u, stdin) != 1u) return 2;
            ccr_meas_v4_f64_t m;
            m.time_s = si.time_s;
            m.dt_s = si.dt_s;
            m.valid_mask = si.valid_mask;
            m.reserved = si.reserved;
            memcpy(m.gyro_rad_s, si.gyro_rad_s, sizeof(m.gyro_rad_s));
            memcpy(m.st_q_ib, si.st_q_ib, sizeof(m.st_q_ib));
            m.st_age_s = si.st_age_s;
            memcpy(m.mag_body_t, si.mag_body_t, sizeof(m.mag_body_t));
            memcpy(m.rw_speed_rad_s, si.rw_speed_rad_s, sizeof(m.rw_speed_rad_s));
            memcpy(m.ref_q_ir, si.ref_q_ir, sizeof(m.ref_q_ir));
            memcpy(m.ref_omega_r, si.ref_omega_r, sizeof(m.ref_omega_r));

            ccr_v4_f64_step_out_t out;
            memset(&out, 0, sizeof(out));
            ccr_v4_f64_step(&ctrl, &m, &out);

            f64_step_out_t rec;
            memset(&rec, 0, sizeof(rec));
            memcpy(rec.rw_torque_cmd_nm, out.cmd.rw_torque_cmd_nm, sizeof(rec.rw_torque_cmd_nm));
            memcpy(rec.mtq_dipole_cmd_am2, out.cmd.mtq_dipole_cmd_am2, sizeof(rec.mtq_dipole_cmd_am2));
            memcpy(rec.tau_rl_gated_nm, out.cmd.tau_rl_gated_nm, sizeof(rec.tau_rl_gated_nm));
            memcpy(rec.tau_allocated_nm, out.cmd.tau_allocated_nm, sizeof(rec.tau_allocated_nm));
            rec.mode = out.cmd.mode;
            if (fwrite(&rec, sizeof(rec), 1u, stdout) != 1u) return 3;
            fflush(stdout);
        } else {
            return 4;
        }
    }
    return 0;
}
