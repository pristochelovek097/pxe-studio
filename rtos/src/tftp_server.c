/* TFTP server (RFC 1350 + options RFC 2347/2348/2349) for the RTOS PXE server.
 *
 * Serves the embedded assets (iPXE bootloaders, iPXE script, multiboot demo
 * kernel) straight from flash.  Transfers are handled one at a time in the
 * TFTP task: the RRQ arrives on UDP 69 and each transfer uses its own
 * ephemeral port (the TFTP TID), with blksize/tsize negotiation and simple
 * timeout/retransmit handling.
 */

#include <FreeRTOS.h>
#include <task.h>
#include <FreeRTOS_IP.h>
#include <FreeRTOS_Sockets.h>

#include <string.h>
#include <stdio.h>
#include <stdlib.h>

#include "pxe.h"

#define TFTP_PORT        69
#define TFTP_RRQ         1
#define TFTP_WRQ         2
#define TFTP_DATA        3
#define TFTP_ACK         4
#define TFTP_ERROR       5
#define TFTP_OACK        6

#define TFTP_DEFAULT_BLKSIZE 512
#define TFTP_MAX_BLKSIZE     1468
#define TFTP_RETRIES         8

static uint16_t tid_counter = 0;

static int parse_cstr( const uint8_t *buf, int len, int pos, const char **out )
{
    int start;

    if( pos >= len )
    {
        return -1;
    }
    start = pos;
    while( ( pos < len ) && ( buf[ pos ] != 0 ) )
    {
        pos++;
    }
    if( pos >= len )
    {
        return -1;
    }
    *out = ( const char * ) &buf[ start ];
    return pos + 1;
}

static int str_eq_ci( const char *a, const char *b )
{
    while( ( *a != '\0' ) && ( *b != '\0' ) )
    {
        char ca = ( *a >= 'A' && *a <= 'Z' ) ? ( char ) ( *a - 'A' + 'a' ) : *a;
        char cb = ( *b >= 'A' && *b <= 'Z' ) ? ( char ) ( *b - 'A' + 'a' ) : *b;
        if( ca != cb )
        {
            return 0;
        }
        a++;
        b++;
    }
    return ( *a == '\0' ) && ( *b == '\0' );
}

static void tftp_send_error( Socket_t s, const struct freertos_sockaddr *dst,
                             uint16_t code, const char *msg )
{
    uint8_t pkt[ 64 ];
    size_t mlen = strlen( msg );

    if( mlen > sizeof( pkt ) - 5 )
    {
        mlen = sizeof( pkt ) - 5;
    }
    pkt[ 0 ] = 0;
    pkt[ 1 ] = TFTP_ERROR;
    pkt[ 2 ] = ( uint8_t ) ( code >> 8 );
    pkt[ 3 ] = ( uint8_t ) code;
    memcpy( &pkt[ 4 ], msg, mlen );
    pkt[ 4 + mlen ] = 0;
    FreeRTOS_sendto( s, pkt, mlen + 5, 0, dst, sizeof( *dst ) );
}

static int tftp_wait_ack( Socket_t tid, const uint8_t *pkt, int pktlen,
                          const struct freertos_sockaddr *dst, uint16_t expect )
{
    uint8_t rx[ 96 ];
    int attempt;

    for( attempt = 0; attempt < TFTP_RETRIES; attempt++ )
    {
        TickType_t deadline;

        FreeRTOS_sendto( tid, pkt, ( size_t ) pktlen, 0, dst, sizeof( *dst ) );
        deadline = xTaskGetTickCount() + pdMS_TO_TICKS( 500 );
        while( xTaskGetTickCount() < deadline )
        {
            struct freertos_sockaddr peer;
            socklen_t plen = sizeof( peer );
            int32_t n = FreeRTOS_recvfrom( tid, rx, sizeof( rx ), 0, &peer, &plen );

            if( n < 4 )
            {
                if( n <= 0 )
                {
                    break; /* receive timeout (200 ms) or error */
                }
                continue;
            }
            if( ( rx[ 0 ] == 0 ) && ( rx[ 1 ] == TFTP_ERROR ) )
            {
                return 0;
            }
            if( ( rx[ 0 ] == 0 ) && ( rx[ 1 ] == TFTP_ACK ) )
            {
                uint16_t ack = ( uint16_t ) ( ( ( uint16_t ) rx[ 2 ] << 8 ) | rx[ 3 ] );
                if( ack == expect )
                {
                    return 1;
                }
            }
        }
    }
    return -1;
}

static void tftp_handle_rrq( Socket_t main_sock, const uint8_t *rx, int rxlen,
                             const struct freertos_sockaddr *client )
{
    const char *filename = NULL;
    const char *mode = NULL;
    const pxe_asset_t *asset;
    int pos;
    int blksize = TFTP_DEFAULT_BLKSIZE;
    int want_blksize = 0, want_tsize = 0;
    char peer_ip[ 16 ];
    Socket_t tid;
    struct freertos_sockaddr local;
    TickType_t timeout = pdMS_TO_TICKS( 200 );
    uint8_t tx[ 4 + TFTP_MAX_BLKSIZE ];
    uint8_t oack[ 64 ];
    int oack_len;
    size_t size, offset;
    uint32_t block;
    int any_option;

    pos = 2;
    pos = parse_cstr( rx, rxlen, pos, &filename );
    if( pos < 0 )
    {
        return;
    }
    pos = parse_cstr( rx, rxlen, pos, &mode );
    if( pos < 0 )
    {
        return;
    }
    FreeRTOS_inet_ntoa( client->sin_addr, peer_ip );

    while( pos < rxlen )
    {
        const char *name = NULL;
        const char *value = NULL;

        pos = parse_cstr( rx, rxlen, pos, &name );
        if( pos < 0 )
        {
            break;
        }
        pos = parse_cstr( rx, rxlen, pos, &value );
        if( pos < 0 )
        {
            break;
        }
        if( str_eq_ci( name, "blksize" ) )
        {
            long v = strtol( value, NULL, 10 );
            if( v < 8 )
            {
                v = 8;
            }
            if( v > TFTP_MAX_BLKSIZE )
            {
                v = TFTP_MAX_BLKSIZE;
            }
            blksize = ( int ) v;
            want_blksize = 1;
        }
        else if( str_eq_ci( name, "tsize" ) )
        {
            want_tsize = 1;
        }
    }

    asset = asset_find( filename );
    if( asset == NULL )
    {
        pxe_log( "[tftp] RRQ %s from %s -> file not found", filename, peer_ip );
        tftp_send_error( main_sock, client, 1, "File not found" );
        return;
    }
    size = asset_size( asset );
    pxe_log( "[tftp] RRQ %s from %s (%s, %u bytes, blksize %d)",
             asset->name, peer_ip, mode, ( unsigned ) size, blksize );

    tid = FreeRTOS_socket( FREERTOS_AF_INET, FREERTOS_SOCK_DGRAM, FREERTOS_IPPROTO_UDP );
    if( tid == FREERTOS_INVALID_SOCKET )
    {
        tftp_send_error( main_sock, client, 0, "Out of sockets" );
        return;
    }
    FreeRTOS_setsockopt( tid, 0, FREERTOS_SO_RCVTIMEO, &timeout, sizeof( timeout ) );
    memset( &local, 0, sizeof( local ) );
    local.sin_family = FREERTOS_AF_INET;
    {
        uint16_t tid_port = ( uint16_t ) ( 30000 + ( tid_counter % 10000 ) );
        tid_counter++;
        local.sin_port = FreeRTOS_htons( tid_port );
    }
    local.sin_addr = 0;
    if( FreeRTOS_bind( tid, &local, sizeof( local ) ) != 0 )
    {
        pxe_log( "[tftp] cannot bind ephemeral port" );
        FreeRTOS_closesocket( tid );
        tftp_send_error( main_sock, client, 0, "Server error" );
        return;
    }

    /* Option acknowledgement. */
    any_option = want_blksize || want_tsize;
    if( any_option )
    {
        int n;

        oack[ 0 ] = 0;
        oack[ 1 ] = TFTP_OACK;
        oack_len = 2;
        if( want_blksize )
        {
            n = snprintf( ( char * ) &oack[ oack_len ], sizeof( oack ) - ( size_t ) oack_len,
                          "blksize" );
            oack_len += n + 1;
            n = snprintf( ( char * ) &oack[ oack_len ], sizeof( oack ) - ( size_t ) oack_len,
                          "%d", blksize );
            oack_len += n + 1;
        }
        if( want_tsize )
        {
            n = snprintf( ( char * ) &oack[ oack_len ], sizeof( oack ) - ( size_t ) oack_len,
                          "tsize" );
            oack_len += n + 1;
            n = snprintf( ( char * ) &oack[ oack_len ], sizeof( oack ) - ( size_t ) oack_len,
                          "%u", ( unsigned ) size );
            oack_len += n + 1;
        }
        if( tftp_wait_ack( tid, oack, oack_len, client, 0 ) != 1 )
        {
            pxe_log( "[tftp] %s: OACK not acknowledged, aborting", asset->name );
            FreeRTOS_closesocket( tid );
            return;
        }
    }

    /* Data blocks. */
    offset = 0;
    block = 0;
    for( ; ; )
    {
        size_t chunk = size - offset;
        int pktlen;

        if( chunk > ( size_t ) blksize )
        {
            chunk = ( size_t ) blksize;
        }
        block++;
        tx[ 0 ] = 0;
        tx[ 1 ] = TFTP_DATA;
        tx[ 2 ] = ( uint8_t ) ( block >> 8 );
        tx[ 3 ] = ( uint8_t ) block;
        if( chunk > 0 )
        {
            memcpy( &tx[ 4 ], &asset->data[ offset ], chunk );
        }
        pktlen = 4 + ( int ) chunk;
        if( tftp_wait_ack( tid, tx, pktlen, client, ( uint16_t ) block ) != 1 )
        {
            pxe_log( "[tftp] %s: transfer aborted at block %u", asset->name,
                     ( unsigned ) ( block & 0xFFFF ) );
            FreeRTOS_closesocket( tid );
            return;
        }
        offset += chunk;
        if( chunk < ( size_t ) blksize )
        {
            break; /* final short block (or zero-length final block) */
        }
    }
    FreeRTOS_closesocket( tid );
    pxe_log( "[tftp] DONE %s -> %s (%u bytes, %u blocks)", asset->name, peer_ip,
             ( unsigned ) size, ( unsigned ) ( block & 0xFFFF ) );
}

void tftp_server_task( void *arg )
{
    Socket_t sock;
    struct freertos_sockaddr addr;
    TickType_t timeout = pdMS_TO_TICKS( 100 );
    static uint8_t rx[ 1500 ];

    ( void ) arg;
    sock = FreeRTOS_socket( FREERTOS_AF_INET, FREERTOS_SOCK_DGRAM, FREERTOS_IPPROTO_UDP );
    configASSERT( sock != FREERTOS_INVALID_SOCKET );
    FreeRTOS_setsockopt( sock, 0, FREERTOS_SO_RCVTIMEO, &timeout, sizeof( timeout ) );

    memset( &addr, 0, sizeof( addr ) );
    addr.sin_family = FREERTOS_AF_INET;
    addr.sin_port = FreeRTOS_htons( TFTP_PORT );
    addr.sin_addr = 0;
    if( FreeRTOS_bind( sock, &addr, sizeof( addr ) ) != 0 )
    {
        pxe_log( "[tftp] bind 69 failed" );
        vTaskDelete( NULL );
    }
    svc_tftp_ready = 1;
    pxe_log( "[tftp] listening on UDP/69 (iPXE bootloaders + script + demo kernel)" );

    for( ; ; )
    {
        struct freertos_sockaddr from;
        socklen_t fromlen = sizeof( from );
        int32_t n = FreeRTOS_recvfrom( sock, rx, sizeof( rx ), 0, &from, &fromlen );

        if( n <= 0 )
        {
            continue;
        }
        if( ( n >= 4 ) && ( rx[ 0 ] == 0 ) && ( rx[ 1 ] == TFTP_RRQ ) )
        {
            tftp_handle_rrq( sock, rx, ( int ) n, &from );
        }
        else if( ( n >= 2 ) && ( rx[ 0 ] == 0 ) && ( rx[ 1 ] == TFTP_WRQ ) )
        {
            tftp_send_error( sock, &from, 2, "Read-only server" );
        }
    }
}
