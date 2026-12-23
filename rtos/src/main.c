/* PXE Studio RTOS — FreeRTOS PXE server on ARM Cortex-M3 (MPS2-AN385 / QEMU).
 *
 * Services running on top of FreeRTOS + FreeRTOS+TCP:
 *   UDP 67  DHCP server (offers IP + PXE bootfile; BIOS and UEFI clients)
 *   UDP 69  TFTP server (iPXE bootloader / script / demo kernel from flash)
 *   TCP 80  HTTP server (iPXE script assets + live status page)
 *
 * The boot files are embedded into the ELF as .rodata via .incbin, so the
 * whole server is a single self-contained image loaded by QEMU's -kernel.
 */

#include <FreeRTOS.h>
#include <task.h>
#include <FreeRTOS_IP.h>
#include <FreeRTOS_Sockets.h>

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "pxe.h"
#include "CMSIS/CMSDK_CM3.h"

extern void uart_init( void );

/* ------------------------------------------------------------------ */
/* assets                                                              */
/* ------------------------------------------------------------------ */

extern const unsigned char asset_undionly_start[], asset_undionly_end[];
extern const unsigned char asset_ipxe_efi_start[], asset_ipxe_efi_end[];
extern const unsigned char asset_script_start[], asset_script_end[];
extern const unsigned char asset_demo_start[], asset_demo_end[];
extern const unsigned char asset_demo_efi_start[], asset_demo_efi_end[];

static const pxe_asset_t g_assets[] =
{
    { "undionly.kpxe",  asset_undionly_start, asset_undionly_end, "application/octet-stream" },
    { "ipxe.efi",       asset_ipxe_efi_start, asset_ipxe_efi_end, "application/octet-stream" },
    { "pxe-rtos.ipxe",  asset_script_start,  asset_script_end,  "text/plain" },
    { "rtos-demo.elf",  asset_demo_start,    asset_demo_end,    "application/octet-stream" },
    { "rtos-demo.efi",  asset_demo_efi_start, asset_demo_efi_end, "application/octet-stream" },
};

const pxe_asset_t * asset_list( size_t *count )
{
    if( count != NULL )
    {
        *count = sizeof( g_assets ) / sizeof( g_assets[ 0 ] );
    }
    return g_assets;
}

static char xlower( char c )
{
    return ( c >= 'A' && c <= 'Z' ) ? ( char ) ( c - 'A' + 'a' ) : c;
}

static int name_equal( const char *a, const char *b )
{
    while( ( *a != '\0' ) && ( *b != '\0' ) )
    {
        if( xlower( *a ) != xlower( *b ) )
        {
            return 0;
        }
        a++;
        b++;
    }
    return ( *a == '\0' ) && ( *b == '\0' );
}

const pxe_asset_t * asset_find( const char *name )
{
    size_t i;
    const char *slash;

    if( name == NULL )
    {
        return NULL;
    }
    /* Tolerate a leading "/" or "tftp/" prefix. */
    while( *name == '/' )
    {
        name++;
    }
    slash = strchr( name, '/' );
    if( ( slash != NULL ) && ( slash != name ) )
    {
        /* keep the full path; only asset names without directories exist */
    }
    for( i = 0; i < sizeof( g_assets ) / sizeof( g_assets[ 0 ] ); i++ )
    {
        if( name_equal( g_assets[ i ].name, name ) )
        {
            return &g_assets[ i ];
        }
    }
    return NULL;
}

/* ------------------------------------------------------------------ */
/* logging over the MPS2 UART0 (polled, from inside a critical section) */
/* ------------------------------------------------------------------ */

#define UART0_DATA ( * ( volatile uint32_t * ) 0x40004000U )

void pxe_log( const char *fmt, ... )
{
    char buf[ 320 ];
    va_list ap;
    int n, i;

    va_start( ap, fmt );
    n = vsnprintf( buf, sizeof( buf ), fmt, ap );
    va_end( ap );
    if( n <= 0 )
    {
        return;
    }
    if( n >= ( int ) sizeof( buf ) )
    {
        n = ( int ) sizeof( buf ) - 1;
    }
    if( n > 0 && buf[ n - 1 ] != '\n' && n < ( int ) sizeof( buf ) - 1 )
    {
        buf[ n++ ] = '\n';
    }
    {
        uint32_t ipsr;
        __asm volatile ( "mrs %0, ipsr" : "=r" ( ipsr ) );
        if( ipsr != 0 )
        {
            /* Called from an exception/ISR: use the ISR-safe critical section. */
            UBaseType_t saved = taskENTER_CRITICAL_FROM_ISR();
            for( i = 0; i < n; i++ )
            {
                UART0_DATA = ( uint32_t ) ( unsigned char ) buf[ i ];
            }
            taskEXIT_CRITICAL_FROM_ISR( saved );
        }
        else
        {
            taskENTER_CRITICAL();
            for( i = 0; i < n; i++ )
            {
                UART0_DATA = ( uint32_t ) ( unsigned char ) buf[ i ];
            }
            taskEXIT_CRITICAL();
        }
    }
}

/* ------------------------------------------------------------------ */
/* network identity                                                    */
/* ------------------------------------------------------------------ */

static const uint8_t ucIPAddress[ 4 ] = { PXE_IP0, PXE_IP1, PXE_IP2, PXE_IP3 };
static const uint8_t ucNetMask[ 4 ] = { 255, 255, 255, 0 };
static const uint8_t ucGatewayAddress[ 4 ] = { PXE_IP0, PXE_IP1, PXE_IP2, PXE_IP3 };
static const uint8_t ucDNSServerAddress[ 4 ] = { PXE_IP0, PXE_IP1, PXE_IP2, PXE_IP3 };
static const uint8_t ucMACAddress[ 6 ] = { 0x02, 0x50, 0x58, 0x45, 0x52, 0x54 };

/* ------------------------------------------------------------------ */
/* hooks required by FreeRTOS / FreeRTOS+TCP / newlib                  */
/* ------------------------------------------------------------------ */

BaseType_t xApplicationGetRandomNumber( uint32_t * pulNumber )
{
    static uint32_t state = 0x13579BDFU;

    if( pulNumber == NULL )
    {
        return pdFALSE;
    }
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    *pulNumber = state;
    return pdTRUE;
}

uint32_t ulApplicationGetNextSequenceNumber( uint32_t ulSourceAddress,
                                             uint16_t usSourcePort,
                                             uint32_t ulDestinationAddress,
                                             uint16_t usDestinationPort )
{
    uint32_t rnd = 0;

    ( void ) ulSourceAddress;
    ( void ) usSourcePort;
    ( void ) ulDestinationAddress;
    ( void ) usDestinationPort;
    ( void ) xApplicationGetRandomNumber( &rnd );
    return rnd;
}

void vAssertCalledFileLine( const char *file, int line )
{
    const char *base = strrchr( file, '/' );
    pxe_log( "[rtos] ASSERT FAILED at %s:%d", base ? base + 1 : file, line );
    taskDISABLE_INTERRUPTS();
    for( ; ; )
    {
    }
}

void vApplicationMallocFailedHook( void )
{
    pxe_log( "[rtos] FATAL: malloc failed" );
    taskDISABLE_INTERRUPTS();
    for( ; ; )
    {
    }
}

void vApplicationStackOverflowHook( TaskHandle_t xTask,
                                    char * pcTaskName )
{
    ( void ) xTask;
    pxe_log( "[rtos] FATAL: stack overflow in %s", pcTaskName ? pcTaskName : "?" );
    taskDISABLE_INTERRUPTS();
    for( ; ; )
    {
    }
}

/* ------------------------------------------------------------------ */
/* network up hook: start services once the IP stack is ready          */
/* ------------------------------------------------------------------ */

volatile int svc_dhcp_ready = 0;
volatile int svc_tftp_ready = 0;
volatile int svc_http_ready = 0;

void vApplicationIPNetworkEventHook( eIPCallbackEvent_t eNetworkEvent )
{
    static int tasks_created = 0;

    if( eNetworkEvent == eNetworkUp )
    {
        pxe_log( "[net] link up: %s/24 mac 02:50:58:45:52:54", PXE_SERVER_IP_DOTTED );
        if( tasks_created == 0 )
        {
            tasks_created = 1;
            xTaskCreate( dhcp_server_task, "dhcp", 2048, NULL, 3, NULL );
            xTaskCreate( tftp_server_task, "tftp", 3072, NULL, 3, NULL );
            xTaskCreate( http_server_task, "http", 3072, NULL, 2, NULL );
        }
    }
    else
    {
        pxe_log( "[net] link down" );
    }
}

/* Monitor task: prints the READY marker once all three sockets are bound. */
static void monitor_task( void *arg )
{
    ( void ) arg;
    for( ; ; )
    {
        if( svc_dhcp_ready && svc_tftp_ready && svc_http_ready )
        {
            pxe_log( "[rtos] READY: DHCP/67, TFTP/69, HTTP/80 online" );
            vTaskDelete( NULL );
        }
        vTaskDelay( pdMS_TO_TICKS( 50 ) );
    }
}

/* ------------------------------------------------------------------ */
/* entry point                                                         */
/* ------------------------------------------------------------------ */

int main( void )
{
    BaseType_t ok;

    uart_init();
    pxe_log( "" );
    pxe_log( "============================================================" );
    pxe_log( "  PXE Studio RTOS %s", "1.0" );
    pxe_log( "  Kernel : FreeRTOS %s + FreeRTOS+TCP", tskKERNEL_VERSION_NUMBER );
    pxe_log( "  Board  : ARM Cortex-M3 MPS2-AN385 (QEMU), SMSC LAN9118" );
    pxe_log( "  Server : %s  (%s)", PXE_SERVER_IP_DOTTED, "02:50:58:45:52:54" );
    pxe_log( "  Flash  : DHCP/67  TFTP/69  HTTP/80  (embedded iPXE+script)" );
    pxe_log( "============================================================" );

    /* Ethernet IRQ priority must be numerically >= configMAX_SYSCALL_INTERRUPT_PRIORITY. */
    NVIC_SetPriority( ETHERNET_IRQn, configMAC_INTERRUPT_PRIORITY );
    pxe_log( "[rtos] FreeRTOS_IPInit ..." );
    ok = FreeRTOS_IPInit( ucIPAddress, ucNetMask, ucGatewayAddress,
                          ucDNSServerAddress, ucMACAddress );
    configASSERT( ok == pdTRUE );

    xTaskCreate( monitor_task, "monitor", 512, NULL, 1, NULL );
    vTaskStartScheduler();

    for( ; ; )
    {
    }
}
