/* FreeRTOS portable layer for bare-metal 32-bit x86 (i386).
 *
 * Flat 32-bit protected mode, no paging, PIC remapped to 0x20, PIT IRQ0 at
 * configTICK_RATE_HZ.  Tasks all run at ring 0; a context switch saves the
 * general purpose registers + segment registers on the current task stack and
 * switches ESP through pxCurrentTCB.
 */

#include "FreeRTOS.h"
#include "task.h"

#include <stdint.h>

#define PIT_FREQ_HZ   1193182UL
#define PIC1_CMD      0x20
#define PIC1_DATA     0x21
#define PIC2_CMD      0xA0
#define PIC2_DATA     0xA1

#define VECTOR_PIT    0x20
#define VECTOR_YIELD  0x81

extern void * volatile pxCurrentTCB;
extern void vPortStartFirstTask( void );

/* Assembly entry points (port_asm.S). */
extern void isr_pit( void );
extern void isr_yield( void );
extern void isr_default( void );

static volatile UBaseType_t uxCriticalNesting = 0;

typedef struct __attribute__( ( packed ) )
{
    uint16_t usOffsetLow;
    uint16_t usSelector;
    uint8_t ucZero;
    uint8_t ucTypeAttr;
    uint16_t usOffsetHigh;
} idt_entry_t;

typedef struct __attribute__( ( packed ) )
{
    uint16_t usLimit;
    uint32_t ulBase;
} idt_ptr_t;

static idt_entry_t xIdt[ 256 ];

static void outb( uint16_t port, uint8_t value )
{
    __asm__ volatile ( "outb %0, %1" : : "a"( value ), "Nd"( port ) );
}

static void idt_set_gate( int vec, void ( *handler )( void ), uint8_t flags )
{
    uint32_t addr = ( uint32_t ) handler;

    xIdt[ vec ].usOffsetLow = ( uint16_t ) ( addr & 0xFFFFU );
    xIdt[ vec ].usSelector = 0x0008U;
    xIdt[ vec ].ucZero = 0;
    xIdt[ vec ].ucTypeAttr = flags;
    xIdt[ vec ].usOffsetHigh = ( uint16_t ) ( ( addr >> 16 ) & 0xFFFFU );
}

static void idt_init( void )
{
    int i;
    idt_ptr_t ptr;

    for( i = 0; i < 256; i++ )
    {
        idt_set_gate( i, isr_default, 0x8E );
    }
    idt_set_gate( VECTOR_PIT, isr_pit, 0x8E );
    idt_set_gate( VECTOR_YIELD, isr_yield, 0x8E );

    ptr.usLimit = (uint16_t) ( sizeof( xIdt ) - 1 );
    ptr.ulBase = (uint32_t) xIdt;
    __asm__ volatile ( "lidt %0" : : "m"( ptr ) );
}

static void pic_init( void )
{
    /* ICW1: start initialisation, ICW4 needed. */
    outb( PIC1_CMD, 0x11 );
    outb( PIC2_CMD, 0x11 );
    /* ICW2: vector offsets 0x20 / 0x28. */
    outb( PIC1_DATA, 0x20 );
    outb( PIC2_DATA, 0x28 );
    /* ICW3: cascade wiring. */
    outb( PIC1_DATA, 0x04 );
    outb( PIC2_DATA, 0x02 );
    /* ICW4: 8086 mode. */
    outb( PIC1_DATA, 0x01 );
    outb( PIC2_DATA, 0x01 );
    /* Unmask only IRQ0 (PIT); mask everything else. */
    outb( PIC1_DATA, 0xFE );
    outb( PIC2_DATA, 0xFF );
}

static void pit_init( void )
{
    uint32_t divisor = PIT_FREQ_HZ / configTICK_RATE_HZ;

    if( divisor < 2U )
    {
        divisor = 2U;
    }
    if( divisor > 65535U )
    {
        divisor = 65535U;
    }
    /* Channel 0, lobyte/hibyte, mode 3 (square wave). */
    outb( 0x43, 0x36 );
    outb( 0x40, (uint8_t) ( divisor & 0xFFU ) );
    outb( 0x40, (uint8_t) ( ( divisor >> 8 ) & 0xFFU ) );
}

/* The assembly ISR calls this; it returns non-zero when a switch is needed. */
/* The assembly ISR calls this; it returns non-zero when a switch is needed. */
uint32_t ulPortTimerTick( void )
{
    outb( PIC1_CMD, 0x20 ); /* EOI */
    return ( xTaskIncrementTick() != pdFALSE ) ? 1U : 0U;
}

void vPortEnterCritical( void )
{
    portDISABLE_INTERRUPTS();
    uxCriticalNesting++;
}

void vPortExitCritical( void )
{
    if( uxCriticalNesting > 0U )
    {
        uxCriticalNesting--;
    }
    if( uxCriticalNesting == 0U )
    {
        portENABLE_INTERRUPTS();
    }
}

uint32_t ulPortRaiseInterruptMask( void )
{
    uint32_t flags;

    __asm__ volatile ( "pushfl; popl %0; cli" : "=r"( flags ) : : "memory" );
    return flags;
}

void vPortSetInterruptMask( uint32_t ulNewMask )
{
    __asm__ volatile ( "pushl %0; popfl" : : "r"( ulNewMask ) : "memory", "cc" );
}

StackType_t * pxPortInitialiseStack( StackType_t * pxTopOfStack,
                                     TaskFunction_t pxCode,
                                     void * pvParameters )
{
    StackType_t * pxStack = pxTopOfStack;

    ( void ) pvParameters;

    /* iret frame: EFLAGS, CS, EIP. */
    *--pxStack = ( StackType_t ) 0x00000202UL;      /* EFLAGS: IF, reserved bit 1 */
    *--pxStack = ( StackType_t ) 0x00000008UL;      /* CS: kernel code selector */
    *--pxStack = ( StackType_t ) ( uint32_t ) pxCode; /* EIP */

    /* popal frame: EAX, ECX, EDX, EBX, ESP, EBP, ESI, EDI (low to high). */
    *--pxStack = 0U;                                /* EAX */
    *--pxStack = 0U;                                /* ECX */
    *--pxStack = 0U;                                /* EDX */
    *--pxStack = 0U;                                /* EBX */
    *--pxStack = 0U;                                /* ESP (ignored by popal) */
    *--pxStack = 0U;                                /* EBP */
    *--pxStack = 0U;                                /* ESI */
    *--pxStack = 0U;                                /* EDI */

    /* Segment registers popped by the restore path: DS, ES, FS, GS
     * (the restore does pop gs, pop fs, pop es, pop ds in that order). */
    *--pxStack = ( StackType_t ) 0x00000010UL;      /* DS */
    *--pxStack = ( StackType_t ) 0x00000010UL;      /* ES */
    *--pxStack = ( StackType_t ) 0x00000010UL;      /* FS */
    *--pxStack = ( StackType_t ) 0x00000010UL;      /* GS */

    return pxStack;
}

BaseType_t xPortStartScheduler( void )
{
    uxCriticalNesting = 0;
    idt_init();
    pic_init();
    pit_init();
    vPortStartFirstTask();
    return pdFAIL;
}

void vPortEndScheduler( void )
{
    for( ; ; )
    {
        __asm__ volatile ( "cli; hlt" );
    }
}

/* Default exception handler: report and halt. */
void vPortDefaultISR( void )
{
    extern void vPortFatal( const char *msg );
    vPortFatal( "unhandled x86 exception/interrupt" );
    for( ; ; )
    {
        __asm__ volatile ( "cli; hlt" );
    }
}
