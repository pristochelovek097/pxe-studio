/* PXE Studio RTOS demo payload for UEFI (PE32+ EFI application).
 *
 * Legacy BIOS boots rtos-demo.elf (32-bit multiboot).  UEFI iPXE cannot run a
 * 32-bit multiboot ELF, so for OVMF we serve this tiny EFI application over
 * HTTP instead: OVMF -> ipxe.efi -> HTTP -> rtos-demo.efi.
 *
 * It uses only the UEFI Simple Text Output protocol (ConOut), so it needs no
 * libc, no GOP setup and no boot services other than what OVMF provides.
 */

#include <stdint.h>
#include <stddef.h>

typedef uint64_t UINTN;
typedef uint64_t EFI_STATUS;
typedef uint16_t CHAR16;
typedef void *EFI_HANDLE;

typedef struct
{
    uint64_t Signature;
    uint32_t Revision;
    uint32_t HeaderSize;
    uint32_t CRC32;
    uint32_t Reserved;
} EFI_TABLE_HEADER;

typedef struct _EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL;

struct _EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL
{
    EFI_STATUS (*Reset)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, uint8_t ExtendedVerification);
    EFI_STATUS (*OutputString)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, CHAR16 *String);
    EFI_STATUS (*TestString)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, CHAR16 *String);
    EFI_STATUS (*QueryMode)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Mode,
                            UINTN *Columns, UINTN *Rows);
    EFI_STATUS (*SetMode)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Mode);
    EFI_STATUS (*SetAttribute)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Attribute);
    EFI_STATUS (*ClearScreen)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This);
    EFI_STATUS (*SetCursorPosition)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Column, UINTN Row);
    EFI_STATUS (*EnableCursor)(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, uint8_t Visible);
};

typedef struct
{
    EFI_TABLE_HEADER Hdr;
    CHAR16 *FirmwareVendor;
    uint32_t FirmwareRevision;
    EFI_HANDLE ConsoleInHandle;
    void *ConIn;
    EFI_HANDLE ConsoleOutHandle;
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *ConOut;
    EFI_HANDLE StandardErrorHandle;
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *StdErr;
    void *RuntimeServices;
    void *BootServices;
} EFI_SYSTEM_TABLE;

/* UEFI text attributes: foreground in low nibble, background in high nibble. */
#define ATTR_WHITE_ON_BLUE  0x17U
#define ATTR_YELLOW_ON_BLUE 0x1EU
#define ATTR_CYAN_ON_BLUE   0x1BU
#define ATTR_GREEN_ON_BLUE  0x1AU
#define ATTR_GRAY_ON_BLUE   0x19U
#define ATTR_BLACK_ON_GRAY  0x70U

static EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *g_out;

static void out_set_color(UINTN attr)
{
    g_out->SetAttribute(g_out, attr);
}

static void out_at(UINTN col, UINTN row, const char *s, UINTN attr)
{
    CHAR16 buf[200];
    size_t i = 0;

    while (s[i] != '\0' && i < sizeof(buf) / sizeof(buf[0]) - 1)
    {
        buf[i] = (CHAR16) (unsigned char) s[i];
        i++;
    }
    buf[i] = 0;
    g_out->SetAttribute(g_out, attr);
    g_out->SetCursorPosition(g_out, col, row);
    g_out->OutputString(g_out, buf);
}

static size_t slen(const char *s)
{
    size_t n = 0;
    while (s[n] != '\0')
    {
        n++;
    }
    return n;
}

static void out_center(UINTN cols, UINTN row, const char *s, UINTN attr)
{
    size_t n = slen(s);
    UINTN col = (cols > n) ? (cols - (UINTN) n) / 2 : 0;
    out_at(col, row, s, attr);
}

static uint64_t rdtsc(void)
{
    uint32_t lo, hi;
    __asm__ volatile ("rdtsc" : "=a"(lo), "=d"(hi));
    return ((uint64_t) hi << 32) | lo;
}

static void delay_cycles(uint64_t cycles)
{
    uint64_t end = rdtsc() + cycles;

    while (rdtsc() < end)
    {
        __asm__ volatile ("pause");
    }
}

static void put_uint(char *dst, size_t cap, size_t *pos, uint64_t value)
{
    char tmp[24];
    int n = 0;

    if (value == 0)
    {
        tmp[n++] = '0';
    }
    while (value > 0 && n < (int) sizeof(tmp))
    {
        tmp[n++] = (char) ('0' + (value % 10));
        value /= 10;
    }
    while (n > 0 && *pos + 1 < cap)
    {
        dst[(*pos)++] = tmp[--n];
    }
}

static void append_str(char *dst, size_t cap, size_t *pos, const char *s)
{
    while (*s != '\0' && *pos + 1 < cap)
    {
        dst[(*pos)++] = *s++;
    }
}

EFI_STATUS efi_main(EFI_HANDLE image_handle, EFI_SYSTEM_TABLE *system_table)
{
    UINTN cols = 80, rows = 25;
    UINTN i, row;
    const char *lines[ ] =
    {
        "Server   : FreeRTOS PXE server @ 192.168.50.1 (ARM Cortex-M3)",
        "Services : DHCP/67  ->  TFTP/69  ->  HTTP/80",
        "Chain    : OVMF -> iPXE (ipxe.efi) -> HTTP -> rtos-demo.efi",
        "Loader   : UEFI application (PE32+), Simple Text Output console",
        "Firmware : UEFI via OVMF, iPXE script pxe-rtos.ipxe over TFTP",
        "Payloads : rtos-demo.elf (BIOS multiboot) / rtos-demo.efi (UEFI)",
    };
    static const char spin[] = "|/-\\";
    char status[120];
    size_t pos;
    uint32_t frame = 0;
    int bar_pos = 2, bar_dir = 1;

    ( void ) image_handle;
    g_out = system_table->ConOut;
    if (g_out == NULL)
    {
        return 1;
    }
    g_out->QueryMode(g_out, 0, &cols, &rows);
    if (cols < 60)
    {
        cols = 80;
    }
    if (rows < 24)
    {
        rows = 25;
    }
    g_out->EnableCursor(g_out, 0);
    out_set_color(ATTR_WHITE_ON_BLUE);
    g_out->ClearScreen(g_out);

    out_center(cols, 1, "P X E   S T U D I O   R T O S   ( U E F I )", ATTR_YELLOW_ON_BLUE);
    out_center(cols, 2, "network boot demo payload for UEFI clients", ATTR_CYAN_ON_BLUE);

    for (row = 0; row < 6; row++)
    {
        out_at(4, 4 + row, lines[row], ATTR_WHITE_ON_BLUE);
    }

    out_at(4, 11, "Legacy BIOS clients boot rtos-demo.elf (32-bit multiboot);", ATTR_GRAY_ON_BLUE);
    out_at(4, 12, "UEFI clients boot this PE32+ EFI application over HTTP.", ATTR_GRAY_ON_BLUE);

    for (i = 2; i < cols - 2; i++)
    {
        out_at(i, 14, " ", ATTR_BLACK_ON_GRAY);
    }
    out_at(4, 16, "STATUS: RUNNING (booted over the network, image in memory)", ATTR_GREEN_ON_BLUE);

    for ( ; ; )
    {
        /* Moving '@' on the grey bar. */
        for (i = 2; i < cols - 2; i++)
        {
            out_at(i, 14, " ", ATTR_BLACK_ON_GRAY);
        }
        bar_pos += bar_dir;
        if (bar_pos >= (int) cols - 4)
        {
            bar_dir = -1;
        }
        if (bar_pos <= 2)
        {
            bar_dir = 1;
        }
        out_at((UINTN) bar_pos, 14, "@", ATTR_BLACK_ON_GRAY);

        pos = 0;
        append_str(status, sizeof(status), &pos, "FRAME ");
        put_uint(status, sizeof(status), &pos, frame);
        append_str(status, sizeof(status), &pos, "  ");
        status[pos++] = spin[frame & 3U];
        status[pos] = '\0';
        out_at(4, 18, status, ATTR_CYAN_ON_BLUE);
        frame++;
        delay_cycles(180000000ULL);
    }
}
