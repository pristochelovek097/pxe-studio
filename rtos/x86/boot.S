/* Multiboot entry for the 32-bit x86 FreeRTOS payload. */
.section .multiboot, "a"
.align 4
.long 0x1BADB002
.long 0x00000003
.long -(0x1BADB002 + 0x00000003)

.section .text
.global _start
.type _start, @function
_start:
    cli
    /* Install our own flat GDT: 0x08 code, 0x10 data. */
    lgdt gdt_desc
    ljmp $0x08, $1f
1:
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %fs
    mov %ax, %gs
    mov %ax, %ss
    mov $stack_top, %esp
    push %ebx
    push %eax
    call kernel_main
2:
    cli
    hlt
    jmp 2b

.section .rodata
.align 8
gdt:
    .quad 0x0000000000000000
    .quad 0x00CF9A000000FFFF   /* code: base 0, limit 4G, 32-bit, ring 0 */
    .quad 0x00CF92000000FFFF   /* data: base 0, limit 4G, 32-bit, ring 0 */
gdt_end:
gdt_desc:
    .word gdt_end - gdt - 1
    .long gdt

.section .bss
.align 16
stack_bottom:
.skip 65536
stack_top:
