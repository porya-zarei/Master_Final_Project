/* C99 unit & fuzz verification for ICD_V4 codecs (COBS, CRC-16, CRC-32, SHA-256). */
#include "ccr_icd_v4.h"
#include "ccr_cobs.h"
#include "ccr_crc_v4.h"
#include "ccr_controller.h"
#include "ccr_controller_v4.h"
#include "ccr_controller_v4_f64.h"

#include <math.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

static uint32_t xorshift32(uint32_t *s) {
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *s = x;
    return x;
}

int main(void) {
    /* 1. Standard CRC-16/CCITT-FALSE & CRC-32 ("123456789") */
    const uint8_t vec[] = {'1','2','3','4','5','6','7','8','9'};
    uint16_t c16 = ccr_v4_crc16_ccitt(vec, sizeof(vec));
    uint32_t c32 = ccr_v4_crc32_ieee(vec, sizeof(vec));
    if (c16 != 0x29B1u) {
        fprintf(stderr, "CRC-16 mismatch: got 0x%04X expected 0x29B1\n", c16);
        return 1;
    }
    if (c32 != 0xCBF43926u) {
        fprintf(stderr, "CRC-32 mismatch: got 0x%08X expected 0xCBF43926\n", c32);
        return 2;
    }

    /* 2. SHA-256 NIST vector ("abc") */
    const uint8_t abc[] = {'a','b','c'};
    const uint8_t exp_abc[32] = {
        0xba,0x78,0x16,0xbf,0x8f,0x01,0xcf,0xea,0x41,0x41,0x40,0xde,0x5d,0xae,0x22,0x23,
        0xb0,0x03,0x61,0xa3,0x96,0x17,0x7a,0x9c,0xb4,0x10,0xff,0x61,0xf2,0x00,0x15,0xad
    };
    uint8_t digest[32];
    ccr_v4_sha256_ctx_t sctx;
    ccr_v4_sha256_init(&sctx);
    ccr_v4_sha256_update(&sctx, abc, sizeof(abc));
    ccr_v4_sha256_final(&sctx, digest);
    if (memcmp(digest, exp_abc, 32u) != 0) {
        fprintf(stderr, "SHA-256('abc') mismatch\n");
        return 3;
    }

    /* 3. COBS roundtrip across 1000 random + zero-heavy payloads & malformed decoding */
    uint32_t rng = 0x12345678u;
    uint8_t in_buf[300], enc_buf[310], dec_buf[300];
    for (int t = 0; t < 1000; ++t) {
        size_t len = (size_t)((xorshift32(&rng) % 280u) + 1u);
        for (size_t i = 0u; i < len; ++i) {
            uint32_t r = xorshift32(&rng);
            in_buf[i] = ((r & 3u) == 0u) ? 0u : (uint8_t)(r & 0xFFu);
        }
        size_t elen = ccr_cobs_encode(in_buf, len, enc_buf, sizeof(enc_buf));
        if (elen == 0u) return 4;
        for (size_t i = 0u; i < elen; ++i) {
            if (enc_buf[i] == 0u) return 5;
        }
        size_t dlen = ccr_cobs_decode(enc_buf, elen, dec_buf, sizeof(dec_buf));
        if (dlen != len || memcmp(in_buf, dec_buf, len) != 0) return 6;

        /* Inject bad delimiter or truncated frame -> must return 0 safely */
        if (elen > 2u) {
            enc_buf[elen / 2u] = 0u;
            if (ccr_cobs_decode(enc_buf, elen, dec_buf, sizeof(dec_buf)) != 0u) return 7;
        }
    }
    /* Oversized decode cap rejection */
    in_buf[0] = 0x11u; in_buf[1] = 0x22u;
    size_t e2 = ccr_cobs_encode(in_buf, 2u, enc_buf, sizeof(enc_buf));
    if (ccr_cobs_decode(enc_buf, e2, dec_buf, 1u) != 0u) return 8;

    /* 4. Multi-step parity between v3 ccr_step (double time) and v4 ccr_v4_step (pure float32) */
    ccr_controller_t c3;
    ccr_controller_v4_t c4;
    ccr_init(&c3, 0u, 0u);
    ccr_v4_init(&c4, 0u, 0u);
    float q_init[4] = {0.98f, 0.12f, -0.08f, 0.13f};
    float w_init[3] = {0.01f, -0.02f, 0.005f};
    ccr_reset(&c3, q_init, w_init, 0.0);
    ccr_v4_reset(&c4, q_init, w_init, 0.0f);
    for (int k = 0; k < 40; ++k) {
        ccr_meas_t m3;
        ccr_meas_v4_t m4;
        memset(&m3, 0, sizeof(m3));
        m3.time_s = (double)k * 0.2;
        m3.dt_s = 0.2f;
        m3.valid_mask = 0x7Fu;
        m3.gyro_rad_s[0] = 0.01f; m3.gyro_rad_s[1] = -0.015f; m3.gyro_rad_s[2] = 0.005f;
        m3.st_q_ib[0] = 0.99f; m3.st_q_ib[1] = 0.1f; m3.st_q_ib[2] = -0.05f; m3.st_q_ib[3] = 0.08f;
        m3.mag_body_t[0] = 2.0e-5f; m3.mag_body_t[1] = -1.0e-5f; m3.mag_body_t[2] = 3.0e-5f;
        m3.rw_speed_rad_s[0] = (float)k * 1.2f;
        m3.rw_speed_rad_s[1] = -(float)k * 0.8f;
        m3.rw_speed_rad_s[2] = (float)k * 0.5f;
        m3.ref_q_ir[0] = 1.0f;

        memset(&m4, 0, sizeof(m4));
        m4.time_s = (float)k * 0.2f;
        m4.dt_s = m3.dt_s;
        m4.valid_mask = m3.valid_mask;
        memcpy(m4.gyro_rad_s, m3.gyro_rad_s, sizeof(m4.gyro_rad_s));
        memcpy(m4.st_q_ib, m3.st_q_ib, sizeof(m4.st_q_ib));
        memcpy(m4.mag_body_t, m3.mag_body_t, sizeof(m4.mag_body_t));
        memcpy(m4.rw_speed_rad_s, m3.rw_speed_rad_s, sizeof(m4.rw_speed_rad_s));
        memcpy(m4.ref_q_ir, m3.ref_q_ir, sizeof(m4.ref_q_ir));

        ccr_cmd_t o3;
        ccr_v4_step_out_t o4;
        ccr_step(&c3, &m3, &o3);
        ccr_v4_step(&c4, &m4, &o4);
        for (int a = 0; a < 3; ++a) {
            if (fabsf(o3.rw_torque_cmd_nm[a] - o4.cmd.rw_torque_cmd_nm[a]) > 1e-6f) return 9;
            if (fabsf(o3.mtq_dipole_cmd_am2[a] - o4.cmd.mtq_dipole_cmd_am2[a]) > 1e-5f) return 10;
        }
        if (o3.mode != o4.cmd.mode) return 11;
    }

    /* 5. Multi-step parity between v4 float32 and v4 float64 controllers */
    ccr_controller_v4_f64_t c64;
    ccr_v4_f64_init(&c64, 0u, 0u);
    double q64[4] = {0.98, 0.12, -0.08, 0.13};
    double w64[3] = {0.01, -0.02, 0.005};
    ccr_v4_f64_reset(&c64, q64, w64, 0.0);
    ccr_v4_init(&c4, 0u, 0u);
    ccr_v4_reset(&c4, q_init, w_init, 0.0f);
    for (int k = 0; k < 40; ++k) {
        ccr_meas_v4_t m4;
        ccr_meas_v4_f64_t m64;
        memset(&m4, 0, sizeof(m4));
        memset(&m64, 0, sizeof(m64));
        m4.time_s = (float)k * 0.2f;
        m4.dt_s = 0.2f;
        m4.valid_mask = 0x7Fu;
        m4.gyro_rad_s[0] = 0.01f; m4.gyro_rad_s[1] = -0.015f; m4.gyro_rad_s[2] = 0.005f;
        m4.st_q_ib[0] = 0.99f; m4.st_q_ib[1] = 0.1f; m4.st_q_ib[2] = -0.05f; m4.st_q_ib[3] = 0.08f;
        m4.mag_body_t[0] = 2.0e-5f; m4.mag_body_t[1] = -1.0e-5f; m4.mag_body_t[2] = 3.0e-5f;
        m4.rw_speed_rad_s[0] = (float)k * 1.2f;
        m4.rw_speed_rad_s[1] = -(float)k * 0.8f;
        m4.rw_speed_rad_s[2] = (float)k * 0.5f;
        m4.ref_q_ir[0] = 1.0f;

        m64.time_s = (double)m4.time_s;
        m64.dt_s = (double)m4.dt_s;
        m64.valid_mask = m4.valid_mask;
        for (int a = 0; a < 3; ++a) {
            m64.gyro_rad_s[a] = (double)m4.gyro_rad_s[a];
            m64.mag_body_t[a] = (double)m4.mag_body_t[a];
            m64.rw_speed_rad_s[a] = (double)m4.rw_speed_rad_s[a];
            m64.ref_omega_r[a] = (double)m4.ref_omega_r[a];
        }
        for (int a = 0; a < 4; ++a) {
            m64.st_q_ib[a] = (double)m4.st_q_ib[a];
            m64.ref_q_ir[a] = (double)m4.ref_q_ir[a];
        }
        ccr_v4_step_out_t o4;
        ccr_v4_f64_step_out_t o64;
        ccr_v4_step(&c4, &m4, &o4);
        ccr_v4_f64_step(&c64, &m64, &o64);
        for (int a = 0; a < 3; ++a) {
            if (fabs((double)o4.cmd.rw_torque_cmd_nm[a] - o64.cmd.rw_torque_cmd_nm[a]) > 1e-4) return 12;
            if (fabs((double)o4.cmd.mtq_dipole_cmd_am2[a] - o64.cmd.mtq_dipole_cmd_am2[a]) > 2e-2) return 13;
        }
        if (o4.cmd.mode != o64.cmd.mode) return 14;
    }

    printf("{\"icd_v4_c_tests\": \"PASS\", \"crc_ok\": true, \"sha256_ok\": true, \"cobs_fuzz\": 1000, \"ctrl_v4_parity_steps\": 40, \"f64_parity_steps\": 40}\n");
    return 0;
}
