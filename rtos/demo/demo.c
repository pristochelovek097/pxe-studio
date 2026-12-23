/* PXE Studio RTOS demo payload — tiny multiboot kernel (VGA text + COM1).
 *
 * It is not Linux: it is a freestanding 32-bit ELF whose only job is to show
 * that the chain "FreeRTOS PXE server -> DHCP -> TFTP -> iPXE -> HTTP" really
 * delivered an executable to a real PXE client.  Runs without paging or
 * interrupts, draws a colourful status screen on VGA text memory at 0xB8000
 * and animates a small spinner/ball using RDTSC.
 */

#include <stdint.h>
#include <stddef.h>

#define VGA_COLS 80
#define VGA_ROWS 25
#define VGA_ATTR(fg, bg) ((uint8_t)(((bg) << 4) | ((fg) & 0x0F)))

static volatile uint16_t *const VGA = (volatile uint16_t *) 0xB8000;

typedef struct
{
    uint32_t flags;
    uint32_t mem_lower;
    uint32_t mem_upper;
    uint32_t boot_device;
    uint32_t cmdline;
    uint32_t mods_count;
    uint32_t mods_addr;
} multiboot_info_t;

/* ------------------------------------------------------------------ */
/* minimal libc bits (the payload is linked without libc/libgcc)       */
/* ------------------------------------------------------------------ */

void *memset(void *dst, int c, size_t n)
{
    uint8_t *d = (uint8_t *) dst;
    while (n--)
    {
        *d++ = (uint8_t) c;
    }
    return dst;
}

void *memcpy(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *) dst;
    const uint8_t *s = (const uint8_t *) src;
    while (n--)
    {
        *d++ = *s++;
    }
    return dst;
}

/* ------------------------------------------------------------------ */
/* VGA helpers                                                         */
/* ------------------------------------------------------------------ */

static void vga_put(int row, int col, char ch, uint8_t attr)
{
    if (row < 0 || row >= VGA_ROWS || col < 0 || col >= VGA_COLS)
    {
        return;
    }
    VGA[row * VGA_COLS + col] = (uint16_t) ((uint8_t) ch | ((uint16_t) attr << 8));
}

static void vga_puts(int row, int col, const char *s, uint8_t attr)
{
    while (*s && col < VGA_COLS)
    {
        vga_put(row, col++, *s++, attr);
    }
}

static void vga_clear(uint8_t attr)
{
    int i;
    for (i = 0; i < VGA_COLS * VGA_ROWS; i++)
    {
        VGA[i] = (uint16_t) (' ' | ((uint16_t) attr << 8));
    }
}

static void vga_center(int row, const char *s, uint8_t attr)
{
    int len = 0;
    while (s[len])
    {
        len++;
    }
    vga_puts(row, (VGA_COLS - len) / 2, s, attr);
}

static char hex_digit(uint32_t v)
{
    v &= 0xF;
    return (char) (v < 10 ? ('0' + v) : ('a' + v - 10));
}

static void vga_hex32(int row, int col, uint32_t v, uint8_t attr)
{
    int i;
    vga_puts(row, col, "0x", attr);
    for (i = 7; i >= 0; i--)
    {
        vga_put(row, col + 2 + (7 - i), hex_digit(v >> (i * 4)), attr);
    }
}

/* ------------------------------------------------------------------ */
/* COM1 serial (for debugging with -serial file:...)                   */
/* ------------------------------------------------------------------ */

static void outb(uint16_t port, uint8_t val)
{
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static void ser_init(void)
{
    outb(0x3F8 + 1, 0x00);
    outb(0x3F8 + 3, 0x80);
    outb(0x3F8 + 0, 0x01);
    outb(0x3F8 + 1, 0x00);
    outb(0x3F8 + 3, 0x03);
    outb(0x3F8 + 2, 0xC7);
    outb(0x3F8 + 4, 0x0B);
}

static int ser_tx_ready(void)
{
    uint8_t lsr;
    __asm__ volatile ("inb %1, %0" : "=a"(lsr) : "Nd"((uint16_t) (0x3F8 + 5)));
    return (lsr & 0x20) != 0;
}

static void ser_putc(char c)
{
    while (!ser_tx_ready())
    {
    }
    outb(0x3F8, (uint8_t) c);
}

static void ser_puts(const char *s)
{
    while (*s)
    {
        ser_putc(*s++);
    }
}

/* ------------------------------------------------------------------ */
/* demo                                                               */
/* ------------------------------------------------------------------ */

static uint32_t rdtsc(void)
{
    uint32_t lo, hi;
    __asm__ volatile ("rdtsc" : "=a"(lo), "=d"(hi));
    return lo;
}

static void delay(volatile uint32_t n)
{
    while (n--)
    {
        __asm__ volatile ("pause");
    }
}

void demo_main(uint32_t magic, multiboot_info_t *mbi)
{
    const uint8_t bg = VGA_ATTR(7, 1);       /* white on blue */
    const uint8_t bg_dim = VGA_ATTR(3, 1);   /* cyan on blue */
    const uint8_t bg_yellow = VGA_ATTR(14, 1);
    const uint8_t bg_green = VGA_ATTR(10, 1);
    const uint8_t frame = VGA_ATTR(11, 1);
    const uint8_t bar_bg = VGA_ATTR(0, 7);   /* black on grey */
    int row, i;
    uint32_t frame_no = 0;
    int pos = 2, dir = 1;
    uint32_t ticks_start, ticks_now;

    ser_init();
    ser_puts("\n[rtos-demo] PXE Studio RTOS demo payload booted over the network\n");

    vga_clear(bg);

    /* Frame. */
    vga_put(0, 0, '+', frame);
    for (i = 1; i < VGA_COLS - 1; i++)
    {
        vga_put(0, i, '-', frame);
    }
    vga_put(0, VGA_COLS - 1, '+', frame);
    for (row = 1; row < VGA_ROWS - 1; row++)
    {
        vga_put(row, 0, '|', frame);
        vga_put(row, VGA_COLS - 1, '|', frame);
    }
    vga_put(VGA_ROWS - 1, 0, '+', frame);
    for (i = 1; i < VGA_COLS - 1; i++)
    {
        vga_put(VGA_ROWS - 1, i, '-', frame);
    }
    vga_put(VGA_ROWS - 1, VGA_COLS - 1, '+', frame);

    vga_center(2, "P X E   S T U D I O   R T O S", bg_yellow);
    vga_center(3, "network boot demo payload", bg_dim);

    vga_puts(5, 4, "Server   : FreeRTOS PXE server @ 192.168.50.1", bg);
    vga_puts(6, 4, "Services : DHCP/67  ->  TFTP/69  ->  HTTP/80", bg);
    vga_puts(7, 4, "Chain    : PXE ROM -> iPXE -> multiboot ELF", bg);
    vga_puts(8, 4, "Platform : ARM Cortex-M3 (MPS2-AN385) + x86_64 client", bg);

    if (magic == 0x2BADB002 && mbi != NULL)
    {
        vga_puts(10, 4, "Multiboot: OK   magic=0x2BADB002   info=", bg_green);
        vga_hex32(10, 48, (uint32_t) (uintptr_t) mbi, bg_green);
        vga_puts(11, 4, "Lower RAM: ", bg);
        vga_hex32(11, 15, mbi->mem_lower, bg_yellow);
        vga_puts(11, 30, "KiB   Upper RAM: ", bg);
        vga_hex32(11, 47, mbi->mem_upper, bg_yellow);
        vga_puts(11, 63, "KiB", bg);
    }
    else
    {
        vga_puts(10, 4, "Multiboot info not provided by loader", VGA_ATTR(12, 1));
    }

    vga_puts(13, 4, "Boot files delivered by the RTOS server:", bg_dim);
    vga_puts(14, 4, "  undionly.kpxe / ipxe.efi  (TFTP, embedded in flash)", bg);
    vga_puts(15, 4, "  pxe-rtos.ipxe             (TFTP, iPXE script)", bg);
    vga_puts(16, 4, "  rtos-demo.elf             (HTTP, this ELF image)", bg);

    /* Animation bar. */
    for (i = 2; i < VGA_COLS - 2; i++)
    {
        vga_put(18, i, ' ', bar_bg);
    }
    vga_puts(20, 4, "STATUS: RUNNING (booted over the network)", bg_green);

    ticks_start = rdtsc();
    {
        static const char spin[] = "|/-\\";
        for (;;)
        {
            ticks_now = rdtsc();
            pos += dir;
            if (pos >= VGA_COLS - 4)
            {
                dir = -1;
            }
            if (pos <= 2)
            {
                dir = 1;
            }
            for (i = 2; i < VGA_COLS - 2; i++)
            {
                vga_put(18, i, ' ', bar_bg);
            }
            vga_put(18, pos, '@', VGA_ATTR(12, 7));

            vga_put(20, 70, spin[frame_no & 3], bg_yellow);
            if ((frame_no & 7) == 0)
            {
                vga_puts(20, 50, "ticks ", bg_dim);
                vga_hex32(20, 56, ticks_now - ticks_start, bg_dim);
            }
            frame_no++;
            delay(350000);
        }
    }
}
