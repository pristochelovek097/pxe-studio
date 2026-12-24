/* FreeRTOS+TCP configuration for the bare-metal 32-bit x86 payload. */

#ifndef FREERTOS_IP_CONFIG_H
#define FREERTOS_IP_CONFIG_H

extern void vLoggingPrintf( const char * pcFormatString, ... );

/* Use the classic IPv4 single-endpoint API (FreeRTOS_IPInit). */
#define ipconfigIPv4_BACKWARD_COMPATIBLE             1

#define ipconfigHAS_DEBUG_PRINTF    0
#define ipconfigHAS_PRINTF          0

/* The x86 port is little-endian. */
#define ipconfigBYTE_ORDER                          pdFREERTOS_LITTLE_ENDIAN

/* The e1000 driver does not offload checksums; let the stack compute them. */
#define ipconfigDRIVER_INCLUDED_RX_IP_CHECKSUM      0
#define ipconfigDRIVER_INCLUDED_TX_IP_CHECKSUM      0

#define ipconfigSOCK_DEFAULT_RECEIVE_BLOCK_TIME     ( 5000 )
#define ipconfigSOCK_DEFAULT_SEND_BLOCK_TIME        ( 5000 )

#define ipconfigUSE_IPv4                             1
#define ipconfigUSE_IPv6                             0
#define ipconfigUSE_DHCPv6                           0

#define ipconfigUSE_LLMNR                           0
#define ipconfigUSE_NBNS                            0
#define ipconfigUSE_DNS                             0
#define ipconfigUSE_DNS_CACHE                       0

#define ipconfigIP_TASK_PRIORITY                    ( configMAX_PRIORITIES - 2 )
#define ipconfigIP_TASK_STACK_SIZE_WORDS            ( configMINIMAL_STACK_SIZE * 4 )

#define ipconfigUSE_NETWORK_EVENT_HOOK              1

#define ipconfigUDP_MAX_SEND_BLOCK_TIME_TICKS       ( 5000U / portTICK_PERIOD_MS )

/* Ask the PXE server for a lease over DHCP.  If no server answers, fall back
 * to the static address passed to FreeRTOS_IPInit(). */
#define ipconfigUSE_DHCP                            1
#define ipconfigDHCP_REGISTER_HOSTNAME             0
#define ipconfigMAXIMUM_DISCOVER_TX_PERIOD          ( 30000U / portTICK_PERIOD_MS )

#define ipconfigARP_CACHE_ENTRIES                   6
#define ipconfigMAX_ARP_RETRANSMISSIONS             ( 5 )
#define ipconfigMAX_ARP_AGE                        150

#define ipconfigINCLUDE_FULL_INET_ADDR              1

/* Keep the footprint modest for the 32-bit x86 bare-metal target. */
#define ipconfigNUM_NETWORK_BUFFER_DESCRIPTORS      16
#define ipconfigEVENT_QUEUE_LENGTH                  ( ipconfigNUM_NETWORK_BUFFER_DESCRIPTORS + 5 )
#define ipconfigALLOW_SOCKET_SEND_WITHOUT_BIND      1

#define ipconfigUDP_TIME_TO_LIVE                    128
#define ipconfigTCP_TIME_TO_LIVE                    128

#define ipconfigUSE_TCP                             1
#define ipconfigUSE_TCP_WIN                         1
#define ipconfigNETWORK_MTU                         1500U

/* Reply to ping from other hosts, and allow the shell to send pings. */
#define ipconfigREPLY_TO_INCOMING_PINGS             1
#define ipconfigSUPPORT_OUTGOING_PINGS              1
#define ipconfigSUPPORT_SELECT_FUNCTION             1
#define ipconfigFILTER_OUT_NON_ETHERNET_II_FRAMES   1
#define ipconfigETHERNET_DRIVER_FILTERS_FRAME_TYPES 0

#define portINLINE                                  __inline

#define ipconfigPACKET_FILLER_SIZE                  2U

#define ipconfigTCP_WIN_SEG_COUNT                   16
#define ipconfigTCP_RX_BUFFER_LENGTH                ( 4096 )
#define ipconfigTCP_TX_BUFFER_LENGTH                ( 4096 )

#define ipconfigTCP_HANG_PROTECTION                 1
#define ipconfigTCP_HANG_PROTECTION_TIME            ( 30 )
#define ipconfigTCP_KEEP_ALIVE                      0

#define ipconfigIS_VALID_PROG_ADDRESS( x )          ( ( x ) != NULL )

#endif /* FREERTOS_IP_CONFIG_H */
