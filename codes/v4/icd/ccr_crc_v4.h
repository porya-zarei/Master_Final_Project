/* Portable C99 CRC-16/CCITT-FALSE, IEEE CRC-32, and SHA-256 primitives for ICD_V4. */
#ifndef CCR_CRC_V4_H
#define CCR_CRC_V4_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

uint16_t ccr_v4_crc16_ccitt(const uint8_t *data, size_t len);
uint32_t ccr_v4_crc32_ieee(const uint8_t *data, size_t len);

typedef struct {
    uint32_t state[8];
    uint64_t bitlen;
    uint8_t  data[64];
    size_t   datalen;
} ccr_v4_sha256_ctx_t;

void ccr_v4_sha256_init(ccr_v4_sha256_ctx_t *ctx);
void ccr_v4_sha256_update(ccr_v4_sha256_ctx_t *ctx, const uint8_t *data, size_t len);
void ccr_v4_sha256_final(ccr_v4_sha256_ctx_t *ctx, uint8_t hash[32]);

#ifdef __cplusplus
}
#endif

#endif /* CCR_CRC_V4_H */
