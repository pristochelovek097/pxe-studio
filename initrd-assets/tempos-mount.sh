#!/bin/sh
# PXE Studio TempOS: mount the per-client persistent overlay image from the
# NFS export on the PXE server and expose it as /dev/loop0.
# Called from zz-http-live.sh before dmsquash-live-root, when cmdline has
# tempos=1 and rd.overlay=/dev/loop0:/upper.

. /lib/dracut-lib.sh

rootarg=$(getarg root=)
case "$rootarg" in
    live:http://*) url=${rootarg#live:} ;;
    live:https://*) echo "PXE Studio TempOS: https live URL is not supported for overlay setup" > /dev/kmsg; exit 1 ;;
    *) exit 1 ;;
esac
authority=${url#http://}
authority=${authority%%/*}

# Detect the MAC of the physical network interface (skip lo, veth, bridges).
mac=""
for d in /sys/class/net/*; do
    n=${d##*/}
    [ "$n" = lo ] && continue
    [ -e "$d/device" ] || continue
    m=$(cat "$d/address" 2>/dev/null) || continue
    case "$m" in
        ""|00:00:00:00:00:00) continue ;;
    esac
    mac=$m
    break
done
if [ -z "$mac" ]; then
    for d in /sys/class/net/*; do
        n=${d##*/}
        [ "$n" = lo ] && continue
        [ -d "$d/device" ] || continue
        m=$(cat "$d/address" 2>/dev/null) || continue
        mac=$m
        break
    done
fi
if [ -z "$mac" ]; then
    echo "PXE Studio TempOS: cannot detect MAC address" > /dev/kmsg
    exit 1
fi
mac=$(printf '%s' "$mac" | tr 'A-F' 'a-f' | tr -d ':-')
echo "PXE Studio TempOS: preparing server overlay for $mac" > /dev/kmsg

# Ask the server to create the overlay image if needed; it replies with a
# small shell snippet (TEMPOS_NFS, TEMPOS_DIR, TEMPOS_IMAGE).
profile=$(getarg tempos_profile=)
pquery=""
if [ -n "$profile" ]; then
    profile=$(printf '%s' "$profile" | tr 'A-Z' 'a-z' | tr -cd 'a-z0-9_-')
    [ -n "$profile" ] && pquery="&profile=$profile"
fi
if ! /usr/bin/busybox wget -q -O /tmp/tempos.env "http://$authority/tempos/prepare?mac=$mac$pquery" 2>/dev/null; then
    echo "PXE Studio TempOS: prepare request failed" > /dev/kmsg
    exit 1
fi
. /tmp/tempos.env
if [ -z "$TEMPOS_NFS" ] || [ -z "$TEMPOS_DIR" ] || [ -z "$TEMPOS_IMAGE" ]; then
    echo "PXE Studio TempOS: bad prepare reply" > /dev/kmsg
    exit 1
fi

modprobe nfs >/dev/null 2>&1
modprobe nfsv3 >/dev/null 2>&1
modprobe sunrpc >/dev/null 2>&1
modprobe loop >/dev/null 2>&1

mkdir -p /run/tempos
if ! /usr/bin/mount -t nfs -o vers=3,nolock,proto=tcp,timeo=600,retrans=3 "$TEMPOS_NFS" /run/tempos 2>/tmp/tempos.mount.err; then
    echo "PXE Studio TempOS: NFS mount failed: $(cat /tmp/tempos.mount.err 2>/dev/null)" > /dev/kmsg
    exit 1
fi

img="/run/tempos/$TEMPOS_DIR/$TEMPOS_IMAGE"
if [ ! -f "$img" ]; then
    echo "PXE Studio TempOS: overlay image $img missing" > /dev/kmsg
    exit 1
fi

if [ ! -b /dev/loop0 ]; then
    mknod /dev/loop0 b 7 0 2>/dev/null || true
fi
if ! /usr/bin/losetup /dev/loop0 "$img" >/tmp/tempos.losetup.out 2>&1; then
    echo "PXE Studio TempOS: losetup failed: $(cat /tmp/tempos.losetup.out 2>/dev/null)" > /dev/kmsg
    exit 1
fi
echo "PXE Studio TempOS: persistent overlay ready ($mac -> $img)" > /dev/kmsg

# Also prepare the per-client network SSD (iSCSI).  Failure here must not
# prevent TempOS from booting, so errors are only logged.
if getargbool 0 tempos_cloud; then
    ssd_url="http://$authority/tempos/cloud?mac=$mac"
else
    ssd_url="http://$authority/tempos/ssd?mac=$mac"
fi
if /usr/bin/busybox wget -q -O /run/tempos-ssd.env "$ssd_url" 2>/dev/null; then
    if grep -q '^TEMPOS_SSD_IQN=' /run/tempos-ssd.env 2>/dev/null; then
        echo "PXE Studio TempOS: network SSD info received ($mac)" > /dev/kmsg
    else
        rm -f /run/tempos-ssd.env
    fi
fi
exit 0
