/* Portable C99 UDP SIL server implementing ICD_V3 framing (`ccr_icd.h`). */
#define _POSIX_C_SOURCE 200809L

#include "ccr_controller.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#  ifndef WIN32_LEAN_AND_MEAN
#    define WIN32_LEAN_AND_MEAN
#  endif
#  include <winsock2.h>
#  include <ws2tcpip.h>
   typedef SOCKET sock_t;
#  define SOCK_INVALID INVALID_SOCKET
#  define CLOSE_SOCK(s) closesocket(s)
#else
#  include <arpa/inet.h>
#  include <netinet/in.h>
#  include <sys/socket.h>
#  include <unistd.h>
   typedef int sock_t;
#  define SOCK_INVALID (-1)
#  define CLOSE_SOCK(s) close(s)
#endif

static ccr_controller_t g_ctrl;

int main(int argc, char **argv) {
    int port = 19001;
    int bind_any = 0;
    if (argc > 1) {
        port = atoi(argv[1]);
        if (port <= 0) port = 19001;
    }
    if (argc > 2 && strcmp(argv[2], "any") == 0) {
        bind_any = 1;
    }

#ifdef _WIN32
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        fprintf(stderr, "WSAStartup failed\n");
        return 1;
    }
#endif

    sock_t fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd == SOCK_INVALID) {
        fprintf(stderr, "Failed to open UDP socket\n");
        return 2;
    }

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(bind_any ? INADDR_ANY : INADDR_LOOPBACK);
    addr.sin_port = htons((uint16_t)port);
    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        fprintf(stderr, "Failed to bind 127.0.0.1:%d\n", port);
        CLOSE_SOCK(fd);
        return 3;
    }

    ccr_init(&g_ctrl, 0u, 0u);
    fprintf(stdout, "CCR_C99_SIL_READY port=%d\n", port);
    fflush(stdout);

    uint8_t rx_buf[512];
    uint8_t tx_buf[512];
    for (;;) {
        struct sockaddr_in cli;
        socklen_t cli_len = (socklen_t)sizeof(cli);
        int n = (int)recvfrom(fd, (char *)rx_buf, (int)sizeof(rx_buf), 0, (struct sockaddr *)&cli, &cli_len);
        if (n < (int)(sizeof(ccr_frame_header_t) + sizeof(uint32_t))) continue;

        ccr_frame_header_t hdr;
        memcpy(&hdr, rx_buf, sizeof(hdr));
        if (hdr.magic != CCR_FRAME_MAGIC || hdr.version != CCR_FRAME_VERSION) continue;
        size_t expected_len = sizeof(ccr_frame_header_t) + (size_t)hdr.payload_len + sizeof(uint32_t);
        if ((size_t)n != expected_len) continue;

        uint32_t crc_rx = 0;
        memcpy(&crc_rx, rx_buf + sizeof(hdr) + hdr.payload_len, sizeof(uint32_t));
        uint32_t crc_calc = ccr_crc32(rx_buf, sizeof(hdr) + (size_t)hdr.payload_len);
        if (crc_rx != crc_calc) continue;

        const uint8_t *payload = rx_buf + sizeof(hdr);
        if (hdr.msg_type == CCR_MSG_RESET_REQ && hdr.payload_len == sizeof(ccr_reset_t)) {
            ccr_reset_t rst;
            memcpy(&rst, payload, sizeof(rst));
            uint8_t zr = (hdr.flags & CCR_WIRE_FLAG_ZERO_RESIDUAL) ? 1u : 0u;
            uint8_t i8 = (hdr.flags & CCR_WIRE_FLAG_INT8_ACTOR) ? 1u : 0u;
            ccr_init(&g_ctrl, zr, i8);
            ccr_reset(&g_ctrl, rst.q_init, rst.omega_init, rst.time_s);

            ccr_frame_header_t resp_hdr = {CCR_FRAME_MAGIC, CCR_FRAME_VERSION, CCR_MSG_PING, hdr.flags, 0u, hdr.seq_num};
            memcpy(tx_buf, &resp_hdr, sizeof(resp_hdr));
            uint32_t crc = ccr_crc32(tx_buf, sizeof(resp_hdr));
            memcpy(tx_buf + sizeof(resp_hdr), &crc, sizeof(uint32_t));
            (void)sendto(fd, (const char *)tx_buf, (int)(sizeof(resp_hdr) + 4u), 0, (struct sockaddr *)&cli, cli_len);
        } else if (hdr.msg_type == CCR_MSG_STEP_REQ && hdr.payload_len == sizeof(ccr_meas_t)) {
            ccr_meas_t meas;
            ccr_cmd_t cmd;
            memcpy(&meas, payload, sizeof(meas));
            ccr_step(&g_ctrl, &meas, &cmd);

            ccr_frame_header_t resp_hdr = {
                CCR_FRAME_MAGIC,
                CCR_FRAME_VERSION,
                CCR_MSG_STEP_RESP,
                hdr.flags,
                (uint16_t)sizeof(ccr_cmd_t),
                hdr.seq_num
            };
            memcpy(tx_buf, &resp_hdr, sizeof(resp_hdr));
            memcpy(tx_buf + sizeof(resp_hdr), &cmd, sizeof(ccr_cmd_t));
            uint32_t crc = ccr_crc32(tx_buf, sizeof(resp_hdr) + sizeof(ccr_cmd_t));
            memcpy(tx_buf + sizeof(resp_hdr) + sizeof(ccr_cmd_t), &crc, sizeof(uint32_t));
            (void)sendto(fd, (const char *)tx_buf, (int)(sizeof(resp_hdr) + sizeof(ccr_cmd_t) + 4u), 0, (struct sockaddr *)&cli, cli_len);
        } else if (hdr.msg_type == CCR_MSG_PING) {
            ccr_frame_header_t resp_hdr = {CCR_FRAME_MAGIC, CCR_FRAME_VERSION, CCR_MSG_PING, hdr.flags, 0u, hdr.seq_num};
            memcpy(tx_buf, &resp_hdr, sizeof(resp_hdr));
            uint32_t crc = ccr_crc32(tx_buf, sizeof(resp_hdr));
            memcpy(tx_buf + sizeof(resp_hdr), &crc, sizeof(uint32_t));
            (void)sendto(fd, (const char *)tx_buf, (int)(sizeof(resp_hdr) + 4u), 0, (struct sockaddr *)&cli, cli_len);
        }
    }

    CLOSE_SOCK(fd);
#ifdef _WIN32
    WSACleanup();
#endif
    return 0;
}
