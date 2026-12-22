#!/bin/sh
# PXE Studio TempOS: inject the framebuffer desktop into the live root and
# launch it on tty1 after the automatic root login (cdroot).
. /lib/dracut-lib.sh

getargbool 0 tempos || return 0

# Desktop UI is only for the Gentoo TempOS image; other OS profiles pass tempos_ui=0.
if getargbool 1 tempos_ui && [ -f /usr/share/pxe-studio/tempos-ui.py ]; then
    mkdir -p /sysroot/root
    cp -f /usr/share/pxe-studio/tempos-ui.py /sysroot/root/tempos-ui.py
    chmod 0755 /sysroot/root/tempos-ui.py
    if ! grep -q 'tempos-ui.py' /sysroot/root/.bash_profile 2>/dev/null; then
        cat >> /sysroot/root/.bash_profile <<'EOF'

# PXE Studio TempOS desktop (tty1 only; on exit/error you get the normal shell)
if [ -f /root/tempos-ui.py ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ] && [ -z "$TEMPOS_NO_UI" ]; then
    /usr/bin/python3.14 /root/tempos-ui.py
fi
EOF
    fi
fi
# Network SSD (iSCSI) auto-attach script, run by OpenRC local service after boot.
if [ -f /run/tempos-ssd.env ]; then
    cp -f /run/tempos-ssd.env /sysroot/root/tempos-ssd.env 2>/dev/null || true
    mkdir -p /sysroot/etc/local.d
    cat > /sysroot/etc/local.d/tempos-ssd.start <<'SSDEOF'
#!/bin/sh
# PXE Studio TempOS: attach the per-client network SSD over iSCSI and mount it.
[ -f /root/tempos-ssd.env ] && . /root/tempos-ssd.env
[ -z "$TEMPOS_SSD_IQN" ] && exit 0
exec >>/root/tempos-ssd.log 2>&1
echo "TempOS SSD attach $(date)"
HOST=${TEMPOS_SSD_PORTAL%%:*}
i=0
while [ $i -lt 30 ]; do
    ping -c1 -W1 "$HOST" >/dev/null 2>&1 && break
    i=$((i + 1))
    sleep 1
done
modprobe iscsi_tcp >/dev/null 2>&1
modprobe scsi_transport_iscsi >/dev/null 2>&1
mkdir -p /etc/iscsi /var/lib/iscsi /run/lock
if [ ! -f /etc/iscsi/initiatorname.iscsi ]; then
    IN=""
    command -v iscsi-iname >/dev/null 2>&1 && IN=$(iscsi-iname 2>/dev/null)
    [ -z "$IN" ] && IN="iqn.2026-12.pxe-studio:client-$(cat /sys/class/net/*/address 2>/dev/null | grep -v '^00:' | head -1 | tr -d ':')"
    echo "InitiatorName=$IN" > /etc/iscsi/initiatorname.iscsi
fi
if ! pgrep -x iscsid >/dev/null 2>&1; then
    if command -v rc-service >/dev/null 2>&1; then
        rc-service iscsid start >/dev/null 2>&1 || true
    fi
fi
if ! pgrep -x iscsid >/dev/null 2>&1 && command -v iscsid >/dev/null 2>&1; then
    iscsid -c /etc/iscsi/iscsid.conf >/dev/null 2>&1 &
    sleep 1
fi
iscsiadm -m node -o new -T "$TEMPOS_SSD_IQN" -p "$TEMPOS_SSD_PORTAL" >/dev/null 2>&1 || true
if [ -n "$TEMPOS_CHAP_SECRET" ]; then
    iscsiadm -m node -T "$TEMPOS_SSD_IQN" -p "$TEMPOS_SSD_PORTAL" -o update -n node.session.auth.authmethod -v CHAP >/dev/null 2>&1 || true
    iscsiadm -m node -T "$TEMPOS_SSD_IQN" -p "$TEMPOS_SSD_PORTAL" -o update -n node.session.auth.username -v "$TEMPOS_CHAP_USER" >/dev/null 2>&1 || true
    iscsiadm -m node -T "$TEMPOS_SSD_IQN" -p "$TEMPOS_SSD_PORTAL" -o update -n node.session.auth.password -v "$TEMPOS_CHAP_SECRET" >/dev/null 2>&1 || true
fi
iscsiadm -m node -T "$TEMPOS_SSD_IQN" -p "$TEMPOS_SSD_PORTAL" --login >/dev/null 2>&1 ||     iscsiadm -m node -T "$TEMPOS_SSD_IQN" -p "$TEMPOS_SSD_PORTAL" -l >/dev/null 2>&1 || true
dev=""
i=0
while [ $i -lt 20 ]; do
    dev=$(blkid -L TEMPOSSSD 2>/dev/null | head -1)
    [ -n "$dev" ] && break
    iscsiadm -m session --rescan >/dev/null 2>&1 || true
    for p in /dev/disk/by-path/ip-*-iscsi-*-lun-0; do
        if [ -b "$p" ]; then dev=$(readlink -f "$p"); break; fi
    done
    [ -n "$dev" ] && break
    i=$((i + 1))
    sleep 1
done
if [ -z "$dev" ]; then
    echo "network SSD device not found"
    exit 0
fi
ln -sf "$dev" /dev/tempos-ssd
if blkid -L TEMPOSSSD >/dev/null 2>&1; then
    mkdir -p /mnt/ssd
    mount -t ext4 -o noatime "$dev" /mnt/ssd >/dev/null 2>&1 && echo "mounted $dev -> /mnt/ssd"
else
    echo "block device $dev ready (custom layout, not auto-mounted)"
fi
SSDEOF
    chmod 0755 /sysroot/etc/local.d/tempos-ssd.start
    # If /etc/local.d was created, also make sure OpenRC local service runs it (it does by default in Gentoo live)
fi

# Suppress fbcon messages from covering the UI later
echo "PXE Studio: TempOS desktop queued" > /dev/kmsg
