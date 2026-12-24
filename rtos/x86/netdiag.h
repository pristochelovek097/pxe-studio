#ifndef PXE_RTOS_NETDIAG_H
#define PXE_RTOS_NETDIAG_H

#include <stdint.h>

typedef struct
{
    int ok;
    uint32_t bytes;
    uint32_t blocks;
    uint32_t ms;
    uint16_t port;
    char text[128];
    char sample[144];
} netdiag_result_t;

void netdiag_tftp_fetch(uint32_t server_ip, const char *filename, netdiag_result_t *res);
void netdiag_http_get(uint32_t server_ip, uint16_t port, const char *path, netdiag_result_t *res);
uint32_t netdiag_parse_ip(const char *s);

#endif
