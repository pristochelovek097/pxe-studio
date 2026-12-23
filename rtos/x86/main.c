/* PXE Studio — bare-metal FreeRTOS demo for 32-bit x86 (multiboot ELF).
 *
 * Booted by iPXE from the regular PXE Studio menu.  It runs the real
 * FreeRTOS scheduler on the client CPU (PIT tick, preemptive tasks) and
 * draws a live status screen on the VGA text console + COM1.
 *
 * Pressing [C] switches to the FreeRTOS interactive console: a standard
 * FreeRTOS banner plus a small shell with real kernel introspection
 * (task list / stack high-water marks, heap statistics, heap self-test,
 * micro-benchmark and a dynamically created load task).  Commands can be
 * typed on the PS/2 keyboard or over COM1; Esc or "exit" returns to the
 * status screen.
 */

#include "FreeRTOS.h"
#include "task.h"
#include "portable.h"

#include <stdint.h>
#include <stddef.h>

#define VGA_COLS 80
#define VGA_ROWS 25
#define VGA_ATTR(fg, bg) ((uint8_t)(((bg) << 4) | ((fg) & 0x0F)))

static volatile uint16_t *const VGA = (volatile uint16_t *) 0xB8000;
static volatile uint32_t g_frames;
static volatile uint32_t g_heartbeats;
static volatile int g_console;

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
/* status screen                                                       */
/* ------------------------------------------------------------------ */

static void draw_status_screen(void)
{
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
    vga_puts(20, 4, "Press [C] to open the FreeRTOS console (tasks / mem / heap / bench)", VGA_ATTR(14, 1));
    vga_puts(21, 4, "Console input: PS/2 keyboard or COM1 serial (Esc / exit returns)", VGA_ATTR(7, 1));
}

/* ------------------------------------------------------------------ */
/* FreeRTOS console                                                    */
/* ------------------------------------------------------------------ */

static char g_cmd[72];
static int g_cmd_len;
static int con_row;
static int con_col;

static void con_putc(char c)
{
    if (c == '\r')
    {
        return;
    }
    if (c == '\n')
    {
        serial_putc('\r');
        serial_putc('\n');
        con_col = 0;
        con_row++;
        if (con_row >= 24)
        {
            int r, col;
            for (r = 0; r < 23; r++)
            {
                for (col = 0; col < VGA_COLS; col++)
                {
                    VGA[r * VGA_COLS + col] = VGA[(r + 1) * VGA_COLS + col];
                }
            }
            for (col = 0; col < VGA_COLS; col++)
            {
                VGA[23 * VGA_COLS + col] = (uint16_t) (' ' | ((uint16_t) VGA_ATTR(7, 0) << 8));
            }
            con_row = 23;
        }
        return;
    }
    if (c == '\t')
    {
        int k;
        for (k = 0; k < 4; k++)
        {
            con_putc(' ');
        }
        return;
    }
    serial_putc(c);
    if (con_col >= VGA_COLS)
    {
        con_col = 0;
        con_row++;
        if (con_row >= 24)
        {
            int r, col;
            for (r = 0; r < 23; r++)
            {
                for (col = 0; col < VGA_COLS; col++)
                {
                    VGA[r * VGA_COLS + col] = VGA[(r + 1) * VGA_COLS + col];
                }
            }
            for (col = 0; col < VGA_COLS; col++)
            {
                VGA[23 * VGA_COLS + col] = (uint16_t) (' ' | ((uint16_t) VGA_ATTR(7, 0) << 8));
            }
            con_row = 23;
        }
    }
    vga_put(con_row, con_col, c, VGA_ATTR(7, 0));
    con_col++;
}

static void con_puts(const char *s)
{
    while (*s)
    {
        con_putc(*s++);
    }
}

static void con_put_u32(uint32_t value)
{
    char tmp[12];
    size_t pos = 0;
    char out[16];
    int i = 0;
    put_u32(tmp, sizeof(tmp), &pos, value);
    tmp[pos] = '\0';
    while (tmp[i])
    {
        out[i] = tmp[i];
        i++;
    }
    out[i] = '\0';
    con_puts(out);
}

static void con_prompt(void)
{
    int i;
    for (i = 0; i < VGA_COLS; i++)
    {
        vga_put(24, i, ' ', VGA_ATTR(7, 0));
    }
    vga_puts(24, 0, "freertos> ", VGA_ATTR(10, 0));
    vga_puts(24, 10, g_cmd, VGA_ATTR(15, 0));
}

static void con_clear_screen(void)
{
    vga_clear(VGA_ATTR(7, 0));
    con_row = 0;
    con_col = 0;
}

static void console_banner(void)
{
    con_puts("\n");
    con_puts("  ______            __  ______  ____  ____\n");
    con_puts(" |  ____|          / _||  ____||  _ \\|  _ \\\n");
    con_puts(" | |__ _ __ ___   | |_ | |__   | |_) | |_) |\n");
    con_puts(" |  __| '__/ _ \\  |  _||  __|  |  _ <|  __/\n");
    con_puts(" | |  | | |  __/  | |  | |____ | |_) | |\n");
    con_puts(" |_|  |_|  \\___|  |_|  |______||____/|_|\n");
    con_puts("\n");
    con_puts("   FreeRTOS " tskKERNEL_VERSION_NUMBER "  -  x86 port (i386, PIT tick 100 Hz)\n");
    con_puts("   PXE Studio network-booted payload  /  built " __DATE__ " " __TIME__ "\n");
    con_puts("\n");
    con_puts("Type 'help' for commands. Esc or 'exit' returns to the status screen.\n");
    con_puts("\n");
}

static void console_enter(void)
{
    g_console = 1;
    g_cmd_len = 0;
    g_cmd[0] = '\0';
    con_clear_screen();
    console_banner();
    con_prompt();
}

static void console_leave(void)
{
    g_console = 0;
    g_cmd_len = 0;
    g_cmd[0] = '\0';
    draw_status_screen();
}

/* --- console commands --------------------------------------------- */

static TaskStatus_t g_task_status[16];
static void *g_heap_blocks[24];
static uint32_t g_heap_sizes[24];
static TaskHandle_t g_load_task_handle;
static volatile uint32_t g_load_counter;

static void task_busy(void *arg)
{
    (void) arg;
    for (;;)
    {
        g_load_counter++;
    }
}

static const char *state_name(eTaskState st)
{
    switch (st)
    {
    case eRunning:   return "Running";
    case eReady:     return "Ready";
    case eBlocked:   return "Blocked";
    case eSuspended: return "Susp";
    case eDeleted:   return "Deleted";
    default:         return "Invalid";
    }
}

static void con_pad(const char *s, int width)
{
    int n = (int) strlen(s);
    int i = 0;
    while (i < width)
    {
        con_putc(i < n ? s[i] : ' ');
        i++;
    }
}

static int streq_ci(const char *a, const char *b);

static void cmd_tasks(void)
{
    UBaseType_t n = uxTaskGetSystemState(g_task_status, 16, NULL);
    UBaseType_t i;
    char num[16];
    size_t pos;

    con_puts("Name             State    Prio  StackFree\n");
    con_puts("---------------- -------- ----- ---------\n");
    for (i = 0; i < n; i++)
    {
        TaskStatus_t *t = &g_task_status[i];
        con_pad(t->pcTaskName ? t->pcTaskName : "?", 16);
        con_putc(' ');
        con_pad(state_name(t->eCurrentState), 8);
        con_putc(' ');
        pos = 0;
        put_u32(num, sizeof(num), &pos, (uint32_t) t->uxCurrentPriority);
        num[pos] = '\0';
        con_pad(num, 5);
        con_putc(' ');
        pos = 0;
        put_u32(num, sizeof(num), &pos, (uint32_t) t->usStackHighWaterMark * 4U);
        num[pos] = '\0';
        con_pad(num, 7);
        con_puts(" B\n");
    }
    con_puts("Tasks: ");
    con_put_u32((uint32_t) uxTaskGetNumberOfTasks());
    con_puts("  (stack free in bytes, calculated from high-water mark)\n");
}

static void cmd_mem(void)
{
    con_puts("Heap total : ");
    con_put_u32((uint32_t) configTOTAL_HEAP_SIZE);
    con_puts(" bytes\n");
    con_puts("Heap free  : ");
    con_put_u32((uint32_t) xPortGetFreeHeapSize());
    con_puts(" bytes\n");
    con_puts("Heap min   : ");
    con_put_u32((uint32_t) xPortGetMinimumEverFreeHeapSize());
    con_puts(" bytes (lowest ever)\n");
    con_puts("Tasks      : ");
    con_put_u32((uint32_t) uxTaskGetNumberOfTasks());
    con_puts("\n");
    con_puts("Scheduler  : ");
    con_puts(xTaskGetSchedulerState() == taskSCHEDULER_RUNNING ? "running" : "not running");
    con_puts("   Tick: ");
    con_put_u32((uint32_t) xTaskGetTickCount());
    con_puts("  (");
    con_put_u32((uint32_t) (xTaskGetTickCount() / configTICK_RATE_HZ));
    con_puts(" s)\n");
}

static void cmd_heap(void)
{
    int i, ok = 1, allocated = 0;
    uint32_t total = 0;
    size_t free_before = xPortGetFreeHeapSize();
    size_t free_after;

    for (i = 0; i < 24; i++)
    {
        uint32_t sz = 64U + (uint32_t) ((i * 37) % 400);
        uint8_t *p;
        uint32_t j;
        g_heap_sizes[i] = sz;
        g_heap_blocks[i] = pvPortMalloc(sz);
        if (g_heap_blocks[i] == NULL)
        {
            ok = 0;
            break;
        }
        allocated++;
        total += sz;
        p = (uint8_t *) g_heap_blocks[i];
        for (j = 0; j < sz; j++)
        {
            p[j] = (uint8_t) (0xA5U ^ (uint8_t) i);
        }
    }
    for (i = 0; i < allocated; i++)
    {
        const uint8_t *p = (const uint8_t *) g_heap_blocks[i];
        uint32_t j;
        for (j = 0; j < g_heap_sizes[i]; j++)
        {
            if (p[j] != (uint8_t) (0xA5U ^ (uint8_t) i))
            {
                ok = 0;
            }
        }
    }
    for (i = 0; i < allocated; i++)
    {
        vPortFree(g_heap_blocks[i]);
        g_heap_blocks[i] = NULL;
    }
    free_after = xPortGetFreeHeapSize();

    con_puts("Heap self-test: ");
    con_put_u32((uint32_t) allocated);
    con_puts(" blocks, ");
    con_put_u32(total);
    con_puts(" bytes allocated/verified/freed -> ");
    con_puts(ok ? "OK" : "FAIL");
    con_puts("\nFree before: ");
    con_put_u32((uint32_t) free_before);
    con_puts("  after: ");
    con_put_u32((uint32_t) free_after);
    con_puts((free_before == free_after) ? "  (no leak)\n" : "  (LEAK!)\n");
}

static void cmd_bench(void)
{
    const uint32_t size = 32768U;
    const uint32_t reps = 32U;
    uint8_t *buf = (uint8_t *) pvPortMalloc(size);
    uint32_t rep, i, crc = 0xFFFFFFFFU;
    TickType_t t0, ticks;

    if (buf == NULL)
    {
        con_puts("bench: out of heap\n");
        return;
    }
    t0 = xTaskGetTickCount();
    for (rep = 0; rep < reps; rep++)
    {
        for (i = 0; i < size; i++)
        {
            buf[i] = (uint8_t) (i + rep);
        }
        for (i = 0; i < size; i++)
        {
            crc ^= buf[i];
            crc = (crc >> 8) ^ (0xEDB88320U & (uint32_t) (-(int32_t) (crc & 1U)));
        }
    }
    ticks = xTaskGetTickCount() - t0;
    vPortFree(buf);
    con_puts("Benchmark: ");
    con_put_u32((size * reps) / 1024U);
    con_puts(" KiB fill + CRC32, checksum 0x");
    {
        /* hex output */
        int shift;
        static const char hex[] = "0123456789ABCDEF";
        for (shift = 28; shift >= 0; shift -= 4)
        {
            con_putc(hex[(crc >> shift) & 0xFU]);
        }
    }
    con_puts("\nElapsed: ");
    con_put_u32((uint32_t) ticks);
    con_puts(" tick(s) (10 ms each)\n");
}

static void cmd_load(const char *arg)
{
    while (*arg == ' ')
    {
        arg++;
    }
    if (streq_ci(arg, "on"))
    {
        if (g_load_task_handle != NULL)
        {
            con_puts("load task is already running\n");
            return;
        }
        g_load_counter = 0;
        if (xTaskCreate(task_busy, "busy", 256, NULL, 1, &g_load_task_handle) == pdPASS)
        {
            con_puts("load task started (priority 1 busy loop); see 'tasks'\n");
        }
        else
        {
            g_load_task_handle = NULL;
            con_puts("failed to create load task (out of heap?)\n");
        }
    }
    else if (streq_ci(arg, "off"))
    {
        if (g_load_task_handle == NULL)
        {
            con_puts("load task is not running\n");
            return;
        }
        vTaskDelete(g_load_task_handle);
        g_load_task_handle = NULL;
        con_puts("load task stopped and deleted\n");
    }
    else
    {
        con_puts("load: ");
        con_puts(g_load_task_handle != NULL ? "ON" : "OFF");
        con_puts("  counter=");
        con_put_u32(g_load_counter);
        con_puts("  usage: load on | load off\n");
    }
}

static int streq_ci(const char *a, const char *b)
{
    while (*a && *b)
    {
        char ca = *a;
        char cb = *b;
        if (ca >= 'A' && ca <= 'Z') ca = (char) (ca + 32);
        if (cb >= 'A' && cb <= 'Z') cb = (char) (cb + 32);
        if (ca != cb) return 0;
        a++;
        b++;
    }
    return *a == '\0' && *b == '\0';
}

static void cmd_uptime(void)
{
    TickType_t ticks = xTaskGetTickCount();
    con_puts("Uptime  : ");
    con_put_u32((uint32_t) (ticks / configTICK_RATE_HZ));
    con_puts(" s  (");
    con_put_u32((uint32_t) ticks);
    con_puts(" ticks)\nHeartbeats: ");
    con_put_u32(g_heartbeats);
    con_puts("   Frames: ");
    con_put_u32(g_frames);
    con_puts("   Load counter: ");
    con_put_u32(g_load_counter);
    con_puts("\n");
}

static void cmd_ver(void)
{
    con_puts("FreeRTOS kernel : " tskKERNEL_VERSION_NUMBER "\n");
    con_puts("Port            : 32-bit x86 (i386), flat protected mode, own GDT/IDT\n");
    con_puts("Tick            : PIT channel 0, 100 Hz\n");
    con_puts("Heap            : heap_4, " );
    con_put_u32((uint32_t) configTOTAL_HEAP_SIZE);
    con_puts(" bytes\n");
    con_puts("Payload         : PXE Studio rtos-x86.elf (multiboot)\n");
    con_puts("Build           : " __DATE__ " " __TIME__ "\n");
}

static void cmd_help(void)
{
    con_puts("Available commands:\n");
    con_puts("  help            this list\n");
    con_puts("  tasks           live task list: state, priority, stack high-water\n");
    con_puts("  mem             FreeRTOS heap and scheduler statistics\n");
    con_puts("  heap            allocate/verify/free heap blocks, leak check\n");
    con_puts("  bench           32 KiB x32 fill + CRC32 micro-benchmark\n");
    con_puts("  load on|off     create/delete a busy task at priority 1\n");
    con_puts("  uptime          ticks, seconds, heartbeat/frame counters\n");
    con_puts("  ver             kernel/port/build information\n");
    con_puts("  clear           clear the console\n");
    con_puts("  exit            back to the status screen (Esc also works)\n");
}

static void run_command(char *line)
{
    char *p = line;
    char *cmd = p;
    char *arg;
    char *q;
    size_t n;

    while (*p == ' ' || *p == '\t')
    {
        p++;
    }
    cmd = p;
    while (*p && *p != ' ' && *p != '\t')
    {
        if (*p >= 'A' && *p <= 'Z')
        {
            *p = (char) (*p + 32);
        }
        p++;
    }
    if (*p)
    {
        *p++ = '\0';
    }
    while (*p == ' ' || *p == '\t')
    {
        p++;
    }
    arg = p;
    /* strip trailing whitespace */
    n = strlen(arg);
    q = arg + n;
    while (q > arg && (q[-1] == ' ' || q[-1] == '\t'))
    {
        *--q = '\0';
    }

    if (cmd[0] == '\0')
    {
        return;
    }
    if (strcmp(cmd, "help") == 0 || strcmp(cmd, "?") == 0)
    {
        cmd_help();
    }
    else if (strcmp(cmd, "tasks") == 0 || strcmp(cmd, "ps") == 0 || strcmp(cmd, "top") == 0)
    {
        cmd_tasks();
    }
    else if (strcmp(cmd, "mem") == 0 || strcmp(cmd, "free") == 0)
    {
        cmd_mem();
    }
    else if (strcmp(cmd, "heap") == 0 || strcmp(cmd, "selftest") == 0)
    {
        cmd_heap();
    }
    else if (strcmp(cmd, "bench") == 0)
    {
        cmd_bench();
    }
    else if (strcmp(cmd, "load") == 0)
    {
        cmd_load(arg);
    }
    else if (strcmp(cmd, "uptime") == 0)
    {
        cmd_uptime();
    }
    else if (strcmp(cmd, "ver") == 0 || strcmp(cmd, "version") == 0)
    {
        cmd_ver();
    }
    else if (strcmp(cmd, "clear") == 0 || strcmp(cmd, "cls") == 0)
    {
        con_clear_screen();
        console_banner();
    }
    else if (strcmp(cmd, "exit") == 0 || strcmp(cmd, "quit") == 0)
    {
        console_leave();
        return;
    }
    else
    {
        con_puts("Unknown command '");
        con_puts(cmd);
        con_puts("'. Type 'help'.\n");
    }
}

/* --- keyboard / serial input -------------------------------------- */

static int kbd_shift;
static int kbd_e0;

static char scancode_to_char(uint8_t sc, int shift)
{
    char c = 0;
    switch (sc)
    {
    case 0x02: c = shift ? '!' : '1'; break;
    case 0x03: c = shift ? '@' : '2'; break;
    case 0x04: c = shift ? '#' : '3'; break;
    case 0x05: c = shift ? '$' : '4'; break;
    case 0x06: c = shift ? '%' : '5'; break;
    case 0x07: c = shift ? '^' : '6'; break;
    case 0x08: c = shift ? '&' : '7'; break;
    case 0x09: c = shift ? '*' : '8'; break;
    case 0x0A: c = shift ? '(' : '9'; break;
    case 0x0B: c = shift ? ')' : '0'; break;
    case 0x0C: c = shift ? '_' : '-'; break;
    case 0x0D: c = shift ? '+' : '='; break;
    case 0x10: c = 'q'; break;
    case 0x11: c = 'w'; break;
    case 0x12: c = 'e'; break;
    case 0x13: c = 'r'; break;
    case 0x14: c = 't'; break;
    case 0x15: c = 'y'; break;
    case 0x16: c = 'u'; break;
    case 0x17: c = 'i'; break;
    case 0x18: c = 'o'; break;
    case 0x19: c = 'p'; break;
    case 0x1A: c = shift ? '{' : '['; break;
    case 0x1B: c = shift ? '}' : ']'; break;
    case 0x1E: c = 'a'; break;
    case 0x1F: c = 's'; break;
    case 0x20: c = 'd'; break;
    case 0x21: c = 'f'; break;
    case 0x22: c = 'g'; break;
    case 0x23: c = 'h'; break;
    case 0x24: c = 'j'; break;
    case 0x25: c = 'k'; break;
    case 0x26: c = 'l'; break;
    case 0x27: c = shift ? ':' : ';'; break;
    case 0x28: c = shift ? '"' : '\''; break;
    case 0x29: c = shift ? '~' : '`'; break;
    case 0x2B: c = shift ? '|' : '\\'; break;
    case 0x2C: c = 'z'; break;
    case 0x2D: c = 'x'; break;
    case 0x2E: c = 'c'; break;
    case 0x2F: c = 'v'; break;
    case 0x30: c = 'b'; break;
    case 0x31: c = 'n'; break;
    case 0x32: c = 'm'; break;
    case 0x33: c = shift ? '<' : ','; break;
    case 0x34: c = shift ? '>' : '.'; break;
    case 0x35: c = shift ? '?' : '/'; break;
    case 0x39: c = ' '; break;
    default: break;
    }
    if (shift && c >= 'a' && c <= 'z')
    {
        c = (char) (c - 32);
    }
    return c;
}

/* Returns a character, 0x1B for Esc, '\n' for Enter, '\b' for Backspace,
 * or -1 when no key is pending. */
static int kbd_poll(void)
{
    uint8_t sc;
    char c;

    if (!(inb(0x64) & 0x01))
    {
        return -1;
    }
    sc = inb(0x60);
    if (kbd_e0)
    {
        kbd_e0 = 0;
        return -1;
    }
    if (sc == 0xE0)
    {
        kbd_e0 = 1;
        return -1;
    }
    if (sc & 0x80)
    {
        uint8_t make = sc & 0x7F;
        if (make == 0x2A || make == 0x36)
        {
            kbd_shift = 0;
        }
        return -1;
    }
    if (sc == 0x2A || sc == 0x36)
    {
        kbd_shift = 1;
        return -1;
    }
    if (sc == 0x01)
    {
        return 0x1B;
    }
    if (sc == 0x1C)
    {
        return '\n';
    }
    if (sc == 0x0E)
    {
        return '\b';
    }
    c = scancode_to_char(sc, kbd_shift);
    return c ? (int) (unsigned char) c : -1;
}

static int serial_poll(void)
{
    if (inb(0x3F8 + 5) & 0x01)
    {
        uint8_t c = inb(0x3F8);
        if (c == '\r')
        {
            return '\n';
        }
        if (c == 0x7F)
        {
            return '\b';
        }
        return (int) c;
    }
    return -1;
}

static void task_console(void *arg)
{
    (void) arg;
    for (;;)
    {
        int c = kbd_poll();
        if (c < 0)
        {
            c = serial_poll();
        }
        if (c >= 0)
        {
            if (!g_console)
            {
                if (c == 'c' || c == 'C')
                {
                    console_enter();
                }
            }
            else if (c == 0x1B)
            {
                console_leave();
            }
            else if (c == '\n')
            {
                con_putc('\n');
                g_cmd[g_cmd_len] = '\0';
                if (g_cmd_len > 0)
                {
                    run_command(g_cmd);
                }
                g_cmd_len = 0;
                g_cmd[0] = '\0';
                if (g_console)
                {
                    con_prompt();
                }
            }
            else if (c == '\b')
            {
                if (g_cmd_len > 0)
                {
                    g_cmd_len--;
                    g_cmd[g_cmd_len] = '\0';
                    con_prompt();
                }
            }
            else if (c >= 32 && c < 127 && g_cmd_len < (int) sizeof(g_cmd) - 1)
            {
                g_cmd[g_cmd_len++] = (char) c;
                g_cmd[g_cmd_len] = '\0';
                con_prompt();
            }
        }
        vTaskDelay(pdMS_TO_TICKS(20));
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
        if (g_console)
        {
            vTaskDelay(pdMS_TO_TICKS(50));
            continue;
        }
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
        if (g_console)
        {
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        pos = 0;
        append_str(line, sizeof(line), &pos, "Uptime: ");
        put_u32(line, sizeof(line), &pos, (uint32_t) (xTaskGetTickCount() / configTICK_RATE_HZ));
        append_str(line, sizeof(line), &pos, " s   Tasks: ");
        put_u32(line, sizeof(line), &pos, (uint32_t) uxTaskGetNumberOfTasks());
        append_str(line, sizeof(line), &pos, "   Tick: 100 Hz   Heap free: ");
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
    draw_status_screen();

    serial_puts("\n[rtos-x86] PXE Studio FreeRTOS x86 payload\n");
    serial_puts("[rtos-x86] multiboot magic ");
    serial_puts(magic == 0x2BADB002U ? "OK" : "BAD");
    serial_puts(", FreeRTOS " tskKERNEL_VERSION_NUMBER "\n");
    serial_puts("[rtos-x86] press C for the FreeRTOS console, Esc to return\n");

    xTaskCreate(task_heartbeat, "heartbeat", 512, NULL, 2, NULL);
    xTaskCreate(task_ball, "ball", 512, NULL, 1, NULL);
    xTaskCreate(task_clock, "clock", 512, NULL, 1, NULL);
    xTaskCreate(task_console, "console", 1024, NULL, 2, NULL);

    vTaskStartScheduler();

    serial_puts("[rtos-x86] scheduler returned unexpectedly\n");
    vga_puts(23, 2, "Scheduler failed to start", VGA_ATTR(15, 4));
    for (;;)
    {
        __asm__ volatile ("cli; hlt");
    }
}
