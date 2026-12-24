/* Intel 82540EM (e1000) NIC driver for the bare-metal x86 FreeRTOS port.
 *
 * QEMU's ``pc`` machine (used by the PXE Studio RTOS demo client and the
 * main PXE menu sandbox) exposes an e1000 NIC.  The driver polls its MMIO
 * descriptor rings from a small FreeRTOS task and plugs into FreeRTOS+TCP
 * through the standard NetworkInterface_t hooks.
 */

#include "FreeRTOS.h"
#include "task.h"
#include "FreeRTOS_IP.h"
#include "FreeRTOS_IP_Private.h"
#include "NetworkInterface.h"
#include "NetworkBufferManagement.h"

#include <stdint.h>

#define PCI_CONFIG_ADDR   0xCF8
#define PCI_CONFIG_DATA   0xCFC

#define E1000_REG_CTRL    0x0000
#define E1000_REG_STATUS  0x0008
#define E1000_REG_EECD    0x0010
#define E1000_REG_ICR     0x00C0
#define E1000_REG_IMS     0x00D0
#define E1000_REG_IMC     0x00D8
#define E1000_REG_RCTL    0x0100
#define E1000_REG_TCTL    0x0400
#define E1000_REG_TIPG    0x0410
#define E1000_REG_RDBAL   0x2800
#define E1000_REG_RDBAH   0x2804
#define E1000_REG_RDLEN   0x2808
#define E1000_REG_RDH     0x2810
#define E1000_REG_RDT     0x2818
#define E1000_REG_TDBAL   0x3800
#define E1000_REG_TDBAH   0x3804
#define E1000_REG_TDLEN   0x3808
#define E1000_REG_TDH     0x3810
#define E1000_REG_TDT     0x3818
#define E1000_REG_RAL0    0x5400
#define E1000_REG_RAH0    0x5404
#define E1000_REG_MTA     0x5200

#define E1000_CTRL_RST    (1U << 26)
#define E1000_CTRL_SLU    (1U << 6)
#define E1000_STATUS_LU   (1U << 1)

#define E1000_RCTL_EN     (1U << 1)
#define E1000_RCTL_SBP    (1U << 2)
#define E1000_RCTL_UPE    (1U << 3)
#define E1000_RCTL_MPE    (1U << 4)
#define E1000_RCTL_LPE    (1U << 5)
#define E1000_RCTL_BAM    (1U << 15)
#define E1000_RCTL_SECRC  (1U << 26)

#define E1000_TCTL_EN     (1U << 1)
#define E1000_TCTL_PSP    (1U << 3)
#define E1000_TCTL_CT     (0x10U << 4)
#define E1000_TCTL_COLD   (0x40U << 12)

#define E1000_TXD_CMD_EOP (1U << 0)
#define E1000_TXD_CMD_IFCS (1U << 1)
#define E1000_TXD_CMD_RS  (1U << 3)
#define E1000_TXD_STAT_DD (1U << 0)

#define RX_COUNT          8
#define TX_COUNT          8
#define RX_BUF_SIZE       2048
#define TX_BUF_SIZE       2048

typedef struct __attribute__((packed))
{
    uint64_t addr;
    uint16_t length;
    uint16_t checksum;
    uint8_t status;
    uint8_t errors;
    uint16_t special;
} e1000_desc_t;

static volatile uint32_t *s_mmio;
static BaseType_t s_present;
static uint8_t s_mac[6];
static uint32_t s_rx_cur;
static uint32_t s_tx_cur;
static volatile uint32_t s_rx_packets;
static volatile uint32_t s_tx_packets;
static volatile uint32_t s_rx_dropped;
static TaskHandle_t s_rx_task;
static NetworkInterface_t *s_iface;
static NetworkEndPoint_t *s_ep;

static volatile e1000_desc_t s_rx_ring[RX_COUNT] __attribute__((aligned(16)));
static volatile e1000_desc_t s_tx_ring[TX_COUNT] __attribute__((aligned(16)));
static uint8_t s_rx_buf[RX_COUNT][RX_BUF_SIZE] __attribute__((aligned(16)));
static uint8_t s_tx_buf[TX_COUNT][TX_BUF_SIZE] __attribute__((aligned(16)));

static inline void outl(uint16_t port, uint32_t value)
{
    __asm__ volatile ("outl %0, %1" : : "a"(value), "Nd"(port));
}

static inline uint32_t inl(uint16_t port)
{
    uint32_t value;
    __asm__ volatile ("inl %1, %0" : "=a"(value) : "Nd"(port));
    return value;
}

static uint32_t pci_read32(uint8_t bus, uint8_t dev, uint8_t fn, uint8_t off)
{
    uint32_t addr = 0x80000000U | ((uint32_t) bus << 16) |
                    ((uint32_t) dev << 11) | ((uint32_t) fn << 8) |
                    (uint32_t) (off & 0xFCU);
    outl(PCI_CONFIG_ADDR, addr);
    return inl(PCI_CONFIG_DATA);
}

static void pci_write32(uint8_t bus, uint8_t dev, uint8_t fn, uint8_t off, uint32_t val)
{
    uint32_t addr = 0x80000000U | ((uint32_t) bus << 16) |
                    ((uint32_t) dev << 11) | ((uint32_t) fn << 8) |
                    (uint32_t) (off & 0xFCU);
    outl(PCI_CONFIG_ADDR, addr);
    outl(PCI_CONFIG_DATA, val);
}

static inline uint32_t e1000_read(uint32_t reg)
{
    return s_mmio[reg / 4U];
}

static inline void e1000_write(uint32_t reg, uint32_t value)
{
    s_mmio[reg / 4U] = value;
}

static void e1000_busy_delay(uint32_t loops)
{
    while (loops--)
    {
        __asm__ volatile ("nop");
    }
}

static BaseType_t e1000_reset_and_config(void)
{
    int i;

    e1000_write(E1000_REG_IMC, 0xFFFFFFFFU);
    (void) e1000_read(E1000_REG_ICR);
    e1000_write(E1000_REG_CTRL, e1000_read(E1000_REG_CTRL) | E1000_CTRL_RST);
    e1000_busy_delay(2000000U);

    e1000_write(E1000_REG_IMC, 0xFFFFFFFFU);
    (void) e1000_read(E1000_REG_ICR);

    for (i = 0; i < 128; i++)
    {
        e1000_write(E1000_REG_MTA + (uint32_t) i * 4U, 0U);
    }

    /* Program the MAC address. */
    e1000_write(E1000_REG_RAL0,
                (uint32_t) s_mac[0] | ((uint32_t) s_mac[1] << 8) |
                ((uint32_t) s_mac[2] << 16) | ((uint32_t) s_mac[3] << 24));
    e1000_write(E1000_REG_RAH0,
                (uint32_t) s_mac[4] | ((uint32_t) s_mac[5] << 8) | (1U << 31));

    for (i = 0; i < RX_COUNT; i++)
    {
        s_rx_ring[i].addr = (uint32_t) (uintptr_t) s_rx_buf[i];
        s_rx_ring[i].length = 0;
        s_rx_ring[i].checksum = 0;
        s_rx_ring[i].status = 0;
        s_rx_ring[i].errors = 0;
        s_rx_ring[i].special = 0;
    }
    for (i = 0; i < TX_COUNT; i++)
    {
        s_tx_ring[i].addr = (uint32_t) (uintptr_t) s_tx_buf[i];
        s_tx_ring[i].length = 0;
        s_tx_ring[i].checksum = 0;
        s_tx_ring[i].status = 0;
        s_tx_ring[i].errors = 0;
        s_tx_ring[i].special = 0;
    }

    e1000_write(E1000_REG_RDBAL, (uint32_t) (uintptr_t) s_rx_ring);
    e1000_write(E1000_REG_RDBAH, 0);
    e1000_write(E1000_REG_RDLEN, sizeof(s_rx_ring));
    e1000_write(E1000_REG_RDH, 0);
    e1000_write(E1000_REG_RDT, RX_COUNT - 1);

    e1000_write(E1000_REG_TDBAL, (uint32_t) (uintptr_t) s_tx_ring);
    e1000_write(E1000_REG_TDBAH, 0);
    e1000_write(E1000_REG_TDLEN, sizeof(s_tx_ring));
    e1000_write(E1000_REG_TDH, 0);
    e1000_write(E1000_REG_TDT, 0);

    e1000_write(E1000_REG_RCTL,
                E1000_RCTL_EN | E1000_RCTL_SBP | E1000_RCTL_UPE |
                E1000_RCTL_MPE | E1000_RCTL_LPE | E1000_RCTL_BAM |
                E1000_RCTL_SECRC);
    e1000_write(E1000_REG_TCTL,
                E1000_TCTL_EN | E1000_TCTL_PSP | E1000_TCTL_CT | E1000_TCTL_COLD);
    e1000_write(E1000_REG_TIPG, 0x0060200AU);
    e1000_write(E1000_REG_CTRL, e1000_read(E1000_REG_CTRL) | E1000_CTRL_SLU);

    e1000_busy_delay(100000U);
    return pdPASS;
}

/* Find the e1000 NIC, reset it and return its MAC address.  Called once from
 * kernel_main() before the scheduler starts. */
BaseType_t xE1000Probe(uint8_t mac[6])
{
    uint8_t bus, dev;

    s_present = pdFALSE;
    for (bus = 0; bus < 8 && !s_present; bus++)
    {
        for (dev = 0; dev < 32; dev++)
        {
            uint32_t id = pci_read32(bus, dev, 0, 0);
            uint16_t vendor = (uint16_t) (id & 0xFFFFU);
            uint16_t device = (uint16_t) (id >> 16);
            uint32_t bar0;
            uint32_t cmd;

            if (vendor != 0x8086U)
            {
                continue;
            }
            if (device != 0x100EU && device != 0x100FU &&
                device != 0x1004U && device != 0x10D3U)
            {
                continue;
            }
            bar0 = pci_read32(bus, dev, 0, 0x10);
            if ((bar0 & 1U) != 0U)
            {
                continue;
            }
            bar0 &= ~0x0FU;
            if (bar0 == 0U)
            {
                continue;
            }
            cmd = pci_read32(bus, dev, 0, 0x04);
            pci_write32(bus, dev, 0, 0x04, cmd | 0x06U);
            s_mmio = (volatile uint32_t *) (uintptr_t) bar0;
            s_present = pdTRUE;
            break;
        }
    }
    if (!s_present)
    {
        return pdFAIL;
    }

    /* Reset first, then read the factory MAC out of RAL0/RAH0. */
    e1000_write(E1000_REG_CTRL, e1000_read(E1000_REG_CTRL) | E1000_CTRL_RST);
    e1000_busy_delay(2000000U);
    {
        uint32_t lo = e1000_read(E1000_REG_RAL0);
        uint32_t hi = e1000_read(E1000_REG_RAH0);
        mac[0] = (uint8_t) (lo & 0xFFU);
        mac[1] = (uint8_t) ((lo >> 8) & 0xFFU);
        mac[2] = (uint8_t) ((lo >> 16) & 0xFFU);
        mac[3] = (uint8_t) ((lo >> 24) & 0xFFU);
        mac[4] = (uint8_t) (hi & 0xFFU);
        mac[5] = (uint8_t) ((hi >> 8) & 0xFFU);
    }
    if ((mac[0] | mac[1] | mac[2] | mac[3] | mac[4] | mac[5]) == 0U ||
        (mac[0] & 1U) != 0U)
    {
        mac[0] = 0x02; mac[1] = 0x50; mac[2] = 0x58;
        mac[3] = 0x52; mac[4] = 0x54; mac[5] = 0x58;
    }
    s_rx_cur = 0;
    s_tx_cur = 0;
    return pdPASS;
}

static void e1000_rx_poll(void)
{
    NetworkInterface_t *pxInterface = s_iface;

    int budget;

    for (budget = 0; budget < 16; budget++)
    {
        volatile e1000_desc_t *d = &s_rx_ring[s_rx_cur];
        uint16_t len;
        NetworkBufferDescriptor_t *pxBuffer;
        IPStackEvent_t xRxEvent;

        if ((d->status & 1U) == 0U)
        {
            break;
        }
        len = d->length;
        if (len > RX_BUF_SIZE)
        {
            len = RX_BUF_SIZE;
        }
        if (len > 0 && (d->errors & 0x3FU) == 0U)
        {
            pxBuffer = pxGetNetworkBufferWithDescriptor((size_t) len, 0);
            if (pxBuffer != NULL)
            {
                memcpy(pxBuffer->pucEthernetBuffer, s_rx_buf[s_rx_cur], len);
                pxBuffer->xDataLength = len;
                pxBuffer->pxInterface = pxInterface;
                pxBuffer->pxEndPoint = s_ep;
                if (pxBuffer->pxEndPoint == NULL)
                {
                    pxBuffer->pxEndPoint = FreeRTOS_FirstEndPoint(pxInterface);
                }
                xRxEvent.eEventType = eNetworkRxEvent;
                xRxEvent.pvData = (void *) pxBuffer;
                if (xSendEventStructToIPTask(&xRxEvent, 0) == pdFAIL)
                {
                    vReleaseNetworkBufferAndDescriptor(pxBuffer);
                    s_rx_dropped++;
                }
                else
                {
                    s_rx_packets++;
                }
            }
            else
            {
                s_rx_dropped++;
            }
        }
        d->status = 0;
        d->length = 0;
        /* Hand this descriptor back to the NIC; it becomes the new tail. */
        e1000_write(E1000_REG_RDT, s_rx_cur);
        s_rx_cur = (s_rx_cur + 1U) % RX_COUNT;
    }
}

static void e1000_rx_task(void *arg)
{
    (void) arg;
    for (;;)
    {
        e1000_rx_poll();
        vTaskDelay(1);
    }
}

static BaseType_t xE1000InterfaceInitialise(NetworkInterface_t *pxInterface)
{
    if (!s_present)
    {
        return pdFAIL;
    }
    s_iface = pxInterface;
    s_ep = FreeRTOS_FirstEndPoint(pxInterface);
    if (e1000_reset_and_config() != pdPASS)
    {
        return pdFAIL;
    }
    if (s_rx_task == NULL)
    {
        if (xTaskCreate(e1000_rx_task, "e1000rx", configMINIMAL_STACK_SIZE,
                        NULL, configMAX_PRIORITIES - 3, &s_rx_task) != pdPASS)
        {
            return pdFAIL;
        }
    }
    return pdPASS;
}

static BaseType_t xE1000InterfaceOutput(NetworkInterface_t *pxInterface,
                                        NetworkBufferDescriptor_t *const pxNetworkBuffer,
                                        BaseType_t xReleaseAfterSend)
{
    uint32_t idx;
    uint32_t len;
    volatile e1000_desc_t *d;
    uint32_t spin;
    BaseType_t result = pdFAIL;

    (void) pxInterface;
    len = (uint32_t) pxNetworkBuffer->xDataLength;
    if (!s_present || len == 0U || len > TX_BUF_SIZE)
    {
        if (xReleaseAfterSend == pdTRUE)
        {
            vReleaseNetworkBufferAndDescriptor(pxNetworkBuffer);
        }
        return pdFAIL;
    }

    taskENTER_CRITICAL();
    idx = s_tx_cur;
    d = &s_tx_ring[idx];
    memcpy(s_tx_buf[idx], pxNetworkBuffer->pucEthernetBuffer, len);
    d->length = (uint16_t) len;
    d->checksum = 0;
    d->status = 0;
    d->errors = 0;
    d->special = 0;
    d->addr = (uint32_t) (uintptr_t) s_tx_buf[idx];
    __asm__ volatile ("mfence" ::: "memory");
    d->status = 0;
    /* cmd is the 8th byte of the 16-byte legacy TX descriptor. */
    ((volatile uint8_t *) d)[11] = (uint8_t) (E1000_TXD_CMD_EOP | E1000_TXD_CMD_IFCS | E1000_TXD_CMD_RS);
    s_tx_cur = (idx + 1U) % TX_COUNT;
    e1000_write(E1000_REG_TDT, s_tx_cur);

    for (spin = 0; spin < 1000000U; spin++)
    {
        if ((d->status & E1000_TXD_STAT_DD) != 0U)
        {
            result = pdPASS;
            s_tx_packets++;
            break;
        }
        if ((spin & 0xFFFFFU) == 0U) { __asm__ volatile ("pause"); }
    }
    taskEXIT_CRITICAL();

    if (xReleaseAfterSend == pdTRUE)
    {
        vReleaseNetworkBufferAndDescriptor(pxNetworkBuffer);
    }
    return result;
}

static BaseType_t xE1000PhyLinkStatus(NetworkInterface_t *pxInterface)
{
    (void) pxInterface;
    if (!s_present)
    {
        return pdFALSE;
    }
    return (e1000_read(E1000_REG_STATUS) & E1000_STATUS_LU) ? pdTRUE : pdFALSE;
}

void vE1000GetStats(uint32_t *rx, uint32_t *tx, uint32_t *dropped, uint32_t *link)
{
    if (rx) *rx = s_rx_packets;
    if (tx) *tx = s_tx_packets;
    if (dropped) *dropped = s_rx_dropped;
    if (link) *link = (s_present && (e1000_read(E1000_REG_STATUS) & E1000_STATUS_LU)) ? 1U : 0U;
}

#if ( ipconfigIPv4_BACKWARD_COMPATIBLE != 0 )
NetworkInterface_t *pxFillInterfaceDescriptor(BaseType_t xEMACIndex,
                                              NetworkInterface_t *pxInterface)
{
    static char pcName[8] = "e1000";

    (void) xEMACIndex;
    memset(pxInterface, 0, sizeof(*pxInterface));
    pxInterface->pcName = pcName;
    pxInterface->pvArgument = (void *) 0;
    pxInterface->pfInitialise = xE1000InterfaceInitialise;
    pxInterface->pfOutput = xE1000InterfaceOutput;
    pxInterface->pfGetPhyLinkStatus = xE1000PhyLinkStatus;
    FreeRTOS_AddNetworkInterface(pxInterface);
    return pxInterface;
}
#endif
