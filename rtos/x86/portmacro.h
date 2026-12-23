/* FreeRTOS portmacro.h for a bare-metal 32-bit x86 (i386) target. */

#ifndef PORTMACRO_H
#define PORTMACRO_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define portCHAR          char
#define portFLOAT         float
#define portDOUBLE        double
#define portLONG          long
#define portSHORT         short
#define portSTACK_TYPE    uint32_t
#define portBASE_TYPE     long

typedef portSTACK_TYPE   StackType_t;
typedef long             BaseType_t;
typedef unsigned long    UBaseType_t;
typedef uint32_t         TickType_t;

#define portMAX_DELAY              ( TickType_t ) 0xffffffffUL
#define portTICK_TYPE_IS_ATOMIC    1

#define portSTACK_GROWTH      ( -1 )
#define portTICK_PERIOD_MS    ( ( TickType_t ) 1000 / configTICK_RATE_HZ )
#define portBYTE_ALIGNMENT    8
#define portDONT_DISCARD      __attribute__( ( used ) )

/* Trigger software interrupt 0x81; the handler performs the context switch. */
#define portYIELD()                                   \
    do {                                              \
        __asm__ volatile ( "int $0x81" ::: "memory" ); \
    } while( 0 )

#define portEND_SWITCHING_ISR( xSwitchRequired ) \
    do {                                         \
        if( ( xSwitchRequired ) != pdFALSE )     \
        {                                        \
            portYIELD();                         \
        }                                        \
    } while( 0 )
#define portYIELD_FROM_ISR( x )    portEND_SWITCHING_ISR( x )

/* Critical sections are implemented with the interrupt flag. */
extern void vPortEnterCritical( void );
extern void vPortExitCritical( void );
extern uint32_t ulPortRaiseInterruptMask( void );
extern void vPortSetInterruptMask( uint32_t ulNewMask );

#define portDISABLE_INTERRUPTS()                  do { __asm__ volatile ( "cli" ::: "memory" ); } while( 0 )
#define portENABLE_INTERRUPTS()                   do { __asm__ volatile ( "sti" ::: "memory" ); } while( 0 )
#define portENTER_CRITICAL()                      vPortEnterCritical()
#define portEXIT_CRITICAL()                       vPortExitCritical()
#define portSET_INTERRUPT_MASK_FROM_ISR()         ulPortRaiseInterruptMask()
#define portCLEAR_INTERRUPT_MASK_FROM_ISR( x )    vPortSetInterruptMask( x )

#define portTASK_FUNCTION_PROTO( vFunction, pvParameters )    void vFunction( void * pvParameters )
#define portTASK_FUNCTION( vFunction, pvParameters )          void vFunction( void * pvParameters )

#ifdef __cplusplus
}
#endif

#endif /* PORTMACRO_H */
