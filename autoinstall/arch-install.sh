#!/bin/bash
# Автоустановка Arch Linux с PXE (archiso, загрузка ядра/initramfs/airootfs по HTTP).
# Запускается через kernel cmdline: script=http://<server>:8081/files/arch-install.sh
# По умолчанию СТИРАЕТ самый большой неразъёмный диск. Переопределить: targetdisk=/dev/nvme0n1
# Учётные записи: root / pxe, пользователь pxe / pxe (wheel + sudo).
set -Eeuo pipefail

LOG=/tmp/arch-autoinstall.log
exec > >(tee -a "$LOG") 2>&1
trap 'rc=$?; echo "[arch-auto] ОШИБКА (код $rc) на строке $LINENO. Лог: $LOG"; exit $rc' ERR

say() { printf '\n[arch-auto] %s\n' "$*"; }
die() { echo "[arch-auto] ОШИБКА: $*" >&2; exit 1; }

ROOTPW=pxe
USERNAME=pxe
USERPW=pxe
HOSTNAME=arch-auto
MNT=/mnt

CMDLINE="$(cat /proc/cmdline)"
DISK=""
for x in $CMDLINE; do
    case "$x" in
        targetdisk=*) DISK="${x#*=}" ;;
        rootpw=*) ROOTPW="${x#*=}" ;;
        hostname=*) HOSTNAME="${x#*=}" ;;
    esac
done

if [ -z "$DISK" ]; then
    mapfile -t DISKS < <(lsblk -bndpo NAME,TYPE,RM,SIZE | awk '$2 == "disk" && $3 == "0" && $4 > 0 {print $4, $1}' | sort -nr | awk '{print $2}')
    [ "${#DISKS[@]}" -gt 0 ] || die "не найден подходящий диск (укажите targetdisk=/dev/sdX)"
    DISK="${DISKS[0]}"
fi
[ -b "$DISK" ] || die "устройство $DISK не найдено"
[[ "$DISK" == /dev/* ]] || die "некорректный путь диска: $DISK"

part() {
    if [[ "$DISK" =~ [0-9]$ ]]; then echo "${DISK}p$1"; else echo "${DISK}$1"; fi
}
P1="$(part 1)"; P2="$(part 2)"; P3="$(part 3)"

say "Автоустановка Arch Linux: диск $DISK (будет полностью стёрт!)"
say "Ожидание сети и синхронизации времени..."
for i in $(seq 1 60); do
    if curl -fsS --max-time 5 -o /dev/null https://geo.mirror.pkgbuild.com/ 2>/dev/null || \
       curl -fsS --max-time 5 -o /dev/null http://geo.mirror.pkgbuild.com/ 2>/dev/null; then
        break
    fi
    sleep 2
    [ "$i" -lt 60 ] || die "нет сети до зеркала Arch"
done
timedatectl set-ntp true 2>/dev/null || true

say "Разметка диска (GPT: BIOS boot 1M + ESP 1G + root ext4)..."
for p in "${DISK}"?*; do [ -b "$p" ] && swapoff "$p" 2>/dev/null || true; done
umount -R "$MNT" 2>/dev/null || true
wipefs -a "$DISK" >/dev/null 2>&1 || true
sgdisk --zap-all "$DISK" >/dev/null 2>&1 || true
sfdisk --wipe always --wipe-partitions always "$DISK" >/dev/null <<'EOF'
label: gpt
start=2048, size=2048, type=21686148-6449-6E6F-744E-656564454649, name="BIOS boot"
size=1G, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI System"
type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name="Arch Linux"
EOF
partprobe "$DISK" >/dev/null 2>&1 || blockdev --rereadpt "$DISK" 2>/dev/null || true
for i in $(seq 1 20); do [ -b "$P1" ] && [ -b "$P2" ] && [ -b "$P3" ] && break; sleep 1; done
[ -b "$P1" ] && [ -b "$P2" ] && [ -b "$P3" ] || die "не удалось создать разделы"

mkfs.fat -F32 -n ESP "$P2" >/dev/null
mkfs.ext4 -F -L Arch "$P3" >/dev/null

say "Монтирование и установка базовой системы (pacstrap)..."
mount "$P3" "$MNT"
mkdir -p "$MNT/boot/efi"
mount "$P2" "$MNT/boot/efi"

pacstrap -K "$MNT" base linux linux-firmware intel-ucode amd-ucode \
    grub efibootmgr dosfstools networkmanager openssh sudo

say "Настройка системы..."
genfstab -U "$MNT" > "$MNT/etc/fstab"
printf '%s\n' "$HOSTNAME" > "$MNT/etc/hostname"
printf '127.0.0.1 localhost\n::1 localhost\n127.0.1.1 %s.localdomain %s\n' "$HOSTNAME" "$HOSTNAME" > "$MNT/etc/hosts"
echo 'LANG=en_US.UTF-8' > "$MNT/etc/locale.conf"

arch-chroot "$MNT" ln -sf /usr/share/zoneinfo/UTC /etc/localtime
arch-chroot "$MNT" hwclock --systohc
arch-chroot "$MNT" sed -i 's/^#en_US\.UTF-8/en_US.UTF-8/' /etc/locale.gen
arch-chroot "$MNT" locale-gen
printf 'root:%s\n' "$ROOTPW" | arch-chroot "$MNT" chpasswd
arch-chroot "$MNT" useradd -m -G wheel -s /bin/bash "$USERNAME"
printf '%s:%s\n' "$USERNAME" "$USERPW" | arch-chroot "$MNT" chpasswd
arch-chroot "$MNT" sed -i 's/^# %wheel ALL=(ALL:ALL) ALL/%wheel ALL=(ALL:ALL) ALL/' /etc/sudoers

say "Установка загрузчика GRUB..."
if [ -d /sys/firmware/efi ]; then
    arch-chroot "$MNT" grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=Arch --recheck
    arch-chroot "$MNT" grub-install --target=x86_64-efi --efi-directory=/boot/efi --removable --recheck || true
else
    arch-chroot "$MNT" grub-install --target=i386-pc --boot-directory=/boot --recheck "$DISK"
fi
arch-chroot "$MNT" grub-mkconfig -o /boot/grub/grub.cfg

arch-chroot "$MNT" systemctl enable NetworkManager sshd

sync
umount -R "$MNT" || true
say "Установка Arch Linux завершена. Учётные записи: root/$ROOTPW, $USERNAME/$USERPW. Перезагрузка..."
reboot -f
