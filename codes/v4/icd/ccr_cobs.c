/* Portable C99 zero-allocation COBS encoder/decoder. */
#include "ccr_cobs.h"

size_t ccr_cobs_encode(const uint8_t *in_buf, size_t in_len, uint8_t *out_buf, size_t out_cap) {
    if (!in_buf || !out_buf || in_len == 0u) {
        return 0u;
    }
    size_t read_idx = 0u;
    size_t write_idx = 1u;
    size_t code_idx = 0u;
    uint8_t code = 1u;

    while (read_idx < in_len) {
        if (in_buf[read_idx] == 0u) {
            if (code_idx >= out_cap) return 0u;
            out_buf[code_idx] = code;
            code = 1u;
            code_idx = write_idx++;
            read_idx++;
        } else {
            if (write_idx >= out_cap) return 0u;
            out_buf[write_idx++] = in_buf[read_idx++];
            code++;
            if (code == 0xFFu) {
                if (code_idx >= out_cap) return 0u;
                out_buf[code_idx] = code;
                code = 1u;
                code_idx = write_idx++;
            }
        }
    }
    if (code_idx >= out_cap) return 0u;
    out_buf[code_idx] = code;
    return write_idx;
}

size_t ccr_cobs_decode(const uint8_t *in_buf, size_t in_len, uint8_t *out_buf, size_t out_cap) {
    if (!in_buf || !out_buf || in_len == 0u) {
        return 0u;
    }
    size_t read_idx = 0u;
    size_t write_idx = 0u;

    while (read_idx < in_len) {
        uint8_t code = in_buf[read_idx];
        if (code == 0u || (read_idx + (size_t)code) > in_len) {
            return 0u;
        }
        read_idx++;
        for (uint8_t i = 1u; i < code; ++i) {
            if (in_buf[read_idx] == 0u || write_idx >= out_cap) {
                return 0u;
            }
            out_buf[write_idx++] = in_buf[read_idx++];
        }
        if (code < 0xFFu && read_idx < in_len) {
            if (write_idx >= out_cap) {
                return 0u;
            }
            out_buf[write_idx++] = 0u;
        }
    }
    return write_idx;
}
