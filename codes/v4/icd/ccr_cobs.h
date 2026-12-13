/* Portable C99 zero-allocation COBS encoder/decoder (0x00 frame delimiter). */
#ifndef CCR_COBS_H
#define CCR_COBS_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Returns encoded byte length (excluding trailing 0x00 delimiter), or 0 on error. */
size_t ccr_cobs_encode(const uint8_t *in_buf, size_t in_len, uint8_t *out_buf, size_t out_cap);

/* Returns decoded byte length, or 0 on malformed COBS input or capacity overflow. */
size_t ccr_cobs_decode(const uint8_t *in_buf, size_t in_len, uint8_t *out_buf, size_t out_cap);

#ifdef __cplusplus
}
#endif

#endif /* CCR_COBS_H */
