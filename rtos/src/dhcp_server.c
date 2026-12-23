/* Minimal DHCP server for the PXE Studio RTOS PXE server (UDP 67).
 *
 * It hands out addresses from 192.168.50.100..131 (sticky per MAC) and always
 * returns PXE boot parameters:
 *   - classic PXE / BIOS clients : undionly.kpxe   (TFTP, embedded in flash)
 *   - UEFI x86-64 clients        : ipxe.efi        (TFTP, embedded in flash)
 *   - iPXE (option 77 = "iPXE")  : pxe-rtos.ipxe   (iPXE script via TFTP)
 * The script then downloads the multiboot demo kernel over HTTP from this
 * very server.
 */

#include <FreeRTOS.h>
#include <task.h>
#include <FreeRTOS_IP.h>
#include <FreeRTOS_Sockets.h>

#include <string.h>
#include <stdio.h>

#include "pxe.h"

#define DHCP_SERVER_PORT 67
#define DHCP_CLIENT_PORT 68
#define DHCP_MAGIC       0x63538263U /* bytes 63 82 53 63 on little-endian */
#define DHCP_OPTIONS_OFF 240
#define DHCP_LEASE_COUNT 32
#define DHCP_LEASE_SECS  3600U

typedef struct __attribute__( ( packed ) )
{
    uint8_t op;
    uint8_t htype;
    uint8_t hlen;
    uint8_t hops;
    uint32_t xid;
    uint16_t secs;
    uint16_t flags;
    uint32_t ciaddr;
    uint32_t yiaddr;
    uint32_t siaddr;
    uint32_t giaddr;
    uint8_t chaddr[ 16 ];
    uint8_t sname[ 64 ];
    uint8_t file[ 128 ];
    uint32_t cookie;
    uint8_t options[ 312 ];
} dhcp_packet_t;

typedef struct
{
    uint8_t mac[ 6 ];
    uint8_t ip[ 4 ];
    uint8_t used;
} dhcp_lease_t;

static dhcp_lease_t leases[ DHCP_LEASE_COUNT ];

static uint16_t be16( const uint8_t *p )
{
    return ( uint16_t ) ( ( ( uint16_t ) p[ 0 ] << 8 ) | p[ 1 ] );
}

/* Value in network byte order as stored in memory on little-endian ARM. */
static uint32_t ip4( uint8_t a, uint8_t b, uint8_t c, uint8_t d )
{
    return ( ( uint32_t ) d << 24 ) | ( ( uint32_t ) c << 16 ) |
           ( ( uint32_t ) b << 8 ) | a;
}

static void mac_str( const uint8_t *m, char *out )
{
    snprintf( out, 18, "%02x:%02x:%02x:%02x:%02x:%02x",
              m[ 0 ], m[ 1 ], m[ 2 ], m[ 3 ], m[ 4 ], m[ 5 ] );
}

static dhcp_lease_t * lease_for( const uint8_t *mac )
{
    int i, free_idx = -1;

    for( i = 0; i < DHCP_LEASE_COUNT; i++ )
    {
        if( leases[ i ].used && memcmp( leases[ i ].mac, mac, 6 ) == 0 )
        {
            return &leases[ i ];
        }
        if( !leases[ i ].used && free_idx < 0 )
        {
            free_idx = i;
        }
    }
    if( free_idx < 0 )
    {
        free_idx = 0; /* pool exhausted: recycle the first slot */
    }
    memcpy( leases[ free_idx ].mac, mac, 6 );
    leases[ free_idx ].ip[ 0 ] = PXE_IP0;
    leases[ free_idx ].ip[ 1 ] = PXE_IP1;
    leases[ free_idx ].ip[ 2 ] = PXE_IP2;
    leases[ free_idx ].ip[ 3 ] = ( uint8_t ) ( 100 + free_idx );
    leases[ free_idx ].used = 1;
    return &leases[ free_idx ];
}

static size_t opt_add( uint8_t *opt, size_t pos, size_t max,
                       uint8_t code, const void *data, size_t len )
{
    if( pos + 2 + len > max )
    {
        return pos;
    }
    opt[ pos++ ] = code;
    opt[ pos++ ] = ( uint8_t ) len;
    memcpy( &opt[ pos ], data, len );
    return pos + len;
}

/* Returns the bootfile advertised to this client. */
static const char * bootfile_for( int is_ipxe, int has_arch, uint16_t arch )
{
    if( is_ipxe )
    {
        return "pxe-rtos.ipxe";
    }
    if( has_arch && ( arch == 7 || arch == 9 || arch == 10 || arch == 11 ) )
    {
        return "ipxe.efi"; /* EFI BC / EFI x86-64 / HTTP boot variants */
    }
    return "undionly.kpxe";
}

static int src_is_ipxe( const uint8_t *val, size_t len )
{
    size_t i;

    for( i = 0; i + 4 <= len; i++ )
    {
        if( memcmp( &val[ i ], "iPXE", 4 ) == 0 )
        {
            return 1;
        }
    }
    return 0;
}

static void dhcp_handle( Socket_t sock, uint8_t *rx, int rxlen,
                         const struct freertos_sockaddr *from )
{
    static uint8_t tx[ 548 ];
    dhcp_packet_t *req = ( dhcp_packet_t * ) rx;
    dhcp_packet_t *rep = ( dhcp_packet_t * ) tx;
    const uint8_t *opt;
    int optlen, i;
    uint8_t msg_type = 0;
    int is_ipxe = 0, has_arch = 0;
    uint16_t arch = 0;
    uint8_t req_ip[ 4 ];
    int has_req_ip = 0;
    uint8_t client_mac[ 6 ];
    char macbuf[ 20 ];
    char ipbuf[ 20 ];
    dhcp_lease_t *lease;
    const char *bootfile;
    size_t pos;
    uint32_t reply_ip = 0;
    struct freertos_sockaddr dst;
    uint32_t bcast;
    static const uint8_t server_ip[ 4 ] = { PXE_IP0, PXE_IP1, PXE_IP2, PXE_IP3 };
    static const uint8_t mask[ 4 ] = { 255, 255, 255, 0 };
    static const uint8_t lease_secs[ 4 ] = { 0, 0, 0x0E, 0x10 }; /* 3600 */
    static const uint8_t domain[ 8 ] = { 'r', 't', 'o', 's', '.', 'p', 'x', 'e' };
    static const uint8_t tftp_name[ 10 ] = { '1', '9', '2', '.', '1', '6', '8', '.', '5', '0' };
    uint8_t tftp_str[ 12 ];
    uint8_t type;

    ( void ) from;
    if( rxlen < 244 || req->op != 1 )
    {
        return;
    }
    if( req->cookie != DHCP_MAGIC )
    {
        return;
    }
    if( req->htype != 1 || req->hlen != 6 )
    {
        return;
    }

    memcpy( client_mac, req->chaddr, 6 );
    mac_str( client_mac, macbuf );

    /* Parse DHCP options. */
    opt = &req->options[ 0 ];
    optlen = rxlen - DHCP_OPTIONS_OFF;
    if( optlen > ( int ) sizeof( req->options ) )
    {
        optlen = ( int ) sizeof( req->options );
    }
    for( i = 0; i < optlen; )
    {
        uint8_t code = opt[ i ];
        int olen;

        if( code == 0 )
        {
            i++;
            continue;
        }
        if( code == 255 )
        {
            break;
        }
        if( i + 1 >= optlen )
        {
            break;
        }
        olen = opt[ i + 1 ];
        if( i + 2 + olen > optlen )
        {
            break;
        }
        switch( code )
        {
            case 53:
                if( olen >= 1 )
                {
                    msg_type = opt[ i + 2 ];
                }
                break;
            case 50:
                if( olen == 4 )
                {
                    memcpy( req_ip, &opt[ i + 2 ], 4 );
                    has_req_ip = 1;
                }
                break;
            case 77:
                if( src_is_ipxe( &opt[ i + 2 ], ( size_t ) olen ) )
                {
                    is_ipxe = 1;
                }
                break;
            case 93:
                if( olen >= 2 )
                {
                    arch = be16( &opt[ i + 2 ] );
                    has_arch = 1;
                }
                break;
            default:
                break;
        }
        i += 2 + olen;
    }

    if( msg_type == 7 ) /* RELEASE */
    {
        pxe_log( "[dhcp] RELEASE %s", macbuf );
        return;
    }
    if( msg_type != 1 && msg_type != 3 && msg_type != 8 )
    {
        return;
    }

    lease = lease_for( client_mac );
    bootfile = bootfile_for( is_ipxe, has_arch, arch );
    ( void ) has_req_ip;
    ( void ) req_ip;

    /* Build reply. */
    memset( tx, 0, sizeof( tx ) );
    rep->op = 2;
    rep->htype = 1;
    rep->hlen = 6;
    rep->hops = 0;
    rep->xid = req->xid;
    rep->secs = 0;
    rep->flags = req->flags;
    rep->ciaddr = 0;
    rep->yiaddr = ( msg_type == 8 ) ? 0U : ip4( lease->ip[ 0 ], lease->ip[ 1 ], lease->ip[ 2 ], lease->ip[ 3 ] );
    rep->siaddr = ip4( PXE_IP0, PXE_IP1, PXE_IP2, PXE_IP3 );
    rep->giaddr = req->giaddr;
    memcpy( rep->chaddr, client_mac, 6 );
    rep->cookie = DHCP_MAGIC;

    type = ( msg_type == 1 ) ? 2 : 5; /* OFFER or ACK */
    pos = 0;
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 53, &type, 1 );
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 54, server_ip, 4 );
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 51, lease_secs, 4 );
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 1, mask, 4 );
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 3, server_ip, 4 );
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 6, server_ip, 4 );
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 15, domain, sizeof( domain ) );
    memcpy( tftp_str, tftp_name, sizeof( tftp_name ) );
    tftp_str[ sizeof( tftp_name ) ] = '\0';
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 66, tftp_str, sizeof( tftp_name ) );
    pos = opt_add( rep->options, pos, sizeof( rep->options ), 67, bootfile, strlen( bootfile ) );
    {
        uint8_t end_opt = 255;
        pos = opt_add( rep->options, pos, sizeof( rep->options ), 255, &end_opt, 0 );
    }
    ( void ) pos;

    snprintf( ipbuf, sizeof( ipbuf ), "%u.%u.%u.%u",
              lease->ip[ 0 ], lease->ip[ 1 ], lease->ip[ 2 ], lease->ip[ 3 ] );

    /* Where to send the reply. */
    memset( &dst, 0, sizeof( dst ) );
    dst.sin_family = FREERTOS_AF_INET;
    dst.sin_port = FreeRTOS_htons( DHCP_CLIENT_PORT );
    if( req->giaddr != 0 )
    {
        dst.sin_addr = req->giaddr;
    }
    else if( msg_type == 8 && req->ciaddr != 0 )
    {
        dst.sin_addr = req->ciaddr;
    }
    else if( ( be16( ( uint8_t * ) &req->flags ) & 0x8000 ) || req->ciaddr == 0 )
    {
        bcast = ip4( 255, 255, 255, 255 );
        dst.sin_addr = bcast;
    }
    else
    {
        dst.sin_addr = req->ciaddr;
    }
    reply_ip = dst.sin_addr;

    FreeRTOS_sendto( sock, tx, sizeof( tx ), 0, &dst, sizeof( dst ) );

    pxe_log( "[dhcp] %s %s -> %s %s (boot: %s%s)",
             ( msg_type == 1 ) ? "DISCOVER" : ( ( msg_type == 8 ) ? "INFORM" : "REQUEST" ),
             macbuf,
             ( type == 2 ) ? "OFFER" : "ACK",
             ( msg_type == 8 ) ? "client" : ipbuf,
             bootfile,
             is_ipxe ? ", iPXE" : ( has_arch ? ", UEFI" : ", BIOS" ) );
    ( void ) reply_ip;
}

void dhcp_server_task( void *arg )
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
    addr.sin_port = FreeRTOS_htons( DHCP_SERVER_PORT );
    addr.sin_addr = 0;
    if( FreeRTOS_bind( sock, &addr, sizeof( addr ) ) != 0 )
    {
        pxe_log( "[dhcp] bind 67 failed" );
        vTaskDelete( NULL );
    }
    svc_dhcp_ready = 1;
    pxe_log( "[dhcp] listening on UDP/67 (pool 192.168.50.100-131)" );

    for( ; ; )
    {
        struct freertos_sockaddr from;
        socklen_t fromlen = sizeof( from );
        int32_t n = FreeRTOS_recvfrom( sock, rx, sizeof( rx ), 0, &from, &fromlen );

        if( n > 0 )
        {
            dhcp_handle( sock, rx, ( int ) n, &from );
        }
    }
}
