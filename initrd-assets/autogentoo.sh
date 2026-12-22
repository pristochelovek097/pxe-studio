#!/bin/bash
# PXE Studio: unattended Gentoo installation onto a local disk.
# Runs from /etc/local.d at the end of OpenRC boot when the kernel cmdline
# contains autogentoo=<http://server:port> (or autogentoo=yes).
# Optional cmdline parameters: autodisk=/dev/sda rootpw=... hostname=...
# WARNING: THIS WIPES THE SELECTED DISK COMPLETELY.

LOG=/root/pxe-autogentoo.log
TTY=/dev/tty1
mkdir -p /root
exec >>"$LOG" 2>&1
say() {
    echo "[autogentoo] $*"
    echo "[autogentoo] $*" >"$TTY" 2>/dev/null || true
    echo "[autogentoo] $*" >/dev/ttyS0 2>/dev/null || true
}
die() {
    say "ОШИБКА: $*"
    say "Установка прервана. Полный лог: $LOG"
    exit 1
}

CMDLINE=$(cat /proc/cmdline)
AUTO=""; DISK_ARG=""; ROOTPW="gentoo"; HOST="gentoo"
for x in $CMDLINE; do
    case "$x" in
        autogentoo=*) AUTO="${x#*=}" ;;
        autodisk=*) DISK_ARG="${x#*=}" ;;
        rootpw=*) ROOTPW="${x#*=}" ;;
        hostname=*) HOST="${x#*=}" ;;
    esac
done
[ -n "$AUTO" ] || exit 0

BASE="$AUTO"
if [ "$BASE" = "yes" ]; then
    rootarg=""
    for x in $CMDLINE; do
        case "$x" in root=live:http://*|root=live:https://*) rootarg="${x#root=live:}" ;; esac
    done
    BASE="${rootarg%/files/*}"
fi
BASE="${BASE%/}"
case "$BASE" in
    http://*|https://*) ;;
    *) die "некорректный autogentoo=$AUTO" ;;
esac
[ -n "$ROOTPW" ] || ROOTPW="gentoo"
[ -n "$HOST" ] || HOST="gentoo"

say "Автоустановка Gentoo началась. Сервер: $BASE"
say "ВНИМАНИЕ: диск будет полностью очищен!"

# --- wait for network / local PXE server -----------------------------------
say "Ожидание сети..."
ok=""
for _ in $(seq 1 90); do
    if curl -fsI --max-time 3 "$BASE/files/gentoo-kernel" >/dev/null 2>&1; then ok=1; break; fi
    sleep 2
done
[ -n "$ok" ] || die "нет доступа к $BASE (проверьте сеть/NAT)"
say "Сеть готова."

# --- choose target disk ----------------------------------------------------
DISK=""
if [ -n "$DISK_ARG" ]; then
    DISK="$DISK_ARG"
else
    for d in /sys/block/*; do
        n="${d##*/}"
        case "$n" in loop*|ram*|sr*|fd*|dm-*|md*|zram*|nbd*) continue ;; esac
        [ -e "$d/device" ] || continue
        [ "$(cat "$d/removable" 2>/dev/null)" = "1" ] && continue
        [ "$(cat "$d/transport" 2>/dev/null)" = "usb" ] && continue
        size=$(cat "$d/size" 2>/dev/null || echo 0)
        [ "$size" -ge 8388608 ] 2>/dev/null || continue   # >= 4 GiB
        DISK="/dev/$n"
        break
    done
fi
[ -n "$DISK" ] || die "не найден подходящий локальный диск (укажите autodisk=/dev/sdX)"
[ -b "$DISK" ] || die "диск $DISK не найден"
DISK_SIZE=$(blockdev --getsize64 "$DISK" 2>/dev/null || echo 0)
say "Целевой диск: $DISK ($((DISK_SIZE / 1024 / 1024 / 1024)) ГиБ)"
sleep 3

# partition names: /dev/sda1, /dev/nvme0n1p1, /dev/mmcblk0p1
case "$DISK" in
    *[0-9]) BOOTPART="${DISK}p1"; ROOTPART="${DISK}p2" ;;
    *)      BOOTPART="${DISK}1";   ROOTPART="${DISK}2" ;;
esac
UEFI=""
[ -d /sys/firmware/efi ] && UEFI=1
if [ -n "$UEFI" ]; then
    say "Обнаружена прошивка UEFI — установка с ESP (FAT32) и GRUB x86_64-efi..."
else
    say "Обнаружена прошивка Legacy BIOS — установка с BIOS boot и GRUB i386-pc..."
fi

say "Разметка диска (GPT: $([ -n "$UEFI" ] && echo "ESP 512 МиБ + ext4" || echo "BIOS boot + ext4"))..."
for p in "$DISK"?*; do [ -b "$p" ] && swapoff "$p" >/dev/null 2>&1; done
umount "$ROOTPART" >/dev/null 2>&1 || true
[ -n "$UEFI" ] && umount "$BOOTPART" >/dev/null 2>&1 || true
wipefs -a "$DISK" >/dev/null 2>&1 || true
if [ -n "$UEFI" ]; then
sfdisk --wipe always --wipe-partitions always "$DISK" >/dev/null 2>&1 <<'EOF' || die "sfdisk не смог разметить $DISK"
label: gpt
start=2048, size=1048576, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI System"
type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name="Gentoo root"
EOF
else
sfdisk --wipe always --wipe-partitions always "$DISK" >/dev/null 2>&1 <<'EOF' || die "sfdisk не смог разметить $DISK"
label: gpt
start=2048, size=2048, type=21686148-6449-6E6F-744E-656564454649, name="BIOS boot"
type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name="Gentoo root"
EOF
fi
partprobe "$DISK" >/dev/null 2>&1 || true
udevadm settle >/dev/null 2>&1 || true
sleep 2
[ -b "$ROOTPART" ] || die "раздел $ROOTPART не появился"
mkfs.ext4 -F -L gentoo -m 1 "$ROOTPART" >/dev/null 2>&1 || die "mkfs.ext4 не удался"
mkdir -p /mnt/gentoo
mount "$ROOTPART" /mnt/gentoo || die "не удалось смонтировать $ROOTPART"
BOOTUUID=""
if [ -n "$UEFI" ]; then
    [ -b "$BOOTPART" ] || die "раздел ESP $BOOTPART не появился"
    modprobe vfat >/dev/null 2>&1 || true
    modprobe fat >/dev/null 2>&1 || true
    MKFSFAT=$(command -v mkfs.vfat || command -v mkfs.fat || true)
    [ -n "$MKFSFAT" ] || die "не найден mkfs.vfat/mkfs.fat"
    "$MKFSFAT" -F 32 -n EFI "$BOOTPART" >/dev/null 2>&1 || die "не удалось отформатировать ESP (FAT32)"
    mkdir -p /mnt/gentoo/boot/efi
    mount -t vfat "$BOOTPART" /mnt/gentoo/boot/efi || die "не удалось смонтировать ESP в /boot/efi"
    BOOTUUID=$(blkid -s UUID -o value "$BOOTPART")
fi

# --- download and unpack stage3 --------------------------------------------
say "Скачивание stage3 (266 МБ)..."
if ! curl -fL --retry 3 --connect-timeout 15 -o /mnt/gentoo/stage3.tar.xz \
        "$BASE/files/stage3-amd64-openrc.tar.xz"; then
    say "Локальный stage3 недоступен, пробую distfiles.gentoo.org..."
    STAGE3_INET=""
    listing=$(curl -fsSL --max-time 20 "https://distfiles.gentoo.org/releases/amd64/autobuilds/current-stage3-amd64-openrc/" 2>/dev/null)
    STAGE3_INET=$(printf '%s\n' "$listing" | grep -oE 'stage3-amd64-openrc-[0-9TZ]+\.tar\.xz' | sort -u | tail -n1)
    [ -n "$STAGE3_INET" ] || die "не удалось найти stage3"
    curl -fL --retry 3 -o /mnt/gentoo/stage3.tar.xz \
        "https://distfiles.gentoo.org/releases/amd64/autobuilds/current-stage3-amd64-openrc/$STAGE3_INET" \
        || die "не удалось скачать stage3"
fi
[ "$(stat -c %s /mnt/gentoo/stage3.tar.xz 2>/dev/null || echo 0)" -gt 50000000 ] \
    || die "скачанный stage3 слишком мал"
say "Распаковка stage3..."
tar -xJpf /mnt/gentoo/stage3.tar.xz -C /mnt/gentoo --xattrs --xattrs-include='*.*' \
    >/dev/null 2>&1 || tar -xJpf /mnt/gentoo/stage3.tar.xz -C /mnt/gentoo \
    || die "не удалось распаковать stage3"
rm -f /mnt/gentoo/stage3.tar.xz

# --- kernel, initramfs and modules from PXE server --------------------------
say "Копирование ядра и initramfs..."
mkdir -p /mnt/gentoo/boot
curl -fL --retry 3 -o /mnt/gentoo/boot/vmlinuz-6.18.68 "$BASE/files/gentoo-kernel" \
    || die "не удалось скачать ядро"
curl -fL --retry 3 -o /mnt/gentoo/boot/initramfs-6.18.68.img "$BASE/files/gentoo-install-initramfs.img" \
    || die "не удалось скачать initramfs"
say "Загрузка модулей ядра..."
curl -fL --retry 3 -o /tmp/gentoo-modules.tar.xz "$BASE/files/gentoo-modules-6.18.68.tar.xz" \
    || die "не удалось скачать модули ядра"
tar -xJpf /tmp/gentoo-modules.tar.xz -C /mnt/gentoo || die "не удалось распаковать модули"
rm -f /tmp/gentoo-modules.tar.xz

# --- basic configuration ----------------------------------------------------
say "Настройка системы..."
UUID=$(blkid -s UUID -o value "$ROOTPART")
[ -n "$UUID" ] || die "не удалось определить UUID раздела"
if [ -n "$UEFI" ] && [ -n "$BOOTUUID" ]; then
cat > /mnt/gentoo/etc/fstab <<EOF
UUID=$UUID  /  ext4  defaults,noatime  0 1
UUID=$BOOTUUID  /boot/efi  vfat  umask=0077  0 2
EOF
else
cat > /mnt/gentoo/etc/fstab <<EOF
UUID=$UUID  /  ext4  defaults,noatime  0 1
EOF
fi
echo "$HOST" > /mnt/gentoo/etc/hostname
cat > /mnt/gentoo/etc/hosts <<EOF
127.0.0.1 localhost $HOST
::1       localhost $HOST
EOF
ln -sf /usr/share/zoneinfo/UTC /mnt/gentoo/etc/localtime
echo "UTC" > /mnt/gentoo/etc/timezone
[ -f /etc/resolv.conf ] && cp -L /etc/resolv.conf /mnt/gentoo/etc/resolv.conf
# root password (default "gentoo", override with rootpw=... on the kernel cmdline)
echo "root:$ROOTPW" | chroot /mnt/gentoo /usr/bin/chpasswd >/dev/null 2>&1 \
    || die "не удалось задать пароль root"

mount --bind /dev /mnt/gentoo/dev
mount -t proc proc /mnt/gentoo/proc
mount --bind /sys /mnt/gentoo/sys
chroot /mnt/gentoo /usr/bin/env-update >/dev/null 2>&1 || true
chroot /mnt/gentoo /usr/bin/rc-update add dhcpcd default >/dev/null 2>&1 || true

# --- install the Portage tree so that emerge works right after install -----
sync_ok=""
say "Установка дерева Portage из локального снапшота PXE-сервера..."
mkdir -p /mnt/gentoo/var/db/repos/gentoo
if curl -fL --retry 3 -o /tmp/gentoo-portage-snapshot.tar.xz \
        "$BASE/files/gentoo-portage-snapshot.tar.xz" >>"$LOG" 2>&1 \
   && tar -xJpf /tmp/gentoo-portage-snapshot.tar.xz --strip-components=1 \
        -C /mnt/gentoo/var/db/repos/gentoo >>"$LOG" 2>&1; then
    sync_ok=1
    say "Дерево Portage установлено из локального снапшота — emerge готов."
fi
rm -f /tmp/gentoo-portage-snapshot.tar.xz
if [ -z "$sync_ok" ]; then
    say "Локальный снапшот недоступен, синхронизация через интернет (emerge-webrsync)..."
    if chroot /mnt/gentoo /usr/bin/emerge-webrsync >>"$LOG" 2>&1; then
        sync_ok=1
    else
        say "emerge-webrsync не сработал, пробую emerge --sync..."
        if chroot /mnt/gentoo /usr/bin/emerge --sync >>"$LOG" 2>&1; then sync_ok=1; fi
    fi
fi
if [ -n "$sync_ok" ]; then
    chroot /mnt/gentoo /usr/bin/emerge --metadata >>"$LOG" 2>&1 || true
    say "Дерево Portage готово — emerge работает."
else
    say "ПРЕДУПРЕЖДЕНИЕ: не удалось установить дерево Portage."
    say "После загрузки выполните: emerge-webrsync"
fi
# First-boot safety net: if the repo is still missing, sync automatically once.
cat > /mnt/gentoo/etc/local.d/zz-gentoo-firstboot.start <<'EOS'
#!/bin/bash
if [ ! -d /var/db/repos/gentoo/profiles ]; then
    echo "[firstboot] syncing Portage tree..." >/dev/tty1 2>/dev/null
    emerge-webrsync >>/root/firstboot-sync.log 2>&1 || emerge --sync >>/root/firstboot-sync.log 2>&1
fi
rm -f /etc/local.d/zz-gentoo-firstboot.start /etc/local.d/zz-gentoo-firstboot.stop
EOS
chmod 0755 /mnt/gentoo/etc/local.d/zz-gentoo-firstboot.start
# serial console getty for debugging / headless machines (tty1..6 stay enabled)
if ! grep -qE '^[[:space:]]*s0:.*agetty.*ttyS0' /mnt/gentoo/etc/inittab; then
    echo 's0:12345:respawn:/sbin/agetty --noclear ttyS0 115200 vt100' >> /mnt/gentoo/etc/inittab
fi

# --- bootloader: GRUB 2 (BIOS or UEFI) using the live environment's grub-install ---
mkdir -p /mnt/gentoo/boot/grub
if [ -n "$UEFI" ]; then
    say "Установка GRUB (UEFI x86_64, removable path EFI/BOOT/BOOTX64.EFI)..."
    mkdir -p /mnt/gentoo/boot/efi/EFI/BOOT
    grub-install --target=x86_64-efi --efi-directory=/mnt/gentoo/boot/efi \
        --boot-directory=/mnt/gentoo/boot --removable --no-nvram --recheck \
        >>"$LOG" 2>&1 || die "grub-install --target=x86_64-efi завершился с ошибкой"
    KERNEL_CMDLINE="root=UUID=$UUID ro quiet console=tty0 console=ttyS0,115200"
    GRUB_EXTRA="insmod part_gpt
insmod fat
insmod ext2"
else
    say "Установка GRUB (Legacy BIOS)..."
    grub-install --target=i386-pc --boot-directory=/mnt/gentoo/boot --recheck --no-floppy "$DISK" \
        >>"$LOG" 2>&1 || die "grub-install завершился с ошибкой"
    KERNEL_CMDLINE="root=UUID=$UUID ro quiet vga=791 console=tty0 console=ttyS0,115200"
    GRUB_EXTRA="insmod part_gpt
insmod ext2"
fi
cat > /mnt/gentoo/boot/grub/grub.cfg <<EOF
set default=0
set timeout=5
$GRUB_EXTRA
search --no-floppy --fs-uuid --set=root $UUID
menuentry 'Gentoo GNU/Linux' {
    linux /boot/vmlinuz-6.18.68 $KERNEL_CMDLINE
    initrd /boot/initramfs-6.18.68.img
}
EOF
if [ -n "$UEFI" ]; then
    # Some UEFI firmwares look for grub.cfg next to BOOTX64.EFI
    mkdir -p /mnt/gentoo/boot/efi/EFI/BOOT
    cp -f /mnt/gentoo/boot/grub/grub.cfg /mnt/gentoo/boot/efi/EFI/BOOT/grub.cfg 2>/dev/null || true
fi

umount /mnt/gentoo/sys /mnt/gentoo/proc /mnt/gentoo/dev >/dev/null 2>&1 || true
sync
[ -n "$UEFI" ] && umount /mnt/gentoo/boot/efi >/dev/null 2>&1 || true
umount /mnt/gentoo >/dev/null 2>&1 || die "не удалось отмонтировать /mnt/gentoo"
sync
say "=============================================================="
say "УСТАНОВКА GENTOO ЗАВЕРШЕНА!"
say "Диск: $DISK, root UUID: $UUID"
say "Логин: root    Пароль: $ROOTPW"
say "Выполните reboot и загрузитесь с диска."
say "=============================================================="
exit 0
