# PXE Studio RTOS — FreeRTOS PXE server for ARM Cortex-M3 (MPS2-AN385 / QEMU)
#
# The actual build (fetching pinned FreeRTOS sources, building the x86
# multiboot demo payload, generating assets.S and invoking arm-none-eabi-gcc)
# lives in scripts/build-rtos.sh.  This Makefile is a convenience wrapper:
#
#   make -C rtos            # build data/rtos/pxe-rtos.elf
#   make -C rtos clean      # remove build/ and .deps/
#   make -C rtos size       # show ELF size

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/..)

.PHONY: all clean size demo

all:
	$(ROOT)/scripts/build-rtos.sh

clean:
	rm -rf $(ROOT)/rtos/build $(ROOT)/data/rtos

size:
	arm-none-eabi-size $(ROOT)/data/rtos/pxe-rtos.elf
