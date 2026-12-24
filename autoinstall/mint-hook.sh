#!/bin/sh
# Casper casper-bottom hook: enable Linux Mint unattended installation when
# the kernel command line contains mint-autoinstall.

PREREQ=""
DESCRIPTION="Configuring PXE Studio unattended Linux Mint installation..."

prereqs()
{
    echo "$PREREQ"
}

case "$1" in
    prereqs)
        prereqs
        exit 0
        ;;
esac

. /scripts/casper-functions

log_begin_msg "$DESCRIPTION"

AUTO=0
for x in $(cat /proc/cmdline); do
    case "$x" in
        mint-autoinstall) AUTO=1 ;;
    esac
done

if [ "$AUTO" = 1 ] && [ -f /opt/pxe-mint-autoinstall/mint-installer.py ]; then
    mkdir -p /root/usr/local/sbin /root/etc/systemd/system/multi-user.target.wants
    cp /opt/pxe-mint-autoinstall/mint-installer.py /root/usr/local/sbin/pxe-mint-autoinstall.py
    chmod 0755 /root/usr/local/sbin/pxe-mint-autoinstall.py

    cat > /root/etc/systemd/system/pxe-mint-autoinstall.service <<'EOF'
[Unit]
Description=PXE Studio unattended Linux Mint installation
After=local-fs.target systemd-udev-settle.service
Wants=systemd-udev-settle.service

[Service]
Type=oneshot
RemainAfterExit=yes
StandardOutput=journal+console
StandardError=journal+console
ExecStart=/usr/bin/python3 -u /usr/local/sbin/pxe-mint-autoinstall.py
TimeoutStartSec=infinity

[Install]
WantedBy=multi-user.target
EOF
    ln -sf /etc/systemd/system/pxe-mint-autoinstall.service \
        /root/etc/systemd/system/multi-user.target.wants/pxe-mint-autoinstall.service

    # Do not start the graphical session: saves RAM and avoids a login prompt
    # while the automated installation is running.
    rm -f /root/etc/systemd/system/display-manager.service
    ln -sf /dev/null /root/etc/systemd/system/display-manager.service
    ln -sf /dev/null /root/etc/systemd/system/lightdm.service
fi

log_end_msg
