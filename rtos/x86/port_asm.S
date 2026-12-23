/* Low-level context switch and interrupt entry stubs for FreeRTOS x86. */

.code32
.section .text

.extern pxCurrentTCB
.extern vTaskSwitchContext
.extern ulPortTimerTick
.extern vPortDefaultISR
.extern vPortStartFirstTask

/* Save register state on the current stack, then either handle a tick or
 * perform a full context switch. */
.macro SAVE_CONTEXT
    pushal
    push %ds
    push %es
    push %fs
    push %gs
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %fs
    mov %ax, %gs
.endm

.macro RESTORE_CONTEXT
    pop %gs
    pop %fs
    pop %es
    pop %ds
    popal
    iret
.endm

.global isr_default
.type isr_default, @function
isr_default:
    pushal
    push %ds
    push %es
    push %fs
    push %gs
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    call vPortDefaultISR
1:
    cli
    hlt
    jmp 1b

.global isr_pit
.type isr_pit, @function
isr_pit:
    cli
    SAVE_CONTEXT
    call ulPortTimerTick
    test %eax, %eax
    jz 1f
    jmp context_switch
1:
    RESTORE_CONTEXT

.global isr_yield
.type isr_yield, @function
isr_yield:
    cli
    SAVE_CONTEXT

context_switch:
    /* Save current ESP into current TCB->pxTopOfStack. */
    mov %esp, %eax
    mov pxCurrentTCB, %ecx
    mov %eax, (%ecx)

    /* Pick the next task. */
    call vTaskSwitchContext

    /* Restore ESP from the new TCB->pxTopOfStack. */
    mov pxCurrentTCB, %ecx
    mov (%ecx), %esp
    RESTORE_CONTEXT

.global vPortStartFirstTask
.type vPortStartFirstTask, @function
vPortStartFirstTask:
    cli
    mov pxCurrentTCB, %ecx
    mov (%ecx), %esp
    RESTORE_CONTEXT

.section .note.GNU-stack,"",@progbits
