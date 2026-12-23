/* PXE Studio — bare-metal FreeRTOS demo for 32-bit x86 (multiboot ELF).
 *
 * Booted by iPXE from the regular PXE Studio menu.  It runs the real
 * FreeRTOS scheduler on the client CPU (PIT tick, preemptive tasks) and
 * draws a live status screen on the VGA text console + COM1.
 */

#include "FreeRTOS.h"
#include "task.h"

#include <stdint.h>
#include <stddef.h>

#define VGA_COLS 80
#define VGA_ROWS 25
#define VGA_ATTR(fg, bg) ((uint8_t)(((bg) << 4) | ((fg) & 0x0F)))

static volatile uint16_t *const VGA = (volatile uint16_t *) 0xB8000;
static volatile uint32_t g_frames;
static volatile uint32_t g_heartbeats;

/* ------------------------------------------------------------------ */
/* freestanding helpers                                                */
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

size_t strlen(const char *s)
{
    size_t n = 0;
    while (s[n] != '\0')
    {
        n++;
    }
    return n;
}

char *strcpy(char *dst, const char *src)
{
    char *d = dst;
    while ((*d++ = *src++) != '\0')
    {
    }
    return dst;
}

int strcmp(const char *a, const char *b)
{
    while (*a && *a == *b)
    {
        a++;
        b++;
    }
    return (unsigned char) *a - (unsigned char) *b;
}

int memcmp(const void *a, const void *b, size_t n)
{
    const unsigned char *x = (const unsigned char *) a;
    const unsigned char *y = (const unsigned char *) b;
    while (n--)
    {
        if (*x != *y)
        {
            return (int) *x - (int) *y;
        }
        x++;
        y++;
    }
    return 0;
}

void *memmove(void *dst, const void *src, size_t n)
{
    unsigned char *d = (unsigned char *) dst;
    const unsigned char *s = (const unsigned char *) src;
    if (d < s)
    {
        while (n--)
        {
            *d++ = *s++;
        }
    }
    else if (d > s)
    {
        d += n;
        s += n;
        while (n--)
        {
            *--d = *--s;
        }
    }
    return dst;
}

static void outb(uint16_t port, uint8_t val)
{
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static uint8_t inb(uint16_t port)
{
    uint8_t v;
    __asm__ volatile ("inb %1, %0" : "=a"(v) : "Nd"(port));
    return v;
}

static void serial_init(void)
{
    outb(0x3F8 + 1, 0x00);
    outb(0x3F8 + 3, 0x80);
    outb(0x3F8 + 0, 0x01);
    outb(0x3F8 + 1, 0x00);
    outb(0x3F8 + 3, 0x03);
    outb(0x3F8 + 2, 0xC7);
    outb(0x3F8 + 4, 0x0B);
}

static void serial_putc(char c)
{
    int i;
    for (i = 0; i < 100000 && !(inb(0x3F8 + 5) & 0x20); i++)
    {
    }
    outb(0x3F8, (uint8_t) c);
}

static void serial_puts(const char *s)
{
    while (*s)
    {
        if (*s == '\n')
        {
            serial_putc('\r');
        }
        serial_putc(*s++);
    }
}

/* ------------------------------------------------------------------ */
/* VGA text console                                                    */
/* ------------------------------------------------------------------ */

static void vga_put(int row, int col, char ch, uint8_t attr)
{
    if (row >= 0 && row < VGA_ROWS && col >= 0 && col < VGA_COLS)
    {
        VGA[row * VGA_COLS + col] = (uint16_t) ((uint8_t) ch | ((uint16_t) attr << 8));
    }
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
    int len = (int) strlen(s);
    vga_puts(row, (VGA_COLS - len) / 2, s, attr);
}

static void put_u32(char *dst, size_t cap, size_t *pos, uint32_t value)
{
    char tmp[12];
    int n = 0;
    if (value == 0)
    {
        tmp[n++] = '0';
    }
    while (value > 0 && n < (int) sizeof(tmp))
    {
        tmp[n++] = (char) ('0' + (value % 10U));
        value /= 10U;
    }
    while (n > 0 && *pos + 1 < cap)
    {
        dst[(*pos)++] = tmp[--n];
    }
}

static void append_str(char *dst, size_t cap, size_t *pos, const char *s)
{
    while (*s && *pos + 1 < cap)
    {
        dst[(*pos)++] = *s++;
    }
}

/* ------------------------------------------------------------------ */
/* FreeRTOS tasks                                                      */
/* ------------------------------------------------------------------ */

static void task_heartbeat(void *arg)
{
    char line[80];
    size_t pos;
    (void) arg;
    for (;;)
    {
        g_heartbeats++;
        pos = 0;
        append_str(line, sizeof(line), &pos, "FreeRTOS heartbeat #");
        put_u32(line, sizeof(line), &pos, g_heartbeats);
        append_str(line, sizeof(line), &pos, "  tick=");
        put_u32(line, sizeof(line), &pos, (uint32_t) xTaskGetTickCount());
        line[pos] = '\0';
        serial_puts("[rtos-x86] ");
        serial_puts(line);
        serial_puts("\n");
        vTaskDelay(pdMS_TO_TICKS(500));
    }
}

static void task_ball(void *arg)
{
    static const char spin[] = "|/-\\";
    char line[80];
    size_t pos;
    int bar_pos = 4, dir = 1, i;
    (void) arg;
    for (;;)
    {
        g_frames++;
        for (i = 4; i < VGA_COLS - 4; i++)
        {
            vga_put(13, i, ' ', VGA_ATTR(0, 8));
        }
        bar_pos += dir;
        if (bar_pos >= VGA_COLS - 6)
        {
            dir = -1;
        }
        if (bar_pos <= 4)
        {
            dir = 1;
        }
        vga_put(13, bar_pos, '@', VGA_ATTR(14, 8));
        vga_put(13, bar_pos - dir, 'o', VGA_ATTR(10, 8));

        pos = 0;
        append_str(line, sizeof(line), &pos, "FRAME ");
        put_u32(line, sizeof(line), &pos, g_frames);
        append_str(line, sizeof(line), &pos, "  [");
        line[pos++] = spin[g_frames & 3U];
        append_str(line, sizeof(line), &pos, "]  Preemptive scheduler active");
        line[pos] = '\0';
        vga_puts(16, 4, line, VGA_ATTR(11, 1));
        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

static void task_clock(void *arg)
{
    char line[80];
    size_t pos;
    (void) arg;
    for (;;)
    {
        pos = 0;
        append_str(line, sizeof(line), &pos, "Uptime: ");
        put_u32(line, sizeof(line), &pos, (uint32_t) (xTaskGetTickCount() / configTICK_RATE_HZ));
        append_str(line, sizeof(line), &pos, " s   Tasks: 3   Tick: 100 Hz   Heap free: ");
        put_u32(line, sizeof(line), &pos, (uint32_t) xPortGetFreeHeapSize());
        append_str(line, sizeof(line), &pos, " bytes");
        line[pos] = '\0';
        vga_puts(18, 4, line, VGA_ATTR(7, 1));
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

/* ------------------------------------------------------------------ */
/* entry / assertions                                                  */
/* ------------------------------------------------------------------ */

void vAssertCalledFileLine(const char *file, int line)
{
    char buf[120];
    size_t pos = 0;
    append_str(buf, sizeof(buf), &pos, "ASSERT FAILED: ");
    append_str(buf, sizeof(buf), &pos, file);
    append_str(buf, sizeof(buf), &pos, ":");
    put_u32(buf, sizeof(buf), &pos, (uint32_t) line);
    buf[pos] = '\0';
    serial_puts("\n[rtos-x86] ");
    serial_puts(buf);
    serial_puts("\n");
    vga_puts(23, 2, buf, VGA_ATTR(15, 4));
    for (;;)
    {
        __asm__ volatile ("cli; hlt");
    }
}

void vPortFatal(const char *msg)
{
    serial_puts("\n[rtos-x86] FATAL: ");
    serial_puts(msg);
    serial_puts("\n");
    vga_puts(23, 2, msg, VGA_ATTR(15, 4));
}

void vApplicationIdleHook(void)
{
    __asm__ volatile ("hlt");
}

void kernel_main(uint32_t magic, uint32_t multiboot_addr)
{
    (void) multiboot_addr;
    serial_init();
    vga_clear(VGA_ATTR(7, 1));

    vga_center(1, "P X E   S T U D I O   R T O S   ( x 8 6   F r e e R T O S )", VGA_ATTR(14, 1));
    vga_center(2, "Real FreeRTOS kernel booted over the network on a 32-bit x86 CPU", VGA_ATTR(11, 1));
    vga_puts(4, 4, "Kernel   : FreeRTOS " tskKERNEL_VERSION_NUMBER " (preemptive, tick = 100 Hz)", VGA_ATTR(7, 1));
    vga_puts(5, 4, "Loader   : multiboot ELF via iPXE  (PXE Studio PXE menu)", VGA_ATTR(7, 1));
    vga_puts(6, 4, "Interrupts: PIC + PIT IRQ0, IDT, software yield int 0x81", VGA_ATTR(7, 1));
    vga_puts(7, 4, "Tasks    : heartbeat (500 ms), animator (50 ms), clock (1 s)", VGA_ATTR(7, 1));
    vga_puts(9, 4, "This is not a static demo: the FreeRTOS scheduler switches tasks", VGA_ATTR(10, 1));
    vga_puts(10, 4, "on every timer tick and uses the FreeRTOS heap for task stacks.", VGA_ATTR(10, 1));
    vga_puts(12, 4, "STATUS: RUNNING", VGA_ATTR(10, 1));

    serial_puts("\n[rtos-x86] PXE Studio FreeRTOS x86 payload\n");
    serial_puts("[rtos-x86] multiboot magic ");
    serial_puts(magic == 0x2BADB002U ? "OK" : "BAD");
    serial_puts(", FreeRTOS " tskKERNEL_VERSION_NUMBER "\n");

    xTaskCreate(task_heartbeat, "heartbeat", 512, NULL, 2, NULL);
    xTaskCreate(task_ball, "ball", 512, NULL, 1, NULL);
    xTaskCreate(task_clock, "clock", 512, NULL, 1, NULL);

    vTaskStartScheduler();

    serial_puts("[rtos-x86] scheduler returned unexpectedly\n");
    vga_puts(23, 2, "Scheduler failed to start", VGA_ATTR(15, 4));
    for (;;)
    {
        __asm__ volatile ("cli; hlt");
    }
}
