/* Tiny HTTP/1.1 server for the RTOS PXE server (TCP 80).
 *
 * Serves the embedded assets:
 *   /                    — small status page (uptime, list of boot files)
 *   /undionly.kpxe       — BIOS iPXE
 *   /ipxe.efi            — UEFI iPXE
 *   /pxe-rtos.ipxe       — iPXE boot script
 *   /rtos-demo.elf       — multiboot demo kernel booted by the script
 *
 * It exists so iPXE can download the demo kernel over HTTP straight from the
 * microcontroller, and so the server can be inspected with a browser when its
 * NIC is bridged to a real network.
 */

#include <FreeRTOS.h>
#include <task.h>
#include <FreeRTOS_IP.h>
#include <FreeRTOS_Sockets.h>

#include <string.h>
#include <stdio.h>

#include "pxe.h"

#define HTTP_PORT 80

static int send_all( Socket_t c, const void *data, size_t len )
{
    const uint8_t *p = ( const uint8_t * ) data;

    while( len > 0 )
    {
        BaseType_t n = FreeRTOS_send( c, p, len, 0 );

        if( n <= 0 )
        {
            return -1;
        }
        p += n;
        len -= ( size_t ) n;
    }
    return 0;
}

static int send_headers( Socket_t c, const char *status, const char *mime, size_t len )
{
    char hdr[ 256 ];
    int n = snprintf( hdr, sizeof( hdr ),
                      "HTTP/1.1 %s\r\n"
                      "Server: PXEStudio-RTOS\r\n"
                      "Content-Type: %s\r\n"
                      "Content-Length: %u\r\n"
                      "Cache-Control: no-store\r\n"
                      "Connection: close\r\n"
                      "\r\n",
                      status, mime, ( unsigned ) len );

    if( n <= 0 )
    {
        return -1;
    }
    if( n >= ( int ) sizeof( hdr ) )
    {
        n = ( int ) sizeof( hdr ) - 1;
    }
    return send_all( c, hdr, ( size_t ) n );
}

static int send_status_page( Socket_t c, int head_only )
{
    static char html[ 1600 ];
    const pxe_asset_t *assets;
    size_t count, i;
    int len = 0;
    uint32_t ticks = xTaskGetTickCount();
    uint32_t uptime_s = ticks / configTICK_RATE_HZ;

    assets = asset_list( &count );
    len = snprintf( html, sizeof( html ),
                    "<!doctype html><html><head><meta charset=\"utf-8\">"
                    "<title>PXE Studio RTOS</title>"
                    "<style>body{font-family:monospace;background:#0b1220;color:#d7e3f4;"
                    "padding:24px}h1{color:#2dd4bf}code{color:#fbbf24}"
                    "li{margin:4px 0}</style></head><body>"
                    "<h1>PXE Studio RTOS</h1>"
                    "<p>FreeRTOS %s + FreeRTOS+TCP on ARM Cortex-M3 (MPS2-AN385)</p>"
                    "<p>Uptime: %lu s &middot; IP: <code>%s</code> &middot; MAC: <code>02:50:58:45:52:54</code></p>"
                    "<p>Services: DHCP UDP/67 &middot; TFTP UDP/69 &middot; HTTP TCP/80</p>"
                    "<h2>Embedded boot files</h2><ul>",
                    tskKERNEL_VERSION_NUMBER, ( unsigned long ) uptime_s,
                    PXE_SERVER_IP_DOTTED );
    if( len < 0 || len >= ( int ) sizeof( html ) )
    {
        len = 0;
    }
    for( i = 0; i < count; i++ )
    {
        int n = snprintf( html + len, sizeof( html ) - ( size_t ) len,
                          "<li><a href=\"/%s\">/%s</a> &mdash; %u bytes</li>",
                          assets[ i ].name, assets[ i ].name,
                          ( unsigned ) asset_size( &assets[ i ] ) );
        if( n < 0 || n >= ( int ) ( sizeof( html ) - ( size_t ) len ) )
        {
            break;
        }
        len += n;
    }
    {
        int n = snprintf( html + len, sizeof( html ) - ( size_t ) len,
                          "</ul></body></html>" );
        if( n > 0 && n < ( int ) ( sizeof( html ) - ( size_t ) len ) )
        {
            len += n;
        }
    }
    if( send_headers( c, "200 OK", "text/html; charset=utf-8", ( size_t ) len ) != 0 )
    {
        return -1;
    }
    if( !head_only )
    {
        return send_all( c, html, ( size_t ) len );
    }
    return 0;
}

static void http_handle_client( Socket_t c, const struct freertos_sockaddr *peer )
{
    static char req[ 1024 ];
    static char path[ 160 ];
    int got = 0;
    int complete = 0;
    char *method, *p, *q;
    const pxe_asset_t *asset;
    int head_only = 0;
    char peer_ip[ 16 ];

    FreeRTOS_inet_ntoa( peer->sin_addr, peer_ip );

    while( got < ( int ) sizeof( req ) - 1 )
    {
        BaseType_t n = FreeRTOS_recv( c, &req[ got ], ( size_t ) ( sizeof( req ) - 1 - ( size_t ) got ), 0 );

        if( n <= 0 )
        {
            break;
        }
        got += n;
        req[ got ] = '\0';
        if( strstr( req, "\r\n\r\n" ) != NULL )
        {
            complete = 1;
            break;
        }
    }
    req[ got ] = '\0';
    if( !complete || ( got == 0 ) )
    {
        return;
    }

    method = req;
    p = strchr( method, ' ' );
    if( p == NULL )
    {
        return;
    }
    *p++ = '\0';
    while( *p == ' ' )
    {
        p++;
    }
    q = strchr( p, ' ' );
    if( q != NULL )
    {
        *q = '\0';
    }
    /* Strip query string and fragment. */
    q = strpbrk( p, "?#" );
    if( q != NULL )
    {
        *q = '\0';
    }
    snprintf( path, sizeof( path ), "%s", p );

    if( strcmp( method, "GET" ) == 0 )
    {
        head_only = 0;
    }
    else if( strcmp( method, "HEAD" ) == 0 )
    {
        head_only = 1;
    }
    else
    {
        pxe_log( "[http] %s %s from %s -> 405", method, path, peer_ip );
        send_headers( c, "405 Method Not Allowed", "text/plain", 19 );
        send_all( c, "Method Not Allowed\n", 19 );
        return;
    }

    if( strcmp( path, "/" ) == 0 || strcmp( path, "/index.html" ) == 0 )
    {
        pxe_log( "[http] %s %s from %s -> 200 status page", method, path, peer_ip );
        send_status_page( c, head_only );
        return;
    }
    asset = asset_find( path );
    if( asset == NULL )
    {
        pxe_log( "[http] %s %s from %s -> 404", method, path, peer_ip );
        send_headers( c, "404 Not Found", "text/plain", 10 );
        if( !head_only )
        {
            send_all( c, "Not Found\n", 10 );
        }
        return;
    }
    pxe_log( "[http] %s %s from %s -> 200 (%s, %u bytes)", method, path, peer_ip,
             asset->name, ( unsigned ) asset_size( asset ) );
    if( send_headers( c, "200 OK", asset->mime, asset_size( asset ) ) != 0 )
    {
        return;
    }
    if( !head_only )
    {
        send_all( c, asset->data, asset_size( asset ) );
    }
}

void http_server_task( void *arg )
{
    Socket_t listener;
    struct freertos_sockaddr addr;
    TickType_t rxtimeout = pdMS_TO_TICKS( 300 );
    TickType_t sndtimeout = pdMS_TO_TICKS( 1000 );

    ( void ) arg;
    listener = FreeRTOS_socket( FREERTOS_AF_INET, FREERTOS_SOCK_STREAM, FREERTOS_IPPROTO_TCP );
    configASSERT( listener != FREERTOS_INVALID_SOCKET );

    memset( &addr, 0, sizeof( addr ) );
    addr.sin_family = FREERTOS_AF_INET;
    addr.sin_port = FreeRTOS_htons( HTTP_PORT );
    addr.sin_addr = 0;
    if( FreeRTOS_bind( listener, &addr, sizeof( addr ) ) != 0 )
    {
        pxe_log( "[http] bind 80 failed" );
        vTaskDelete( NULL );
    }
    if( FreeRTOS_listen( listener, 2 ) != 0 )
    {
        pxe_log( "[http] listen failed" );
        vTaskDelete( NULL );
    }
    svc_http_ready = 1;
    pxe_log( "[http] listening on TCP/80 (status page + embedded files)" );

    for( ; ; )
    {
        struct freertos_sockaddr from;
        socklen_t fromlen = sizeof( from );
        Socket_t client = FreeRTOS_accept( listener, &from, &fromlen );

        if( ( client == FREERTOS_INVALID_SOCKET ) || ( client == NULL ) )
        {
            continue;
        }
        FreeRTOS_setsockopt( client, 0, FREERTOS_SO_RCVTIMEO, &rxtimeout, sizeof( rxtimeout ) );
        FreeRTOS_setsockopt( client, 0, FREERTOS_SO_SNDTIMEO, &sndtimeout, sizeof( sndtimeout ) );
        http_handle_client( client, &from );

        FreeRTOS_shutdown( client, FREERTOS_SHUT_RDWR );
        {
            char drain[ 64 ];
            int i;
            for( i = 0; i < 20; i++ )
            {
                BaseType_t n = FreeRTOS_recv( client, drain, sizeof( drain ), 0 );
                if( n < 0 )
                {
                    break;
                }
                vTaskDelay( pdMS_TO_TICKS( 5 ) );
            }
        }
        FreeRTOS_closesocket( client );
    }
}
