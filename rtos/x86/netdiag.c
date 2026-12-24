/* Small TFTP and HTTP clients for the x86 FreeRTOS network diagnostics.
 *
 * Both clients run in the caller's task and use the FreeRTOS+TCP socket API.
 * They never allocate large buffers: only a summary string and a copy of the
 * first bytes of the response are returned to the shell.
 */

#include "FreeRTOS.h"
#include "task.h"
#include "FreeRTOS_IP.h"
#include "FreeRTOS_Sockets.h"

#include "netdiag.h"

#include <stdint.h>
#include <stddef.h>

void *memcpy(void *dst, const void *src, size_t n);
void *memset(void *dst, int c, size_t n);
size_t strlen(const char *s);

static void nd_append(char *dst, size_t cap, size_t *pos, const char *s)
{
    while (*s && *pos + 1 < cap)
    {
        dst[(*pos)++] = *s++;
    }
    if (cap > 0)
    {
        dst[(*pos < cap) ? *pos : cap - 1] = '\0';
    }
}

static void nd_append_u32(char *dst, size_t cap, size_t *pos, uint32_t v)
{
    char tmp[12];
    int n = 0;
    if (v == 0)
    {
        tmp[n++] = '0';
    }
    while (v > 0 && n < (int) sizeof(tmp))
    {
        tmp[n++] = (char) ('0' + (v % 10U));
        v /= 10U;
    }
    while (n > 0 && *pos + 1 < cap)
    {
        dst[(*pos)++] = tmp[--n];
    }
    dst[*pos < cap ? *pos : cap - 1] = '\0';
}

static void nd_copy(char *dst, size_t cap, size_t *pos, const void *src, size_t n)
{
    const char *s = (const char *) src;
    size_t i;
    for (i = 0; i < n && *pos + 1 < cap; i++)
    {
        char c = s[i];
        if (c == '\r' || c == '\n' || c == '\t')
        {
            c = ' ';
        }
        if ((unsigned char) c < 32 || (unsigned char) c > 126)
        {
            c = '.';
        }
        dst[(*pos)++] = c;
    }
    dst[*pos < cap ? *pos : cap - 1] = '\0';
}

void netdiag_tftp_fetch(uint32_t server_ip, const char *filename, netdiag_result_t *res)
{
    Socket_t sock;
    struct freertos_sockaddr dst;
    struct freertos_sockaddr from;
    socklen_t fromlen;
    TickType_t timeout = pdMS_TO_TICKS(1500);
    uint8_t pkt[160];
    size_t rrq_len = 0;
    uint8_t ack[4];
    uint8_t buf[600];
    size_t pos = 0;
    TickType_t t0;
    uint32_t expected = 1;
    uint32_t blocks = 0;
    int done = 0;
    int attempt;

    memset(res, 0, sizeof(*res));
    nd_append(res->text, sizeof(res->text), &pos, "TFTP ");
    nd_append(res->text, sizeof(res->text), &pos, filename);
    nd_append(res->text, sizeof(res->text), &pos, ": ");

    sock = FreeRTOS_socket(FREERTOS_AF_INET, FREERTOS_SOCK_DGRAM, FREERTOS_IPPROTO_UDP);
    if (sock == FREERTOS_INVALID_SOCKET || sock == NULL)
    {
        nd_append(res->text, sizeof(res->text), &pos, "no socket");
        return;
    }
    FreeRTOS_setsockopt(sock, 0, FREERTOS_SO_RCVTIMEO, &timeout, sizeof(timeout));
    FreeRTOS_setsockopt(sock, 0, FREERTOS_SO_SNDTIMEO, &timeout, sizeof(timeout));

    memset(&dst, 0, sizeof(dst));
    dst.sin_family = FREERTOS_AF_INET;
    dst.sin_port = FreeRTOS_htons(69);
    dst.sin_addr = server_ip;

    /* RRQ: opcode 1, filename, "octet" */
    pkt[0] = 0; pkt[1] = 1;
    {
        size_t n = 2;
        size_t i;
        for (i = 0; filename[i] && n < sizeof(pkt) - 8; i++)
        {
            pkt[n++] = (uint8_t) filename[i];
        }
        pkt[n++] = 0;
        pkt[n++] = 'o'; pkt[n++] = 'c'; pkt[n++] = 't'; pkt[n++] = 'e'; pkt[n++] = 't'; pkt[n++] = 0;
        rrq_len = n;
        if (FreeRTOS_sendto(sock, pkt, n, 0, &dst, sizeof(dst)) < 0)
        {
            nd_append(res->text, sizeof(res->text), &pos, "send failed");
            FreeRTOS_closesocket(sock);
            return;
        }
    }

    t0 = xTaskGetTickCount();
    for (attempt = 0; attempt < 40 && !done; attempt++)
    {
        int32_t n;
        uint32_t opcode, block, payload;
        fromlen = sizeof(from);
        n = FreeRTOS_recvfrom(sock, buf, sizeof(buf), 0, &from, &fromlen);
        if (n < 4)
        {
            /* Re-send the last ACK or the RRQ on timeout. */
            if (expected == 1)
            {
                int32_t r = FreeRTOS_sendto(sock, pkt, rrq_len, 0, &dst, sizeof(dst));
                (void) r;
            }
            else
            {
                ack[0] = 0; ack[1] = 4;
                ack[2] = (uint8_t) ((expected - 1) >> 8);
                ack[3] = (uint8_t) ((expected - 1) & 0xFF);
                FreeRTOS_sendto(sock, ack, 4, 0, &from, sizeof(from));
            }
            continue;
        }
        opcode = ((uint32_t) buf[0] << 8) | buf[1];
        if (opcode == 5)
        {
            nd_append(res->text, sizeof(res->text), &pos, "ERROR ");
            nd_append_u32(res->text, sizeof(res->text), &pos, ((uint32_t) buf[2] << 8) | buf[3]);
            nd_append(res->text, sizeof(res->text), &pos, " ");
            nd_copy(res->text, sizeof(res->text), &pos, buf + 4, (size_t) n - 4);
            FreeRTOS_closesocket(sock);
            return;
        }
        if (opcode != 3)
        {
            continue;
        }
        block = ((uint32_t) buf[2] << 8) | buf[3];
        if (block != expected)
        {
            continue;
        }
        payload = (uint32_t) n - 4U;
        if (blocks < 2)
        {
            size_t sample_pos = strlen(res->sample);
            nd_copy(res->sample, sizeof(res->sample), &sample_pos, buf + 4, payload);
        }
        res->bytes += payload;
        blocks++;
        res->blocks = blocks;
        ack[0] = 0; ack[1] = 4; ack[2] = (uint8_t) (block >> 8); ack[3] = (uint8_t) (block & 0xFF);
        FreeRTOS_sendto(sock, ack, 4, 0, &from, sizeof(from));
        expected++;
        if (payload < 512U)
        {
            done = 1;
        }
    }
    res->ms = (uint32_t) ((xTaskGetTickCount() - t0) * portTICK_PERIOD_MS);
    FreeRTOS_closesocket(sock);
    if (done)
    {
        res->ok = 1;
        nd_append(res->text, sizeof(res->text), &pos, "OK ");
        nd_append_u32(res->text, sizeof(res->text), &pos, res->bytes);
        nd_append(res->text, sizeof(res->text), &pos, " bytes in ");
        nd_append_u32(res->text, sizeof(res->text), &pos, blocks);
        nd_append(res->text, sizeof(res->text), &pos, " block(s)");
    }
    else
    {
        nd_append(res->text, sizeof(res->text), &pos, "timeout");
    }
}

void netdiag_http_get(uint32_t server_ip, uint16_t port, const char *path, netdiag_result_t *res)
{
    Socket_t sock;
    struct freertos_sockaddr addr;
    TickType_t timeout = pdMS_TO_TICKS(2000);
    char req[160];
    size_t req_len = 0;
    char hdr[96];
    uint8_t buf[512];
    size_t outpos = 0;
    TickType_t t0;
    int status = 0;
    int head_done = 0;
    int got_head = 0;
    size_t line_pos = 0;
    int i;

    memset(res, 0, sizeof(*res));
    hdr[0] = '\0';
    nd_append(res->text, sizeof(res->text), &outpos, "HTTP :");
    nd_append_u32(res->text, sizeof(res->text), &outpos, port);
    nd_append(res->text, sizeof(res->text), &outpos, path);
    nd_append(res->text, sizeof(res->text), &outpos, ": ");

    sock = FreeRTOS_socket(FREERTOS_AF_INET, FREERTOS_SOCK_STREAM, FREERTOS_IPPROTO_TCP);
    if (sock == FREERTOS_INVALID_SOCKET || sock == NULL)
    {
        nd_append(res->text, sizeof(res->text), &outpos, "no socket");
        return;
    }
    FreeRTOS_setsockopt(sock, 0, FREERTOS_SO_RCVTIMEO, &timeout, sizeof(timeout));
    FreeRTOS_setsockopt(sock, 0, FREERTOS_SO_SNDTIMEO, &timeout, sizeof(timeout));

    memset(&addr, 0, sizeof(addr));
    addr.sin_family = FREERTOS_AF_INET;
    addr.sin_port = FreeRTOS_htons(port);
    addr.sin_addr = server_ip;
    t0 = xTaskGetTickCount();
    if (FreeRTOS_connect(sock, &addr, sizeof(addr)) != 0)
    {
        nd_append(res->text, sizeof(res->text), &outpos, "connect failed");
        FreeRTOS_closesocket(sock);
        return;
    }

    req_len = 0;
    nd_append(req, sizeof(req), &req_len, "GET ");
    nd_append(req, sizeof(req), &req_len, path);
    nd_append(req, sizeof(req), &req_len, " HTTP/1.0\r\nHost: pxe-server\r\nUser-Agent: pxe-studio-rtos\r\nConnection: close\r\n\r\n");
    if (FreeRTOS_send(sock, req, req_len, 0) < 0)
    {
        nd_append(res->text, sizeof(res->text), &outpos, "send failed");
        FreeRTOS_closesocket(sock);
        return;
    }

    for (i = 0; i < 64 && res->bytes < 16384U; i++)
    {
        BaseType_t n = FreeRTOS_recv(sock, buf, sizeof(buf), 0);
        int j;
        if (n <= 0)
        {
            break;
        }
        for (j = 0; j < n; j++)
        {
            uint8_t c = buf[j];
            res->bytes++;
            if (!head_done)
            {
                if (c == '\n')
                {
                    hdr[line_pos < sizeof(hdr) ? line_pos : sizeof(hdr) - 1] = '\0';
                    if (!got_head)
                    {
                        int k = 0;
                        got_head = 1;
                        while (hdr[k] && hdr[k] != ' ') k++;
                        if (hdr[k] == ' ')
                        {
                            k++;
                            while (hdr[k] == ' ') k++;
                            status = 0;
                            while (hdr[k] >= '0' && hdr[k] <= '9')
                            {
                                status = status * 10 + (hdr[k] - '0');
                                k++;
                            }
                        }
                    }
                    else if (line_pos == 0 || (line_pos == 1 && hdr[0] == '\r'))
                    {
                        head_done = 1;
                    }
                    line_pos = 0;
                }
                else if (line_pos < sizeof(hdr) - 1)
                {
                    hdr[line_pos++] = (char) c;
                }
            }
            else
            {
                size_t sp = strlen(res->sample);
                if (sp + 1 < sizeof(res->sample))
                {
                    char ch = (char) c;
                    if (ch == '\r' || ch == '\n' || ch == '\t') ch = ' ';
                    if ((unsigned char) ch < 32 || (unsigned char) ch > 126) ch = '.';
                    res->sample[sp++] = ch;
                    res->sample[sp] = '\0';
                }
            }
        }
    }
    res->ms = (uint32_t) ((xTaskGetTickCount() - t0) * portTICK_PERIOD_MS);
    res->port = port;
    FreeRTOS_shutdown(sock, FREERTOS_SHUT_RDWR);
    FreeRTOS_closesocket(sock);

    if (status >= 100)
    {
        res->ok = 1;
        nd_append(res->text, sizeof(res->text), &outpos, "OK ");
        nd_append_u32(res->text, sizeof(res->text), &outpos, (uint32_t) status);
        nd_append(res->text, sizeof(res->text), &outpos, ", ");
        nd_append_u32(res->text, sizeof(res->text), &outpos, res->bytes);
        nd_append(res->text, sizeof(res->text), &outpos, " bytes, ");
        nd_append_u32(res->text, sizeof(res->text), &outpos, res->ms);
        nd_append(res->text, sizeof(res->text), &outpos, " ms");
    }
    else
    {
        nd_append(res->text, sizeof(res->text), &outpos, "no response");
    }
}

uint32_t netdiag_parse_ip(const char *s)
{
    uint32_t ip = 0;
    int part = 0;
    int val = 0;
    int digits = 0;

    while (*s)
    {
        if (*s >= '0' && *s <= '9')
        {
            val = val * 10 + (*s - '0');
            digits = 1;
        }
        else if (*s == '.')
        {
            if (!digits || val > 255)
            {
                return 0;
            }
            ip = (ip << 8) | (uint32_t) val;
            part++;
            val = 0;
            digits = 0;
        }
        else
        {
            break;
        }
        s++;
    }
    if (!digits || val > 255 || part != 3)
    {
        return 0;
    }
    return ip | (uint32_t) val;
}
