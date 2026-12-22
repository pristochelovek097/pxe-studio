#!/bin/sh
# PXE Studio: fetch the live squashfs image over HTTP and set up dmsquash live root.
# Triggered when kernel cmdline contains root=live:http://... (rd.live.url is legacy).
[ -e /tmp/http-live.done ] && return 0
url=$(getarg root=)
case "$url" in live:http://*|live:https://*) url=${url#live:} ;; *) return 0 ;; esac
[ -e /tmp/nm.done ] || return 0
echo "PXE Studio: downloading live image $url" > /dev/kmsg
mkdir -p /run/initramfs/live
rm -f /run/initramfs/live/image.img
if /usr/bin/busybox wget -O /run/initramfs/live/image.img "$url" >/dev/null 2>&1; then
    echo "PXE Studio: live image downloaded, setting up live root" > /dev/kmsg
    if getargbool 0 tempos; then
        if ! /usr/libexec/tempos-mount.sh; then
            echo "PXE Studio: TempOS overlay unavailable, falling back to RAM overlay" > /dev/kmsg
        fi
    fi
    /sbin/dmsquash-live-root /run/initramfs/live/image.img
    : > /tmp/http-live.done
else
    echo "PXE Studio: failed to download live image" > /dev/kmsg
    rm -f /run/initramfs/live/image.img
fi
