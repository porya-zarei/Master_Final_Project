/* Transport-agnostic little-endian Interface Control Document (ICD_V4). */
#ifndef CCR_ICD_V4_H
#define CCR_ICD_V4_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CCR_V4_MAGIC           0x56C4u /* little-endian bytes: C4 56 */
#define CCR_V4_VERSION         4u

#define CCR_V4_MSG_HELLO_REQ   0x01u
#define CCR_V4_MSG_HELLO_RSP   0x81u
#define CCR_V4_MSG_CFG_RESET   0x02u
#define CCR_V4_MSG_CFG_ACK     0x82u
#define CCR_V4_MSG_SENSOR      0x03u
#define CCR_V4_MSG_ACTUATOR    0x04u
#define CCR_V4_MSG_TELEMETRY   0x05u
#define CCR_V4_MSG_HEARTBEAT   0x06u

#define CCR_V4_FLAG_ZERO_RES   (1u << 0)
#define CCR_V4_FLAG_INT8_ACT   (1u << 1)
#define CCR_V4_FLAG_STEP_RESP_PAIR (1u << 2) /* ACTUATOR (80 B) + TELEMETRY (96 B) coalesced */

#define CCR_V4_TGT_SIL_HOST    0u
#define CCR_V4_TGT_T1_STM32H5  1u
#define CCR_V4_TGT_T2_RPI5     2u

#define CCR_V4_PREC_FLOAT32    0u
#define CCR_V4_PREC_FLOAT64    1u

#define CCR_V4_RUN_MODE_L      0u
#define CCR_V4_RUN_MODE_RT     1u

#define CCR_V4_N_MISS_SAFE     2u

#pragma pack(push, 1)

typedef struct {
    uint16_t magic;
    uint8_t  version;
    uint8_t  msg_type;
    uint16_t payload_len;
    uint32_t seq;
    uint16_t flags;
} ccr_v4_hdr_t; /* 12 B */

typedef struct {
    uint32_t req_nonce;
    uint64_t host_time_us;
    uint8_t  expected_target_id;
    uint8_t  expected_precision;
    uint16_t reserved;
} ccr_v4_hello_req_t; /* 16 B */

typedef struct {
    uint16_t protocol_version;
    uint8_t  target_id;
    uint8_t  precision;
    uint8_t  arm_mode;
    uint8_t  reserved0[3];
    uint8_t  binary_sha256[32];
    uint8_t  weights_sha256[32];
    char     git_commit[8];
    char     compiler_id[24];
    uint32_t build_flags_crc32;
    uint32_t clock_hz;
    uint64_t uptime_us;
    uint64_t reserved1;
} ccr_v4_hello_rsp_t; /* 128 B */

typedef struct {
    int32_t  seed;
    uint8_t  zero_residual;
    uint8_t  run_mode;
    uint8_t  reserved[2];
    uint32_t step_dt_us;
    uint64_t t0_us;
    float    q_init[4];
    float    omega_init[3];
} ccr_v4_config_reset_t; /* 48 B */

typedef struct {
    int32_t  seed;
    uint8_t  status;
    uint8_t  zero_residual;
    uint8_t  run_mode;
    uint8_t  reserved;
    uint64_t target_time_us;
} ccr_v4_ack_t; /* 16 B */

typedef struct {
    uint64_t host_tx_us;
    uint64_t sim_time_us;
    uint32_t dt_us;
    uint16_t st_age_ms;
    uint16_t valid_flags;
    float    q_st_meas[4];
    float    omega_gyro_meas[3];
    float    mag_body_meas[3];
    float    rw_speed_meas[3];
    float    q_ref[4];
    float    omega_ref[3];
} ccr_v4_sensor_frame_t; /* 104 B */

typedef struct {
    uint32_t seq_ack;
    uint64_t target_rx_us;
    uint64_t target_tx_us;
    uint32_t step_cycles_or_ns;
    float    rw_torque_cmd[3];
    float    mtq_dipole_cmd[3];
    float    tau_rl_gated[3];
    float    tau_allocated[3];
    uint8_t  sup_mode;
    uint8_t  infeasible_latch;
    uint8_t  rl_enabled;
    uint8_t  status_flags;
    uint16_t crc_err_count;
    uint16_t missed_steps;
} ccr_v4_actuator_frame_t; /* 80 B */

typedef struct {
    float    tau_request[3];
    float    rho;
    float    alpha;
    float    gamma_obs;
    float    cap_conf;
    float    g_hat[3];
    float    b_hat[3];
    uint32_t block_time[9];
    uint32_t stack_hwm_bytes;
    uint16_t fault_or_throttle_flags;
    int16_t  temp_deci_c;
} ccr_v4_telemetry_t; /* 96 B */

typedef struct {
    uint64_t t1_host_tx_us;
    uint64_t t2_tgt_rx_us;
    uint64_t t3_tgt_tx_us;
} ccr_v4_heartbeat_t; /* 24 B */

#pragma pack(pop)

/* C99 compile-time packed layout checks */
typedef char ccr_v4_chk_hdr[(sizeof(ccr_v4_hdr_t) == 12u) ? 1 : -1];
typedef char ccr_v4_chk_hreq[(sizeof(ccr_v4_hello_req_t) == 16u) ? 1 : -1];
typedef char ccr_v4_chk_hrsp[(sizeof(ccr_v4_hello_rsp_t) == 128u) ? 1 : -1];
typedef char ccr_v4_chk_cfg[(sizeof(ccr_v4_config_reset_t) == 48u) ? 1 : -1];
typedef char ccr_v4_chk_ack[(sizeof(ccr_v4_ack_t) == 16u) ? 1 : -1];
typedef char ccr_v4_chk_sen[(sizeof(ccr_v4_sensor_frame_t) == 104u) ? 1 : -1];
typedef char ccr_v4_chk_act[(sizeof(ccr_v4_actuator_frame_t) == 80u) ? 1 : -1];
typedef char ccr_v4_chk_tel[(sizeof(ccr_v4_telemetry_t) == 96u) ? 1 : -1];
typedef char ccr_v4_chk_hb[(sizeof(ccr_v4_heartbeat_t) == 24u) ? 1 : -1];

#ifdef __cplusplus
}
#endif

#endif /* CCR_ICD_V4_H */
