/* C99 unit & fuzz verification for ICD_V4 codecs (COBS, CRC-16, CRC-32, SHA-256). */
#include "ccr_icd_v4.h"
#include "ccr_cobs.h"
#include "ccr_crc_v4.h"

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

    printf("{\"icd_v4_c_tests\": \"PASS\", \"crc_ok\": true, \"sha256_ok\": true, \"cobs_fuzz\": 1000}\n");
    return 0;
}
