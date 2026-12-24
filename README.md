# PXE Studio

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![Stdlib only](https://img.shields.io/badge/dependencies-none-2ea44f)](#быстрый-старт)
[![Platform](https://img.shields.io/badge/PXE-Legacy%20BIOS%20%2B%20UEFI%20x86__64-0b7285)](#uefi-x86_64-и-переключатель-bios--uefi)
[![Tests](https://img.shields.io/badge/tests-51%2F51-success)](#тесты)

PXE-сервер с веб-интерфейсом на русском языке для **Legacy BIOS и UEFI x86_64**:
iPXE / PXELINUX / GRUB 2, меню загрузки, DHCP/proxyDHCP, TFTP, HTTP, NAT,
**Gentoo Live**, **автоустановка Gentoo**, **автоустановка Debian 13, Ubuntu Server 26.04,
Arch Linux, Linux Mint 27 и FreeBSD 15.2**, **TempOS** (диск не трогается, данные на сервере),
**сетевой SSD по iSCSI** с CoW-снапшотами, **облачный режим со сбросом через час**,
**wimboot для Windows**, **CHAP**, **профили хостов**, **netconsole** в реальном времени
**песочница в браузере** — виртуальный ПК на QEMU/KVM прямо в веб-интерфейсе,
и **PXE-сервер на RTOS** — отдельный лёгкий PXE-сервер на ядре реального времени
**FreeRTOS** (C, ARM Cortex-M3, DHCP/TFTP/HTTP прямо на микроконтроллере в QEMU).

Написано на чистом Python 3 (только стандартная библиотека), без внешних зависимостей.
В `vendor/` лежат загрузчики (iPXE BIOS/UEFI, SYSLINUX 6.03, GRUB 2 BIOS/UEFI, wimboot).

> **Большие образы ОС не хранятся в git.** Каталог `data/` (config.json, TFTP-корень,
> `gentoo-image.squashfs`, stage3, overlays/SSD) добавлен в `.gitignore`. После клонирования
> создайте `data/tftp/` и положите туда нужные файлы (ядро/initrd/образы) либо установите
> загрузчики из UI. В текущей рабочей копии на сервере все ассеты уже на месте.

---

## Содержание

- [Быстрый старт](#быстрый-старт)
- [Режимы DHCP](#режимы-dhcp)
- [Gentoo Live, автоустановка и UEFI](#как-загрузить-gentoo-по-сети-уже-готово)
- [Автоустановка Debian, Ubuntu, Arch, Mint и FreeBSD](#автоустановка-debian-ubuntu-arch-mint-и-freebsd-стирает-диск)
- [TempOS, сетевой SSD (iSCSI), CoW, облако, другие ОС](#tempOS--попробовать-систему-не-трогая-диск)
- [Windows wimboot, профили хостов, netconsole](#установка-windows-по-сети-wimboot--sanhook-iscsi)
- [Песочница: виртуальный ПК в браузере](#песочница-виртуальный-пк-в-браузере)
- [PXE-сервер на RTOS (FreeRTOS)](#pxe-сервер-на-rtos-freertos)
- [Веб-интерфейс, файлы, API, безопасность, тесты](#веб-интерфейс)
- [CHANGELOG.md](CHANGELOG.md)

---

## Быстрый старт

```bash
git clone https://github.com/pristochelovek097/pxe-studio.git
cd pxe-studio
./run.sh                # сам запросит sudo/doas: нужны порты 67/4011 (DHCP) и 69 (TFTP)
```

Требования: Linux, Python 3.10+ (стандартная библиотека), root/sudo для портов
67/4011, 69 и настройки сети/NAT. Для сборки UEFI-загрузчика GRUB и initrd по желанию
нужны `grub-mkstandalone`, `cpio`, `xz`; готовые `vendor/uefi/ipxe.efi`,
`vendor/uefi/grubx64.efi`, `vendor/wimboot/wimboot` уже в репозитории.

Что нужно положить в `data/tftp/` (не входит в репозиторий):
`gentoo-kernel`, `gentoo-pxe.igz` (собирается из `initrd-assets/` и распакованного
initrd Gentoo), `gentoo-image.squashfs`, `stage3-amd64-openrc.tar.xz`,
`gentoo-modules-<версия>.tar.xz`, `gentoo-portage-snapshot.tar.xz`,
`gentoo-install-initramfs.img`; для wimboot — `boot.wim`, `BCD`, `boot.sdi`, `bootmgr`.
Загрузчики (`undionly.kpxe`, `pxelinux.0`, `ipxe.efi`, `grubx64.efi`, `wimboot`)
устанавливаются кнопкой «Установить» в разделе «Прошивка» из `vendor/`.

Для **песочницы** в браузере нужен `qemu-system-x86_64` (например, пакет
`qemu-system-x86_64` / `qemu-kvm`); доступ к `/dev/kvm` даёт аппаратное ускорение,
без него QEMU работает в режиме TCG (медленнее). Песочница не обязательна для
остальных функций сервера.

Для **PXE-сервера на RTOS** (раздел «RTOS-сервер») нужны `qemu-system-arm` и
`qemu-system-x86_64`, а для пересборки из исходников — `arm-none-eabi-gcc` (newlib-nano),
`gcc`/`ld` (сборка 32-битного демо-ядра), `lld-link` и `x86_64-w64-mingw32-gcc` (или
`clang`) для UEFI-демо; UEFI-клиент использует прошивку OVMF (`edk2-ovmf`), если она
установлена. Готовый образ `data/rtos/pxe-rtos.elf` собирается командой
`./scripts/build-rtos.sh` (или кнопкой «Собрать из исходников» во вкладке).

Откройте в браузере: **http://127.0.0.1:8081/** (или `http://<IP-сервера>:8081/`
с другого компьютера).

> Порт по умолчанию — **8081** (порт 8080 часто занят другими приложениями; если и
> 8081 занят, укажите другой: `./run.sh --http-port 8082`).

Параметры командной строки:

| Флаг | По умолчанию | Описание |
|------|--------------|----------|
| `--data-dir DIR` | `./data` | каталог данных (`config.json`, корень TFTP) |
| `--host ADDR` | `0.0.0.0` | адрес веб-интерфейса |
| `--http-port N` | `8081` | порт веб-интерфейса и HTTP-раздачи файлов |
| `--tftp-port N` | `69` | UDP-порт TFTP |
| `--interface IFACE` | из настроек | сетевой интерфейс (переопределяет настройку из UI) |
| `--mode proxy\|full\|discovery` | из настроек | режим DHCP (переопределяет настройку из UI) |

Без root сервер тоже запускается: веб-интерфейс и HTTP работают, но DHCP/TFTP на
привилегированных портах не поднимутся — в шапке будет предупреждение. Для
полноценной работы используйте `./run.sh`.

---

## Переносимый CLI (один статический файл)

Если нужно раздавать PXE с другого компьютера, где нет Python и репозитория,
соберите автономный бинарник:

```bash
./scripts/build-cli.sh
# готово: dist/pxe-studio-cli (~17 МБ, статический ELF linux/amd64)
```

Скрипт один раз скачивает переносимый CPython (python-build-standalone, версия и
SHA-256 закреплены), упаковывает его вместе с `pxe_studio`, веб-интерфейсом и
комплектными загрузчиками (`vendor/`) внутрь статического Go-бинарника. На другой
машине ничего доустанавливать не нужно (только Linux x86_64):

```bash
scp dist/pxe-studio-cli user@other-pc:/tmp/     # или на флешку

# на другом компьютере:
./pxe-studio-cli init --interactive             # выбрать интерфейс и режим DHCP
./pxe-studio-cli files add linux initrd.gz      # положить файлы в TFTP-корень
./pxe-studio-cli entries add linux --title Debian --kernel linux \
    --initrd initrd.gz --cmdline "console=ttyS0"
./pxe-studio-cli entries default <id>
sudo ./pxe-studio-cli serve                     # сам перезапустится через sudo
```

`serve` поднимает DHCP/proxyDHCP, TFTP и HTTP (iPXE/PXELINUX/GRUB 2, BIOS и UEFI),
а веб-интерфейс остаётся доступен на `http://<IP>:8081/`. Команды CLI работают с
обычным каталогом данных (`~/.local/share/pxe-studio` или `--data-dir DIR` /
`$PXE_STUDIO_DATA`), поэтому конфигурацию можно переносить вместе с `data/`.
При первом запуске бинарник распаковывает встроенный Python в
`~/.cache/pxe-studio-cli/`.

| Команда | Назначение |
|---------|-----------|
| `init [--interface IFACE --mode proxy\|full\|discovery --ip CIDR --pool A-B]` | настроить сеть, режим DHCP, пул и активную прошивку (без флагов — диалог) |
| `serve [--interface … --mode … --http-port 8081]` | запустить сервер (root/sudo), параметры разово переопределяют конфиг |
| `status [--json]` | конфигурация, прошивка и записи меню |
| `interfaces` | список сетевых интерфейсов с IPv4/MAC |
| `entries list\|add\|remove\|default\|enable\|disable\|rename` | управление меню загрузки (`add linux --kernel … --initrd … --cmdline …`, `add iso --iso …`) |
| `files list\|add\|remove` | файлы в TFTP-корне (ядра, initrd, ISO) |
| `firmware list\|install [ipxe\|pxelinux\|grub2\|all]\|select ID` | установка комплектных загрузчиков и выбор активного |
| `menu [--firmware …] [--mac …]` | напечатать сгенерированное меню |

Тот же CLI доступен из исходников: `python3 -m pxe_studio.cli --help`.

---

## Режимы DHCP

| Режим | Когда использовать | Что делает |
|-------|--------------------|------------|
| **proxyDHCP** (по умолчанию) | В сети уже есть роутер/DHCP-сервер | Не выдаёт IP. Отвечает на PXE-запросы на порту 67 (proxyDHCP OFFER) и на порту 4011 (boot server ACK), сообщая клиенту загрузчик и TFTP-сервер. IP-адрес клиент получает у обычного DHCP. |
| **Полный DHCP** | Сети без DHCP или отдельный изолированный сегмент | Сам раздаёт адреса из пула (шлюз, DNS, маска, время аренды), выдаёт загрузчику PXE-параметры. Должен быть **единственным** DHCP-сервером в сегменте. |
| **Только обнаружение** | Посмотреть, какие компьютеры есть в сети | Только слушает DHCP и пишет в журнал/список компьютеров; ничего не отвечает, загрузка по сети не работает. |

Особенности:

* **UEFI-клиенты** (опция 93 / `PXEClient:Arch:00007` и т.п.) определяются и **пропускаются** —
  сервер только для Legacy BIOS. В полном режиме UEFI-клиент получит IP, но без
  параметров загрузки; в журнале будет пометка.
* **iPXE second stage**: если клиент прислал user-class `iPXE`, вместо файла загрузчика
  ему выдаётся `http://<IP>:<порт>/boot.ipxe` (сценарий меню по HTTP).
* Работа через DHCP-релей (`giaddr`) поддерживается.

---

## Как загрузить Gentoo по сети (уже готово)

В каталоге `data/` уже всё настроено под проводной интерфейс **enp1s0**:

* `data/tftp/gentoo-kernel` — ядро Gentoo Live из официального minimal ISO
  (`install-amd64-minimal-20261220T170102Z.iso`, SHA256 сверена с сайтом Gentoo);
* `data/tftp/gentoo-pxe.igz` — initrd Gentoo Live с добавленным HTTP-загрузчиком
  корневого образа (штатный initrd не умеет качать live-образ по HTTP);
* `data/tftp/gentoo-image.squashfs` — корневая файловая система Gentoo Live (878 МБ);
* `data/tftp/stage3-amd64-openrc.tar.xz` — stage3 OpenRC (266 МБ) для автоустановки
  (отдаётся клиенту локально по HTTP; если его нет — скрипт скачает с distfiles.gentoo.org);
* `data/tftp/gentoo-portage-snapshot.tar.xz` — снимок дерева Portage (49 МБ), чтобы
  автоустановка ставила готовое дерево за секунды без долгой синхронизации;
* `data/tftp/gentoo-install-initramfs.img` и `gentoo-modules-6.18.68.tar.xz` — initramfs
  и модули ядра для уже установленной системы (кладутся на диск при автоустановке);
* активная прошивка — **iPXE**, пункт меню по умолчанию — «Установка Gentoo Linux (PXE)»,
  таймаут 15 секунд; установлены все три загрузчика (iPXE, PXELINUX, GRUB 2);
* интерфейс — **enp1s0**, ему назначен статический адрес **192.168.100.1/24**
  (сервер сам назначит его при запуске через `./run.sh` от root);
* режим DHCP — **полный DHCP**: пул **192.168.100.100–192.168.100.200**,
  маска 255.255.255.0, шлюз 192.168.100.1, DNS 1.1.1.1, аренда 3600 с;
* ядро, initrd и squashfs отдаются по HTTP с адреса `http://192.168.100.1:8081/...`;
* NAT: сервер сам включает `ip_forward` и `MASQUERADE` для `192.168.100.0/24` через
  интерфейс с интернетом (`wlp2s0`) — у клиента в Gentoo сразу есть интернет.

Как это работает:

1. Клиент с включённой сетевой загрузкой (Legacy BIOS) получает по DHCP адрес из пула
   (или от вашего роутера в режиме proxyDHCP) и загрузчик `undionly.kpxe` по TFTP.
2. iPXE перезапрашивает DHCP, получает `boot.ipxe` по HTTP и показывает меню.
3. Пункт «Установка Gentoo Linux (PXE)» загружает ядро и initrd по HTTP, передавая
   параметры `root=live:{http}/files/gentoo-image.squashfs ... ip=dhcp rd.neednet=1 cdroot`.
   Параметр `cdroot` включает автовход `root` на консоли (tty1–tty6), как в официальном ISO.
   В initrd NetworkManager получает IP, busybox `wget` скачивает squashfs в RAM,
   `dmsquash-live-root` монтирует его с overlay в памяти, затем запускается OpenRC.
4. В Gentoo `autoconfig`/`dhcpcd`/NetworkManager автоматически получают адрес
   (поэтому `nodhcp` в cmdline не передаётся), после чего доступны сеть и интернет.

> Важно: ISO нельзя грузить через iPXE `sanboot` — ядро Linux не видит SAN-диск iPXE
> (он доступен только через BIOS INT 13h), поэтому dracut пишет
> `CDLABEL ... does not exist` / `/dev/root does not exist`. Поэтому Gentoo грузится
> как ядро + initrd + squashfs по HTTP.

Требования к компьютеру:

* Legacy BIOS (CSM), загрузка по сети включена, кабель в enp1s0 (напрямую или через
  свитч/роутер);
* **не менее 2 ГБ RAM** (squashfs 878 МБ скачивается в RAM; в QEMU проверено с 2 ГБ,
  комфортно — от 3 ГБ);
* для скачивания stage3 нужен интернет (NAT на сервере уже настроен) или локальное
  зеркало.

После загрузки вы автоматически попадёте в консоль Gentoo Live под `root` (без пароля; если появился `login:`, значит в cmdline нет `cdroot`). Дальнейшая
установка — по официальному руководству: разметка дисков, `stage3`, `emerge` и т.д.
Сервер PXE в этом уже не участвует. Проверить сеть: `ip a`, `ping -c2 1.1.1.1`.

### Автоустановка Gentoo (стирает диск!)

В меню есть отдельный пункт **«Автоустановка Gentoo (СТЕРЕТЬ ДИСК!)»**. Это полностью
автоматическая установка без вопросов:

1. Ждёт сеть и локальный HTTP-сервер PXE Studio.
2. Сам выбирает первый внутренний диск ≥ 4 ГиБ (не USB/не съёмный; можно задать
   явно параметром `autodisk=/dev/sda` в cmdline записи).
3. Стирает его, создаёт GPT: раздел 1 (1 МиБ, BIOS boot для GRUB) + раздел 2 (ext4, `/`).
4. Скачивает `stage3-amd64-openrc.tar.xz` (сначала с PXE-сервера, иначе с distfiles.gentoo.org),
   распаковывает, копирует ядро `gentoo-kernel`, initramfs и модули.
5. Настраивает `fstab` (по UUID), hostname `gentoo`, часовой пояс UTC, `dhcpcd` в автозапуск,
   пароль `root` — **`gentoo`** (можно переопределить `rootpw=...` в cmdline), getty на tty1–tty6
   и ttyS0.
6. Ставит дерево Portage из локального снапшота PXE-сервера (`gentoo-portage-snapshot.tar.xz`)
   и обновляет кэш (`emerge --metadata`), чтобы `emerge` работал сразу после установки.
   Если локального снапшота нет — синхронизирует через `emerge-webrsync` / `emerge --sync`;
   если интернета не было, при первой загрузке сработает `local.d`-скрипт.
7. Ставит GRUB 2 (Legacy BIOS) с пунктом «Gentoo GNU/Linux» и завершает работу.
   После сообщения «УСТАНОВКА GENTOO ЗАВЕРШЕНА!» выполните `reboot` и загрузитесь с диска.
   Лог установки остаётся в live-системе: `/root/pxe-autogentoo.log`.

> Если Gentoo уже установлена старой версией скрипта (без дерева Portage), просто
> выполните в ней `emerge-webrsync` (или `emerge --sync`) — после этого `emerge` заработает.

Пример cmdline записи (как в готовом меню):

```
root=live:{http}/files/gentoo-image.squashfs rd.live.dir=/ rd.live.squashimg=image.squashfs \
ip=dhcp rd.neednet=1 rd.live.overlay.nouserconfirmprompt cdroot vga=791 autogentoo={http}
```

Дополнительные параметры: `autodisk=/dev/nvme0n1`, `rootpw=мойпароль`, `hostname=myhost`.
По умолчанию автоустановка **не** выбрана пунктом меню по умолчанию (чтобы случайно не
стереть диск) — выберите её в меню iPXE/PXELINUX/GRUB или назначьте записью по умолчанию
во вкладке «Записи».

### Автоустановка Debian, Ubuntu, Arch, Mint и FreeBSD (стирает диск!)

В меню добавлены пять полностью автоматических установок (не по умолчанию). Все они
**стирают целевой диск без дополнительных вопросов** — используйте только на тестовых
или предназначенных для переустановки машинах. Загрузчики и ядра лежат в `data/tftp/`
как файлы верхнего уровня, шаблоны ответов — в `autoinstall/`, файлы ответов отдаются
по HTTP из `data/tftp/`.

| Пункт меню | Установщик | Что стирает | Учётные записи | Требования |
|---|---|---|---|---|
| Автоустановка Debian 13 (СТЕРЕТЬ ДИСК!) | netboot d-i + preseed | `/dev/sda` | `root` / `pxe`, `pxe` / `pxe` (sudo) | сеть до `deb.debian.org` |
| Автоустановка Ubuntu Server 26.04 (СТЕРЕТЬ ДИСК, 6+ ГБ ОЗУ!) | live-server ISO + cloud-init autoinstall | самый большой диск | `pxe` / `pxe` (sudo без пароля); root заблокирован | 6+ ГБ ОЗУ (ISO скачивается в RAM) |
| Автоустановка Arch Linux (СТЕРЕТЬ ДИСК, 4+ ГБ ОЗУ!) | archiso + `arch-install.sh` | самый большой неразъёмный диск | `root` / `pxe` (или `rootpw=`), `pxe` / `pxe` (wheel, sudo) | 4+ ГБ ОЗУ, сеть до зеркал Arch |
| Автоустановка Linux Mint 27 (СТЕРЕТЬ ДИСК, 6+ ГБ ОЗУ!) | casper + патченый initrd + live-installer | самый большой неразъёмный диск | `root` / `pxe` (или `mintpass=`), `pxe` / `pxe` (или `mintuser=`) | 6+ ГБ ОЗУ (ISO скачивается в RAM) |
| Автоустановка FreeBSD 15.2 (СТЕРЕТЬ ДИСК, ~1.5+ ГБ ОЗУ!) | `bsdinstall` + `/etc/installerconfig` | первый реальный диск (кроме `md0`) | `root` / `pxe`, `pxe` / `pxe` (wheel) | ~1.5 ГБ ОЗУ (root-образ в памяти), сеть не требуется |

**Debian 13 (trixie).** Ядро `debian-linux` и initrd `debian-initrd.gz` загружаются по
TFTP, установщик получает preseed `debian-preseed.cfg` по HTTP:
`auto=true priority=critical url={http}/files/debian-preseed.cfg ip=dhcp ---`.
Ставит стандартную систему + `ssh-server`, `sudo`, `curl`, `ca-certificates`, UTC,
раскладку us, hostname `debian-auto`. Целевой диск в preseed жёстко задан как `/dev/sda`
(`partman-auto/disk`) — для другого диска поправьте `autoinstall/debian-preseed.cfg` и
скопируйте его в `data/tftp/debian-preseed.cfg`.

**Ubuntu Server 26.04.1 LTS.** Загружаются `ubuntu-vmlinuz` и `ubuntu-initrd`, полный ISO
`ubuntu-26.04.1-live-server-amd64.iso` передаётся параметром `iso-url=`, cloud-init берёт
`user-data` и `meta-data` с `{http}/files/` (`ds=nocloud-net;s={http}/files/`).
Авторазметка `direct` выбирает самый большой диск, создаётся пользователь `pxe` с
паролем `pxe` и `NOPASSWD` sudo, включён SSH, после установки — перезагрузка. ISO
целиком загружается в RAM, поэтому нужно не менее ~6 ГБ ОЗУ.

**Arch Linux (rolling).** Загружаются `arch-vmlinuz-linux`, `arch-initramfs-linux.img` и
`arch-airootfs.sfs`; archiso получает корень по HTTP и запускает `arch-install.sh` из
`/files/`. Скрипт ставит GPT (BIOS boot 1 МиБ + ESP 1 ГиБ + ext4 `/`), `pacstrap` с
`base`, `linux`, `linux-firmware`, `intel-ucode`, `amd-ucode`, `grub`, `efibootmgr`,
`dosfstools`, `NetworkManager`, `openssh`, `sudo`, настраивает GRUB (UEFI или BIOS),
локаль `en_US.UTF-8`, UTC, hostname `arch-auto`, включает `NetworkManager` и `sshd`.
Лог — `/tmp/arch-autoinstall.log`. Параметры cmdline: `targetdisk=/dev/nvme0n1`,
`rootpw=...`, `hostname=...`. Из-за особенностей HTTP-сервера (только имена файлов
верхнего уровня) `archiso_http_srv` использует обходной путь с query:
`archiso_http_srv={http}/files/arch-airootfs.sfs?x=` и `archiso_http_spc=75%`.

**Linux Mint 27 (Cinnamon).** Обычный casper-initrd Mint не запускает установку без
графического инсталлятора, поэтому `mint-initrd.lz` собран скриптом
`scripts/build-mint-initrd.py`: в основной cpio-архив добавлены casper-хук
`casper-bottom/61pxe_mint_autoinstall` (в конец `ORDER`) и headless-драйвер
`/opt/pxe-mint-autoinstall/mint-installer.py`. При наличии `mint-autoinstall` в cmdline
хук создаёт systemd-сервис, отключает display-manager и запускает установку через
настоящий `/usr/lib/live-installer/installer.py` с заменённым модулем `partitioning`
(разметка GPT: FAT32 ESP, ext4 `/`, в BIOS дополнительно 1 МиБ `bios_grub`). Ядро
`mint-vmlinuz` и полный ISO `linuxmint-27-cinnamon-64bit.iso` также загружаются по
HTTP (`iso-url=`, нужно ~6 ГБ ОЗУ). Лог — `/var/log/pxe-mint-autoinstall.log`.
Параметры cmdline: `mintdisk=/dev/sda` (по умолчанию самый большой неразъёмный диск),
`mintuser=pxe`, `mintpass=pxe` (пароль пользователя и root), `minthost=linuxmint-auto`,
`mintlang=en_US`, `minttz=Etc/UTC`, `mintswap=0` (отключить swap-файл),
`mintpower=reboot` или `mintpower=poweroff`.

Пересобрать `mint-initrd.lz` после изменения `autoinstall/mint-installer.py` или
`autoinstall/mint-hook.sh` (нужен `zstd` в PATH):

```bash
python3 scripts/build-mint-initrd.py     /path/to/original/linuxmint-initrd.lz data/tftp/mint-initrd.lz
```

**FreeBSD 15.2.** Готовый ISO `freebsd-15.2-autoinstall.iso` (~437 МБ) — компактный
загрузочный ISO: снаружи только `/boot` с ядром, загрузчиком и сжатым корневым
ISO-образом `root.img.gz`. Загрузчик (`loader.conf`) заранее загружает его в память
как `md0` (`mdroot_load="YES"`, `mdroot_type="md_image"`,
`mdroot_name="/boot/root.img"`, `vfs.root.mountfrom="cd9660:/dev/md0"`,
`vfs.root.mountfrom.options="ro"`), поэтому после старта ядра система не зависит от
виртуального CD BIOS/iPXE sanboot (иначе возможен `mountroot: waiting for device
/dev/iso9660/15_2_RELEASE_AMD64_BO...`, error 19). Внутри `root.img` — полный корень
live-среды с `/etc/installerconfig` и `/usr/freebsd-dist/` (`MANIFEST`, `kernel.txz`,
`base.txz`, SHA-256 сверены с `MANIFEST`), поэтому `bsdinstall` работает офлайн без
интерактивного выбора зеркала. `/etc/installerconfig` сам выбирает первый реальный
диск из `sysctl kern.disks` (пропуская `md*`, `cd*`, `acd*`, `fd*`, `sg*`) и запускает
`scriptedpart <диск>`: диск стирается, создаются `root` / `pxe` и `pxe` / `pxe` (входит
в `wheel`), hostname `pxe-freebsd`, DHCP, `sshd` с разрешённым входом по паролю.
Нужно ~1.5+ ГБ ОЗУ (несжатый `root.img` ~805 МБ находится в памяти как `md0`).
ISO содержит El Torito-записи BIOS и UEFI.

> **Про `;` в cmdline.** iPXE и PXELINUX передают аргументы ядру как есть (iPXE режет
> команду только по пробелам, а `;` считает разделителем команд только отдельным
> токеном), поэтому в меню Ubuntu хранится обычный `ds=nocloud-net;s=...`. GRUB 2
> трактует неэкранированный `;` как разделитель команд, поэтому `bootmenu.generate_grub2`
> экранирует его как `\;` при генерации `grub/grub.cfg` и `grub/grub-uefi.cfg`.

### TempOS — попробовать систему, не трогая диск

Отдельный пункт меню **«TempOS — попробовать систему (данные на сервере)»** запускает
тот же Gentoo Live по сети, но **диск компьютера не изменяется вообще** — ни разделы, ни
загрузчик. Все изменения (файлы, установленные пакеты, настройки, даже
`/etc/inittab` после первого запуска) сохраняются на сервере PXE Studio в образе
`data/tempos/<MAC>/overlay.img` (разреженный ext4 на 8 ГиБ, создаётся автоматически
при первой загрузке с этого MAC).

Как это устроено:

* на сервере каталог `data/tempos` экспортируется по **NFS** (v3, rw, `no_root_squash`,
  `insecure`) для сети из настроек (и для `10.0.2.0/24` / `127.0.0.0/8` для тестов в QEMU);
  блок в `/etc/exports` помечен `# BEGIN/END PXE Studio TempOS` и обновляется сам;
* initrd при загрузке с `tempos=1` запрашивает у сервера
  `GET /tempos/prepare?mac=<MAC>` (сервер создаёт `overlay.img`, если его ещё нет),
  монтирует NFS в `/run/tempos`, подключает образ через `losetup /dev/loop0` и передаёт
  его dracut как `rd.overlay=/dev/loop0:/upper`; squashfs остаётся только для чтения;
* ядро монтирует overlayfs: `lowerdir` — Gentoo Live, `upperdir` — `upper` внутри образа на
  сервере; локальные диски клиента никто не открывает на запись;
* после автоматического входа `root` на `tty1` запускается оконный интерфейс TempOS
  (`initrd-assets/tempos-ui.py`, встраивается в initrd как `/root/tempos-ui.py`):
  рабочий стол с иконками, перетаскиваемые окна, кнопка «Пуск», часы, «Терминал»
  (выполняет команды от root в live-системе), «О системе», справка. Клавиши:
  `F1` — справка, `F2` — терминал, `F3` — «О системе», `Ctrl+Q` — выйти в консоль.
  Мышь работает через `/dev/input/mice`, клавиатура — через `tty1`.
* во встроенном ядре Gentoo Live не включён `CONFIG_FB_DEVICE`, поэтому `/dev/fb0`
  может отсутствовать. Интерфейс это учитывает: если `/dev/fb0` нет, он берёт адрес и
  режим кадрового буфера из сообщений `vesafb` в `dmesg` и рисует через `/dev/mem`
  (для этого в cmdline TempOS добавлен параметр **`iomem=relaxed`**).

Включить/выключить запись TempOS и удалить сохранённый образ любого компьютера можно
во вкладке **«Настройки»** → карточка «TempOS». Там же видно, активен ли NFS-экспорт
(для него нужен запуск сервера от root). Чтобы «сбросить» компьютер к чистой системе,
удалите его образ — при следующей загрузке TempOS создаст новый.

> Требования к клиенту: Legacy BIOS, ~2,5 ГиБ ОЗУ (squashfs 878 МБ скачивается в RAM,
> как и в обычном Gentoo Live) и сеть до сервера. Порты сервера: HTTP 8081, NFS 2049
> (плюс rpcbind/mountd). Если в сети есть файрвол, откройте их для клиента.

Пример cmdline записи TempOS:

```
root=live:{http}/files/gentoo-image.squashfs rd.live.dir=/ rd.live.squashimg=image.squashfs \
ip=dhcp rd.neednet=1 rd.live.overlay.nouserconfirmprompt cdroot vga=791 tempos=1 \
rd.overlay=/dev/loop0:/upper iomem=relaxed
```

Исходники для сборки initrd (патч-хуки, UI, шрифт) лежат в `initrd-assets/`; готовый
initrd — `data/tftp/gentoo-pxe.igz` (при обновлении: распакуйте, положите файлы из
`initrd-assets/` в `.tmpos/main/...`, соберите `cpio` и сожмите `xz --check=crc32`
одним потоком, иначе встроенный XZ-декодер ядра не распакует initramfs).

### TempOS: сетевой SSD (iSCSI) для любых ОС

Кроме overlay-режима Gentoo Live, TempOS умеет отдавать каждому компьютеру **сетевой
SSD** — виртуальный блок-диск на сервере (`data/tempos/<MAC>/ssd.img`, разреженный ext4
на 16 ГиБ с меткой `TEMPOSSSD`). Диск экспортируется по **iSCSI** (TCP-порт **3260**):

* портал: `<IP сервера>:3260`
* цель (IQN): `iqn.2026-12.pxe-studio:<MAC без двоеточий>` (сервер также понимает IQN с
  MAC через двоеточия/дефисы, поэтому работает `iqn.2026-12.pxe-studio:${net0/mac}` из iPXE)
* LUN: 0, блок 512 байт; реализация — `pxe_studio/iscsi.py` (чистый Python, без внешних
  зависимостей): INQUIRY/VPD, READ/WRITE CAPACITY, READ/WRITE(6/10/16), SYNCHRONIZE CACHE,
  R2T и немедленная запись данных.

Как пользоваться:

* **TempOS (Gentoo Live)** при загрузке автоматически запрашивает `/tempos/ssd?mac=...`,
  запускает `iscsid` и подключает iSCSI-диск; он появляется как `/dev/tempos-ssd`, а если
  на нём метка `TEMPOSSSD` — монтируется в `/mnt/ssd`. Диск общий для всех профилей TempOS
  на этом MAC.
* **Другие ОС**: в меню есть пункт **«TempOS — загрузить ОС с сетевого SSD (iSCSI)»**
  (тип записи `TempOS SSD`, работает через iPXE `sanboot iscsi:...`). На сетевой SSD можно
  поставить Windows или Linux с обычного установочного ISO, а затем загружаться с него без
  локального диска. Чтобы подключить SSD из установщика/системы:
  * Linux (open-iscsi): `iscsiadm -m node -o new -T iqn.2026-12.pxe-studio:<MAC> -p <IP>:3260 && iscsiadm -m node -T iqn.2026-12.pxe-studio:<MAC> -p <IP>:3260 --login`
    (затем `lsblk`, `mkfs.ext4`, `mount` или установка ОС на появившийся `/dev/sdX`);
  * Windows: «iSCSI Initiator» / `iscsicli QAddTarget <IQN> <IP>:3260` → подключить диск
    в «Управлении дисками» (или указать как диск установки).
* В «Настройках» → карточка TempOS показываются все сетевые SSD (занято/размер, IQN),
  кнопка добавления/выключения пункта загрузки с SSD и удаление диска.

### TempOS Облако — установка ОС в iSCSI со сбросом через 1 час

Специальный «облачный» режим TempOS: каждому компьютеру выдаётся временный iSCSI-диск
(16 ГиБ, `data/tempos/<MAC>/cloud.img`) и отдельный overlay (`overlay-cloud.img`).
Таймер (**1 час = 3600 с**, `tempos_cloud_ttl` в `config.json`) запускается при первом
обращении к облачному диску и **не продлевается**: сервер раз в 5 секунд проверяет срок,
закрывает активные iSCSI-сессии и полностью удаляет образы — вся система на iSCSI и
облачный overlay стираются. При следующем обращении создаётся новый чистый диск с новым
таймером.

В «Настройках» → TempOS есть блок «Облачная установка ОС в iSCSI (сброс через 1 час)»:
кнопка включения/выключения режима, список активных облачных систем с обратным отсчётом
и кнопка «Стереть сейчас». При включении в меню добавляются два пункта:

* **«TempOS Облако — установка ОС на iSCSI (сброс через 1 час)»** — TempOS Live
  (`tempos=1 tempos_cloud=1 tempos_profile=cloud`), автоматически подключает облачный
  SSD как `/dev/tempos-ssd` → `/mnt/ssd`; сюда можно установить ОС или работать в Live;
* **«TempOS Облако — загрузить ОС с iSCSI (сброс через 1 час)»** — пункт типа
  `TempOS SSD` с флагом `cloud`: iPXE `sanboot iscsi:<IP>::::iqn.2026-12.pxe-studio:cloud:${net0/mac}`,
  загружает установленную на облачном диске ОС (пока не истёк час).

Облачная iSCSI-цель: `iqn.2026-12.pxe-studio:cloud:<MAC>`, портал `<IP>:3260`, LUN 0.
API: `GET /tempos/cloud?mac=<MAC>` (создаёт/возвращает env с `TEMPOS_CLOUD_EXPIRES`),
`POST /api/tempos/cloud/enable`, `POST /api/tempos/cloud/reset`. В окне «О системе»
TempOS показывает оставшееся время до автоматического стирания.

### TempOS Live: другие Linux-образы (squashfs rootfs)

В «Настройках» → TempOS можно добавить профиль другой ОС: загрузите во вкладке «Файлы»
squashfs-образ корневой файловой системы (`.squashfs`/`.sqfs`/`.img`), укажите название и
нажмите «Добавить профиль». Появится пункт меню **«TempOS Live — <название>»**, который
грузит этот rootfs тем же ядром `gentoo-kernel` и initrd `gentoo-pxe.igz`:

```
root=live:{http}/files/<файл> rd.live.dir=/ rd.live.squashimg=image.squashfs \
ip=dhcp rd.neednet=1 rd.live.overlay.nouserconfirmprompt cdroot vga=791 \
tempos=1 tempos_profile=<профиль> tempos_ui=0 rd.overlay=/dev/loop0:/upper iomem=relaxed
```

Для каждого MAC и профиля создаётся отдельный overlay на сервере
(`data/tempos/<MAC>/overlay-<профиль>.img`), поэтому изменения разных ОС не смешиваются.
Оконный интерфейс TempOS для таких профилей отключается (`tempos_ui=0`), так как он
рассчитан на Gentoo Live с Python 3.14. Rootfs должен быть собран под x86_64 и уметь
работать с ядром 6.18.68 (модули ядра для оборудования загружаются из initrd при старте).

### UEFI x86_64 и переключатель BIOS ↔ UEFI

Сервер поддерживает **Legacy BIOS и UEFI x86_64**. В «Настройках» → «Сеть» есть переключатель
**«Платформа загрузки»**: `BIOS + UEFI (авто)`, `Только UEFI`, `Только Legacy BIOS`.
В авто-режиме архитектура определяется по DHCP option 93 (`00:07`/`00:09` — UEFI x64,
`00:00` — BIOS):

* Legacy BIOS PXE получает `undionly.kpxe` / `pxelinux.0` / `grub/i386-pc/core.0`;
* UEFI PXE получает **`ipxe.efi`** (собран из исходников iPXE с iSCSI sanboot) или
  **`grubx64.efi`** (если активная прошивка GRUB 2);
* для UEFI генерируется отдельный `grub/grub-uefi.cfg` (ядра и initrd по HTTP),
  `grubx64.efi` пересобирается при установке прошивки через `grub-mkstandalone` с текущим
  IP сервера (или берётся из `vendor/uefi/grubx64.efi`).

**Автоустановка Gentoo** определяет `/sys/firmware/efi`: в UEFI создаётся GPT с ESP
(FAT32, 512 МиБ, флаг `EFI System`) + ext4 root, fstab получает `/boot/efi`, GRUB ставится
`--target=x86_64-efi --removable --no-nvram` (файл `EFI/BOOT/BOOTX64.EFI`), cmdline без `vga=791`.
В BIOS остаётся GPT BIOS boot + `grub-install --target=i386-pc`.

**TempOS UI** на UEFI использует `efifb`: если `/dev/fb0` отсутствует, интерфейс парсит
`efifb: mode is ...` и `efifb: framebuffer at 0x...` из `dmesg` (как и `vesafb` в BIOS)
и рисует через `/dev/mem` (`iomem=relaxed`).

### Снапшоты и золотые образы iSCSI (Copy-on-Write)

* **Золотой образ (base)** — read-only raw-образ в `data/tempos/bases/<slug>.img`.
* Нажатие **«Сделать снапшот»** у SSD превращает текущее состояние в эталон, а диск
  компьютера переводится на компактный CoW-слой: `ssd.json`, `ssd.delta` (sparse) и
  битовая карта `ssd.delta.map` (блоки 64 КиБ). Для raw-диска это мгновенный `rename`,
  без копирования 16 ГиБ; для уже CoW-диска текущее состояние материализуется в новый эталон.
* **«Сбросить к эталону»** — удаляет delta и подключает выбранный base (мгновенный откат).
  Один эталон можно назначить сразу многим MAC — каждый получает свой пустой delta-слой.
* **«Удалить эталон»** запрещено, пока он используется хотя бы одним компьютером.
* **Размер SSD** выбирается в UI (8/16/32/64/128 ГиБ) при пересоздании диска и задаётся
  по умолчанию для новых SSD (sparse-файлы, место расходуется по мере записи).
* **LUN 1 — виртуальный CD-ROM**: в строке SSD выбирается ISO из TFTP-корня; на
  `iqn.2026-12.pxe-studio:<MAC>` появляется read-only CD-ROM (LUN 1) с образом.
* **CHAP-аутентификация**: в настройках TempOS кнопка «Включить CHAP» генерирует пароль
  (логин `tempos`); TempOS/iPXE получают его автоматически, остальные инициаторы должны
  указать `CHAP_N/CHAP_R` (Linux `iscsiadm -o update -n node.session.auth.authmethod -v CHAP ...`).

### Установка Windows по сети (wimboot + sanhook iSCSI)

В `vendor/wimboot/wimboot` и `data/tftp/wimboot` лежит wimboot. В редакторе записей появился
тип **«Windows wimboot»**: укажите `boot.wim`, `BCD`, `boot.sdi` (и опционально `bootmgr`),
предварительно загрузив их из ISO Windows во вкладку «Файлы». iPXE:

```
sanhook --drive 0x80 iscsi:<IP>::::iqn.2026-12.pxe-studio:${net0/mac}
kernel http://<IP>:8081/files/wimboot
initrd --name boot.wim http://<IP>:8081/files/boot.wim
initrd --name BCD http://<IP>:8081/files/BCD
initrd --name boot.sdi http://<IP>:8081/files/boot.sdi
boot
```

`sanhook` подключает сетевой SSD как дополнительный диск, WinPE/установщик Windows видит его
как обычный диск; после установки ОС загружается пунктом «TempOS SSD» (`sanboot iscsi`).

### Профили хостов и netconsole

* **Профиль хоста**: в «Компьютерах» раскройте компьютер и выберите пункт меню в поле
  «Профиль загрузки хоста». Для этого MAC сервер отдаёт iPXE-меню с автоматическим
  `goto bootN` (без таймера и меню), а для PXELINUX создаёт `pxelinux.cfg/01-<MAC>`.
  Неизвестные MAC получают общее меню.
* **Netconsole**: сервер слушает UDP-порт **6666** (настраивается `netconsole_port`) и
  показывает логи ядра Linux клиентов в реальном времени в разделе «Журнал» → «Netconsole».
  На клиенте добавьте в cmdline:
  `netconsole=6666@<IP-клиента>/<iface>,6666@<IP-сервера>/<MAC-сервера>`.

### Песочница: виртуальный ПК в браузере

В меню слева появился раздел **«Песочница»** — это полноценный виртуальный ПК на
QEMU/KVM, экран которого транслируется прямо в веб-интерфейс (без VNC и сторонних
клиентов):

* **Запуск в один клик.** Выберите любую включённую Linux-запись (TempOS, Gentoo Live
  или профиль другой ОС), объём памяти (1,5–4 ГБ) и нажмите «Запустить». QEMU грузит
  то же ядро и initrd напрямую из TFTP-корня с тем же cmdline, что и сетевые клиенты;
  `{http}`/`{server}`/`{port}` автоматически заменяются на `10.0.2.2:<порт сервера>`.
* **Изолированная сеть QEMU (slirp).** Гость выходит наружу через встроенный NAT и
  видит сервер как `10.0.2.2`, поэтому HTTP-раздача, NFS-overlay TempOS и iSCSI-цель
  работают без моста и без изменения настроек `enp1s0`. У песочницы **свой MAC
  `52:54:00:53:41:4e`** и свой overlay в `data/tempos/` — реальные компьютеры и их
  данные не затрагиваются.
* **Экран в реальном времени.** Сервер через QMP снимает framebuffer QEMU
  (`screendump`), конвертирует PPM → PNG на чистом Python (zlib) и отдаёт кадры с
  частотой ~3 к/с; в интерфейсе видны разрешение и статус ВМ.
* **Клавиатура и мышь.** Кликните по экрану — фокус перейдёт виртуальному ПК.
  Ввод передаётся по физическим кодам клавиш (`KeyboardEvent.code` → QKeyCode QEMU),
  поэтому работает при любой раскладке хоста; поддерживаются Ctrl/Alt/Shift/Meta,
  стрелки, F1–F12, Numpad, Delete/Home/End/PgUp/PgDn, Tab, Enter.
  Мышь — USB-планшет (`usb-tablet`) с абсолютными координатами: клики, правая кнопка,
  перетаскивание и колесо. Кнопка «Во весь экран» разворачивает экран ВМ.
* **Управление ВМ.** «Перезагрузить» (QMP `system_reset`), «Остановить» (корректный
  `quit` QEMU), при остановке сервера ВМ также завершается. Песочница одна на сервер;
  при повторном запуске предыдущая ВМ останавливается.
* **Требования.** `qemu-system-x86_64` в `PATH`; `/dev/kvm` — для KVM (иначе TCG).
  В `data/sandbox/` хранятся QMP-сокет и лог QEMU (`qemu.log`).
* **API:** `POST /api/sandbox/start` (`entry_id`, `mem_mb`), `POST /api/sandbox/stop`,
  `POST /api/sandbox/reset`, `POST /api/sandbox/key` (`code`, `key`, `mods`),
  `POST /api/sandbox/mouse` (`action`, `x`, `y`, `button`), `GET /api/sandbox/screen`
  (PNG), статус — в `GET /api/state` → `sandbox`.

### PXE-сервер на RTOS (FreeRTOS)

В меню слева есть раздел **«RTOS-сервер»** — это не Python-сервис, а отдельный
самостоятельный PXE-сервер, написанный на C и работающий на ядре реального времени
**FreeRTOS** поверх **FreeRTOS+TCP** на **ARM Cortex-M3** (плата MPS2-AN385 / QEMU
`mps2-an385`, сетевой контроллер SMSC LAN9118). Он собирается из исходников
скриптом `scripts/build-rtos.sh`: клонируются закреплённые коммиты FreeRTOS-Kernel и
FreeRTOS-Plus-TCP в `rtos/.deps` (если сети нет — берутся из `~/.cache/...`), затем
`arm-none-eabi-gcc` компилирует ядро, стек TCP/IP и сервисы в один образ
`data/rtos/pxe-rtos.elf` (~1,6 МБ, влезает во flash MPS2 4 МБ).

* **Сервисы на микроконтроллере:** DHCP-сервер (UDP/67, статический пул
  `192.168.50.100–131`, опции 1/3/6/15/51/54/66/67), TFTP-сервер (UDP/69, RRQ,
  `blksize`/`tsize`/OACK, повторы, эфемерный порт на передачу) и HTTP-сервер
  (TCP/80, статус-страница и файлы). Сервер имеет адрес `192.168.50.1/24` и MAC
  `02:50:58:45:52:54` — это отдельная сеть, не затрагивающая `enp1s0` и DHCP PXE Studio.
* **Вшитые в прошивку файлы:** `undionly.kpxe` (iPXE BIOS), `ipxe.efi` (iPXE UEFI),
  скрипт `pxe-rtos.ipxe`, демо-ядро `rtos-demo.elf` (multiboot x86) и UEFI-демо
  `rtos-demo.efi` (PE32+ EFI application). Они лежат в `.rodata` через `.incbin`,
  поэтому серверу не нужна файловая система.
* **Выбор загрузчика в DHCP:** обычный PXE/BIOS-клиент получает `undionly.kpxe`,
  UEFI-клиент (option 93 = 7/9) — `ipxe.efi`, а iPXE (option 77 = `iPXE`) — скрипт
  `pxe-rtos.ipxe`. Скрипт по HTTP скачивает демо-ядро с этого же микроконтроллера:
  BIOS-клиент запускает `rtos-demo.elf` (multiboot), UEFI-клиент — `rtos-demo.efi`.
* **Демо-клиент в браузере:** кнопка «Запустить клиент» поднимает
  `qemu-system-x86_64` с PXE-ROM (`-boot n`) в изолированном виртуальном L2-сегменте
  (`-netdev socket,listen/connect=127.0.0.1:<порт>`, без моста и root). Экран клиента
  снимается через QMP и транслируется в UI (~3 к/с), как в «Песочнице». Платформа —
  Legacy BIOS или UEFI (OVMF). Цепочка: PXE ROM → DHCP → TFTP (iPXE) → HTTP (демо) →
  цветной экран демо-ядра.
* **Консоль RTOS-сервера:** последовательный порт UART0 (QEMU `-serial file:`) выводится
  в UI в реальном времени: баннер с версией FreeRTOS, `[net] link up`, `[dhcp]`,
  `[tftp]`, `[http]` и `[rtos] READY`.
* **Nucleus Plus** (Mentor Graphics / Siemens) — проприетарная RTOS. В репозитории
  `arm7star/NucleusPlus` лежит только BSP/пример приложения (`application/`,
  `board/`, `cpu/`) и готовый `SMDK2440.bin`; каталог `src/` содержит лишь
  `Makefile` и `README.txt` со списком ~70 файлов ядра, которых в репозитории нет.
  Сборка падает на `#include "nucleus.h"`, поэтому собрать Nucleus Plus из этого
  репозитория невозможно; вариант с ним не реализован.
* **Файлы:** исходники — `rtos/src/*.c` (сервисы и main), `rtos/config/` (конфиги
  FreeRTOS/FreeRTOS+TCP), `rtos/board/` (startup, syscalls, linker, CMSIS),
  `rtos/demo/` (multiboot и UEFI демо), `rtos/assets/pxe-rtos.ipxe`;
  сборка — `scripts/build-rtos.sh`; менеджер — `pxe_studio/rtos.py`; результат —
  `data/rtos/pxe-rtos.elf` и `build.json` (коммиты ядер, sha256, размеры ассетов).
* **Пункт в меню загрузки PXE Studio:** в «Загрузочных записях» есть тип
  **«FreeRTOS»** (запись «FreeRTOS x86 — загрузка ядра» добавлена в меню). При
  сборке `rtos-x86.elf` и `rtos-demo.efi` публикуются в TFTP-корень
  (`data/tftp/`), а `boot.ipxe` получает пункт: BIOS-клиент грузит
  `rtos-x86.elf` — настоящее ядро FreeRTOS, собранное под 32-битный x86
  (собственный порт: GDT/IDT, PIC, PIT 100 Гц, вытесняющие задачи, heap_4),
  UEFI-клиент — `rtos-demo.efi` (`chain`). В GRUB 2 используется `multiboot` /
  `chainloader`; в PXELINUX пункт пропускается (нет `mboot.c32`).
* **Сеть в FreeRTOS x86:** в образ встроены **FreeRTOS+TCP** и опросный драйвер
  Intel 82540EM (**e1000**, MMIO + PCI, RX/TX-кольца). После загрузки ядро
  получает адрес по **DHCP**, поднимает ICMP (отвечает на ping и умеет `ping`),
  а затем автоматически проверяет сервер: скачивает `pxe-rtos.ipxe` (или
  `boot.ipxe`) по **TFTP/69** и делает **HTTP GET /** (порт 80 для RTOS-сервера
  или 8081 для основного PXE Studio). Результаты видны на экране статуса
  (строки `NET` и `DIAG`), дублируются в COM1 и доступны в консоли. Если e1000
  нет, ядро продолжает работать офлайн. Исходники x86-порта — `rtos/x86/`
  (`boot.S`, `port.c`, `port_asm.S`, `portmacro.h`, `e1000.c`, `netdiag.c`,
  `FreeRTOSConfig.h`, `FreeRTOSIPConfig.h`, `main.c`, `link.ld`).
* **Консоль FreeRTOS (клавиша C):** на экране статуса нажмите **C** (клавиатура
  PS/2 или COM1) — откроется стандартный экран-баннер FreeRTOS и интерактивная
  оболочка `freertos> ` с реальными возможностями ядра: `help`, `tasks` (список
  задач через `uxTaskGetSystemState`: состояние, приоритет, запас стека по
  high-water mark), `mem` (heap_4: всего/свободно/минимум, задачи, тики),
  `heap` (самотест: выделить 24 блока, проверить/освободить, проверить утечки),
  `bench` (1 МиБ fill + CRC32 с замером тиков), `load on|off` (создать/удалить
  фоновую задачу-нагрузку и увидеть её в `tasks`), `net` (e1000: link, MAC,
  DHCP-адрес, маска, шлюз, DNS, счётчики RX/TX/drop, последние TFTP/HTTP),
  `diag` (повторить TFTP+HTTP-проверку), `ping <a.b.c.d>` (4 ICMP echo через
  FreeRTOS+TCP), `uptime`, `ver`, `clear`, `exit`; Esc возвращает на экран
  статуса. Ввод дублируется в COM1.
* **API:** `GET /api/rtos` (полный статус + консоль), `POST /api/rtos/start|stop`,
  `POST /api/rtos/build`, `GET /api/rtos/build`, `POST /api/rtos/client/start`
  (`{"platform": "bios"|"uefi"}`), `POST /api/rtos/client/stop|reset`,
  `GET /api/rtos/screen` (PNG); краткий статус — в `GET /api/state` → `rtos`.

### Почему «VGA-разрешение» и как его поднять

В ядре Gentoo Live (`gentoo-kernel`) нет DRM/KMS-драйверов (`CONFIG_DRM` не включён) — только
простой VGA/VESA framebuffer, поэтому по умолчанию консоль низкого разрешения. В cmdline
добавлен параметр **`vga=791`**: ядро включает VESA-режим 1024×768 (в журнале видно
`vesafb: mode is 1024x768x16`). Можно поставить `vga=788` (800×600) или `vga=792`
(1280×1024), если монитор/BIOS поддерживает; для установленной системы тот же `vga=791`
прописан в `grub.cfg`. Полноценное разрешение с KMS появится только с ядром, где включён DRM
(например, после `emerge sys-kernel/gentoo-kernel` в установленной Gentoo).

### Если enp1s0 подключён к существующей сети с роутером

По умолчанию enp1s0 настроен как отдельный сегмент 192.168.100.0/24 с полным DHCP.
Если же enp1s0 воткнут в обычную сеть, где уже раздаёт адреса роутер (192.168.x.x),
откройте **«Настройки»** и либо:

* выберите режим **proxyDHCP** и укажите в поле «IP-адрес сервера на этом интерфейсе»
  адрес из вашей сети (например, `192.168.1.50/24` — он будет назначен на enp1s0),
  либо
* оставьте enp1s0 без изменений: выберите интерфейс, впишите его текущий адрес в
  формате CIDR, режим **proxyDHCP** (если на enp1s0 уже есть адрес от роутера — он
  подставится сам при выборе интерфейса).

### Интерфейс, IP-адрес и куда идут файлы

Вся раздача (DHCP, TFTP, HTTP-меню, ядро, initrd и squashfs) привязана к выбранному в «Настройках»
интерфейсу:

* **Сетевой интерфейс** — например, `enp1s0`. DHCP-сервер слушает именно его
  (`SO_BINDTODEVICE`), а ссылки в меню строятся по его IP-адресу.
* **IP-адрес сервера на этом интерфейсе (CIDR)** — адрес, по которому клиенты получают
  меню и файлы (`http://<IP>:<порт>/files/...`). Если на интерфейсе ещё нет этого адреса,
  сервер назначит его сам при сохранении настроек и при запуске (нужны права root;
  старый адрес интерфейса заменяется новым). Пустое поле — адрес не менять.
* Кнопка **«Заполнить по выбранному интерфейсу»** подставляет IP/маску по введённому
  или текущему адресу интерфейса и предлагает пул/шлюз внутри той же подсети
  (для «голого» интерфейса без IPv4 — `192.168.100.1/24` и пул `.100–.200`).
* После сохранения конфиги меню (`boot.ipxe`, `pxelinux.cfg/default`, `grub/grub.cfg`)
  перегенерируются с новым адресом, а DHCP/TFTP перезапускаются.

Сменить интерфейс можно в любой момент: «Настройки» → «Сетевой интерфейс» → при
необходимости поправьте IP → «Сохранить и применить».

### Другие прошивки

* **PXELINUX** и **GRUB 2** тоже умеют грузить Gentoo: ядро и initrd передаются по TFTP,
  а squashfs скачивается уже из загруженного initrd по HTTP. Переключить прошивку:
  вкладка **«Прошивка»** → кнопка «Выбрать» (DHCP перезапустится автоматически).
* В адресах внутри cmdline можно писать `{http}` (`http://<IP>:<порт>`), `{server}`
  (IP) и `{port}` — они подставляются при генерации меню под выбранный интерфейс.
  Поэтому при смене интерфейса/IP перегенерированные конфиги остаются рабочими.
* ISO-записи (через `sanboot` в iPXE или `memdisk` в PXELINUX/GRUB 2) подходят для
  образов, которым не нужен их собственный носитель после старта ядра (memtest и т.п.);
  для полноценных Live-дистрибутивов используйте ядро + initrd + squashfs.

### Как обновить Gentoo

1. Скачайте новый `install-amd64-minimal-*.iso` с
   <https://distfiles.gentoo.org/releases/amd64/autobuilds/current-install-amd64-minimal/>
   и сверьте SHA256.
2. Извлеките из ISO `boot/gentoo` (ядро), `boot/gentoo.igz` (initrd) и
   `image.squashfs` (корневой образ) — например, `7z e -so <iso> <путь> > файл`.
3. В `boot/gentoo.igz` нужно добавить поддержку `root=live:http://...`: hooks
   `var/lib/dracut/hooks/cmdline/30-parse-dmsquash-live.sh` (case `live:http://*`) и
   `var/lib/dracut/hooks/initqueue/settled/zz-http-live.sh` (скачивание busybox `wget`
   и вызов `dmsquash-live-root`), затем пересобрать initrd (early-cpio + `xz` main.cpio).
4. Положите файлы в `data/tftp/` под именами `gentoo-kernel`, `gentoo-pxe.igz`,
   `gentoo-image.squashfs` (или поменяйте имена в записи меню).

---

## Веб-интерфейс

* **Компьютеры** — автоматически обнаруженные машины: MAC, IP, хостнейм, архитектура,
  этап загрузки, источник (DHCP / TFTP / HTTP / ARP), раскрываемая история событий.
  Кнопки «Сканировать сеть (ARP)» (активный ARP-скан через `AF_PACKET`, нужен root) и
  Wake-on-LAN для выбранного компьютера.
* **Прошивка** — карточки iPXE / PXELINUX / GRUB 2: установка в один клик (из комплекта,
  работает офлайн; для GRUB 2 используется `grub-mknetdir`, иначе комплектная сборка),
  выбор активной, ручная загрузка `undionly.kpxe` / `pxelinux.0` перетаскиванием, а также
  предпросмотр сгенерированных конфигов.
* **Записи** — пункты меню загрузки: Linux-ядро + initrd + cmdline, ISO-образ, локальный
  диск. Перетаскивание за порядок, звёздочка — пункт по умолчанию, переключатель
  вкл/выкл, редактирование, удаление, общий таймаут меню. Файлы можно перетаскивать прямо
  в поля ядра/initrd/ISO — они загрузятся в TFTP-корень и подставятся в поле.
* **Файлы** — drag-n-drop загрузка в TFTP-корень с прогрессом, список файлов с
  размерами, скачивание и удаление. Конфликт имён решается автоматическим переименованием
  (`file.bin` → `file-2.bin`), не-ASCII имена транслитерируются, служебные имена
  (`boot.ipxe`, `pxelinux.cfg`, dot-файлы) зарезервированы.
* **Журнал** — события сервера с фильтрами (DHCP, TFTP, HTTP, система, конфигурация,
  ошибки), авто-прокрутка, очистка.
* **Настройки** — режим DHCP, сетевой интерфейс и его IP-адрес (CIDR, назначается
  автоматически при сохранении/запуске), таймаут меню, пункт по умолчанию, пул адресов
  (начало/конец, маска, шлюз, DNS, время аренды), автозаполнение по интерфейсу.

Интерфейс обновляется в реальном времени через Server-Sent Events (`/api/events`,
при обрыве — опрос `/api/state`).

### Генерация меню

Для каждой записи строятся три конфига, которые обновляются при любом изменении:

| Прошивка | Файл в TFTP-корне | Linux-ядро | ISO | Локальный диск |
|----------|-------------------|------------|-----|----------------|
| iPXE | `boot.ipxe` (HTTP `/boot.ipxe`) | `kernel` + `initrd` по HTTP | `sanboot http://...` | `sanboot --drive 0x80` |
| PXELINUX | `pxelinux.cfg/default` (+ fallback для `pxelinux.cfg/01-<mac>` и т.д.) | `KERNEL`/`INITRD`/`APPEND` по TFTP | `memdisk` + ISO | `LOCALBOOT 0` |
| GRUB 2 | `grub/grub.cfg` (+ `grub/i386-pc/core.0`) | `linux`/`initrd` с `(pxe)` | `memdisk` + ISO | `chainloader +1` |

Названия пунктов для VGA-меню транслитерируются в ASCII (`Lokalnyy disk`,
`Ustanovka Gentoo Linux (PXE)`). Токен `initrd=...` из cmdline вырезается и
подставляется автоматически. Если в записях нет локального диска, он добавляется в
конец меню виртуально.

---

## Файлы и каталоги

```
pxe-studio/
├── run.sh                  # запуск через sudo/doas
├── README.md
├── pxe_studio/             # python-пакет
│   ├── app.py              # состояние, конфиг, записи, хосты, журнал
│   ├── dhcp.py             # DHCP/proxyDHCP (парсер/сборка пакетов, DHCPCore, DHCPService)
│   ├── tftp.py             # TFTP-сервер (только чтение, опции blksize/tsize/timeout)
│   ├── bootmenu.py         # генераторы boot.ipxe, pxelinux.cfg/default, grub/grub.cfg
│   ├── firmware.py         # установка загрузчиков (комплект / grub-mknetdir)
│   ├── netutil.py          # интерфейсы, ARP-скан, Wake-on-LAN, OUI
│   ├── tempos.py           # TempOS: NFS-экспорт, overlay-образы и сетевые SSD по MAC
│   ├── iscsi.py            # iSCSI-цель для сетевых SSD (чистый Python)
│   ├── sandbox.py          # песочница: QEMU/KVM, QMP, PPM→PNG, клавиатура/мышь
│   ├── rtos.py             # PXE-сервер на FreeRTOS: QEMU ARM + демо-клиент + сборка
│   ├── web.py              # HTTP-сервер: UI, API, SSE, раздача файлов
│   ├── __main__.py         # запуск сервера с веб-интерфейсом
│   ├── cli.py              # терминальный CLI (init/serve/entries/files/firmware/menu)
│   └── web/                # index.html, app.js, style.css, favicon.svg
├── autoinstall/            # preseed/cloud-init/installerconfig и headless-драйвер Mint
├── initrd-assets/          # исходники TempOS для initrd (хуки, UI, шрифт)
├── .tmpos/                 # распакованный initrd Gentoo для пересборки
├── vendor/                 # комплектные загрузчики (iPXE, SYSLINUX, GRUB 2)
├── tests/
│   ├── test_units.py       # юнит-тесты (unittest)
│   └── qemu_integration.py # e2e-загрузка в QEMU внутри unshare -Urn
├── rtos/                   # PXE-сервер на FreeRTOS (C, Cortex-M3)
│   ├── src/                # main.c, dhcp_server.c, tftp_server.c, http_server.c
│   ├── config/             # FreeRTOSConfig.h, FreeRTOSIPConfig.h
│   ├── board/              # startup.c, syscalls.c, mps2_m3.ld, CMSIS
│   ├── demo/               # демо-ядро: boot.S/demo.c (multiboot) и demo_efi.c (UEFI)
│   ├── x86/                # FreeRTOS x86 (i386): boot.S, port.c/port_asm.S, e1000.c, netdiag.c, main.c
│   ├── assets/             # pxe-rtos.ipxe (iPXE-скрипт)
│   └── Makefile            # обёртка над scripts/build-rtos.sh
├── scripts/
│   ├── build-rtos.sh       # сборка FreeRTOS + FreeRTOS+TCP + PXE-сервисов в ELF
│   ├── build-cli.sh        # сборка автономного dist/pxe-studio-cli (Go + встроенный Python)
│   ├── build-mint-initrd.py # патч casper-initrd Mint: хук и headless-автоустановка
│   └── cli/main.go         # статический launcher, распаковывающий встроенный payload
└── data/                   # данные сервера (создаётся автоматически)
    ├── config.json
    ├── tempos/<mac>/overlay.img  # сохранённые системы TempOS (NFS-экспорт)
    └── tftp/               # корень TFTP: загрузчики, ISO, ядра, меню
```

---

## HTTP API (кратко)

Все ответы — JSON; ошибки — `{"error": "..."}` и соответствующий HTTP-статус.

| Метод | Путь | Назначение |
|-------|------|-----------|
| GET | `/api/state` | полный снимок состояния (конфиг, записи, прошивка, хосты, журнал, файлы, статус) |
| GET | `/api/events` | SSE-поток изменений |
| GET | `/api/preview?fw=ipxe\|pxelinux\|grub2` | текст сгенерированного конфига |
| GET | `/boot.ipxe`, `/files/<имя>` | сценарий iPXE и файлы для HTTP-загрузки (поддерживается `Range`) |
| PUT | `/api/upload?name=<имя>&overwrite=1` | загрузка файла в TFTP-корень (тело — сырые байты) |
| POST | `/api/files/delete` | `{"name": "..."}` |
| POST | `/api/entries` | создать запись (`title`, `type`: `linux`/`iso`/`local`, `kernel`, `initrd`, `cmdline`, `iso`, `enabled`) |
| PUT / DELETE | `/api/entries/<id>` | изменить / удалить запись |
| POST | `/api/entries/<id>/default` | сделать записью по умолчанию |
| POST | `/api/entries/reorder` | `{"ids": [...]}` — новый порядок |
| POST | `/api/firmware/select` | `{"id": "ipxe"\|"pxelinux"\|"grub2"}` |
| POST | `/api/firmware/install` | `{"id": "..."}` — установить загрузчик |
| PUT | `/api/firmware/upload?id=ipxe\|pxelinux` | ручная загрузка загрузчика (сырые байты) |
| POST | `/api/settings` | изменить настройки: `mode`, `interface`, `iface_ip` (CIDR для назначения на интерфейс), `menu_timeout`, `default_entry`, `pool` (перезапускает DHCP/TFTP) |
| POST | `/api/sandbox/start` | `{"entry_id": "...", "mem_mb": 2304}` — запустить виртуальный ПК в песочнице |
| POST | `/api/sandbox/stop` / `/api/sandbox/reset` | остановить / перезагрузить песочницу |
| POST | `/api/sandbox/key` | `{"code": "KeyA", "key": "a", "mods": ["ctrl"]}` — клавиша в ВМ |
| POST | `/api/sandbox/mouse` | `{"action": "click", "x": 0.5, "y": 0.5, "button": "left"}` — мышь в ВМ |
| GET | `/api/sandbox/screen` | текущий кадр экрана ВМ (PNG) |
| GET | `/api/rtos` | полный статус RTOS-сервера и демо-клиента: сервисы, сборка, консоль UART |
| POST | `/api/rtos/start` / `/api/rtos/stop` | запустить / остановить PXE-сервер на FreeRTOS (QEMU ARM) |
| POST | `/api/rtos/build` | пересобрать `data/rtos/pxe-rtos.elf` из исходников (асинхронно) |
| GET | `/api/rtos/build` | статус и журнал сборки |
| POST | `/api/rtos/client/start` | `{"platform": "bios"\|"uefi"}` — запустить демо-клиент PXE |
| POST | `/api/rtos/client/stop` / `/api/rtos/client/reset` | остановить / перезагрузить демо-клиент |
| GET | `/api/rtos/screen` | экран демо-клиента (PNG) |
| POST | `/api/scan` | активный ARP-скан (нужен root) |
| POST | `/api/wol` | `{"mac": "..."}` — Wake-on-LAN |
| POST | `/api/logs/clear` | очистить журнал |
| GET | `/tempos/prepare?mac=<MAC>` | bootstrap TempOS для initrd: создаёт образ и отдаёт `TEMPOS_NFS/DIR/IMAGE` |
| POST | `/api/tempos/enable` | `{"enabled": true\|false}` — добавить/выключить запись TempOS в меню |
| POST | `/api/tempos/reset` | `{"mac": "..."}` — удалить overlay-образы TempOS (SSD не трогается) |
| GET | `/tempos/ssd?mac=<MAC>` | bootstrap сетевого SSD для initrd: создаёт диск и отдаёт портал/IQN |
| POST | `/api/tempos/ssd/enable` | `{"enabled": true\|false}` — пункт загрузки с сетевого SSD (iSCSI) |
| POST | `/api/tempos/ssd/reset` | `{"mac": "..."}` — удалить сетевой SSD |
| POST | `/api/tempos/profiles` | `{"title": "...", "image": "rootfs.squashfs"}` — профиль другой ОС TempOS Live |
| GET | `/tempos/cloud?mac=<MAC>` | облачный SSD (сброс через 1 час): bootstrap для initrd |
| POST | `/api/tempos/cloud/enable` | `{"enabled": true\|false}` — облачный режим TempOS (2 пункта меню) |
| POST | `/api/tempos/cloud/reset` | `{"mac": "..."}` — стереть облачную систему немедленно |

---

## Безопасность

* Веб-интерфейс и API **не имеют аутентификации** и слушают `0.0.0.0:8081` — любой в
  локальной сети может менять настройки и загружать файлы. Запускайте в доверенном
  сегменте или закройте порт 8080 файрволом / привязайте к localhost через
  `--host 127.0.0.1` (тогда клиенты не смогут скачивать файлы по HTTP для iPXE).
* TFTP отдаёт файлы только из корня `data/tftp` (защита от path traversal и
  символических ссылок), запись по TFTP запрещена.
* DHCP не отвечает на запросы клиентов, отфильтрованных переключателем платформы
  (например, Legacy BIOS при режиме «Только UEFI»), и (в proxy-режиме) на обычные
  запросы не-PXE клиентов.
* Песочница запускает только Linux-записи из конфигурации через QEMU с изолированной
  user-mode сетью; доступа к файлам хоста у гостя нет. API, как и остальной интерфейс,
  без аутентификации — не публикуйте порт 8081 в недоверенную сеть.
* RTOS-сервер и демо-клиент общаются только через изолированный виртуальный L2-сегмент
  QEMU на `127.0.0.1`; реальные интерфейсы хоста и сеть `enp1s0` не используются.
  Вшитые в образ загрузчики и демо-ядра неизменяемы; сборка запускает локальный
  `scripts/build-rtos.sh` (только по кнопке из UI).

---

## Тесты

Юнит-тесты (не требуют root и сети):

```bash
cd pxe-studio
python3 -m unittest discover -s tests -v
```

Покрыты: генераторы меню и транслитерация (включая экранирование `;` для GRUB 2), DHCPCore (proxyDHCP 67/4011, полный DHCP:
offer/ack/nak/release/decline/inform/relay, UEFI/IPXE, переключатель платформ,
истечение аренды), TFTP (скачивание, blksize/tsize, fallback `pxelinux.cfg/*`, защита от
traversal), песочница (PPM→PNG чистым Python, валидация изображений, раскладка
клавиш/модификаторов QKeyCode), RTOS-сервер (хвост журнала, разбор готовности
DHCP/TFTP/HTTP по консоли, компактный статус без буферов, чтение метаданных сборки,
платформы BIOS/UEFI, безопасное поведение менеджера без QEMU).

Интеграционная загрузка в QEMU (Legacy BIOS, реальное ядро Alpine по сети) внутри
изолированного network namespace — нужен root в `unshare` (на обычной машине работает
без прав root на хосте):

```bash
# скачайте vmlinuz-lts и initramfs-lts (Alpine netboot), затем:
unshare -Urn python3 tests/qemu_integration.py --mode full --firmware ipxe \
    --kernel /path/vmlinuz-lts --initrd /path/initramfs-lts --out /tmp/pxe-it/ipxe
unshare -Urn python3 tests/qemu_integration.py --mode proxy --firmware pxelinux --force-pxe \
    --kernel /path/vmlinuz-lts --initrd /path/initramfs-lts --out /tmp/pxe-it/pxelinux
unshare -Urn python3 tests/qemu_integration.py --mode full --firmware grub2 --force-pxe \
    --kernel /path/vmlinuz-lts --initrd /path/initramfs-lts --out /tmp/pxe-it/grub2
```

Скрипт сам поднимает bridge `br0` (10.77.0.1/24), tap и QEMU (`-boot n`, TCG); в режиме
`proxy` дополнительно запускает `dnsmasq` в отдельном netns как «настоящий» DHCP.
`--force-pxe` заставляет DHCP-ядро игнорировать iPXE user-class, чтобы проверить
PXELINUX/GRUB 2 на стандартном PXE ROM QEMU. Результат — `result.json` и `serial_tail.txt`
в каталоге `--out`.

Вручную тот же сценарий с Gentoo ISO (после запуска сервера в полном DHCP на отдельном
интерфейсе/в netns):

```bash
qemu-system-x86_64 -accel tcg -m 2560 -smp 2 -nographic -no-reboot -boot n \
  -netdev tap,id=n1,ifname=tap0,script=no,downscript=no -device e1000,netdev=n1
```

---

## Частые проблемы

* **«Нет прав для открытия UDP-порта 67»** — запустите через `./run.sh` (sudo) или
  используйте режим «Только обнаружение» / нестандартные порты `--tftp-port`.
* **«UDP-порт 67 уже занят»** — в сети уже работает DHCP-сервер (dnsmasq/isc-dhcpd).
  Для proxyDHCP закройте/остановите лишний сервер на этом хосте (на роутере он остаётся
  и работает вместе с proxyDHCP). Либо выберите другой интерфейс.
* **Порт веб-интерфейса занят** (например, 8081) — запустите с другим портом:
  `./run.sh --http-port 8082`.
* **«Чтобы назначить адрес … нужны права root»** — сервер запущен без sudo; запустите
  `./run.sh`.
* **На компьютере с Gentoo нет интернета** — проверьте, что в «Настройках» выбран
  режим «Полный DHCP», а у сервера есть маршрут по умолчанию в интернет (NAT включается
  автоматически и виден в журнале строкой «NAT включён»). В VPN-клиентах, работающих
  как локальный прокси (например, INCY), NAT раздаёт обычный интернет через Wi-Fi.
  На Void Linux служба `iptables` при отсутствии `/etc/iptables/iptables.rules`
  перезапускается и её `finish`-скрипт `/usr/libexec/iptables-flush` стирает все
  правила iptables (включая NAT) каждую секунду. Файл с правилами FORWARD/NAT
  нужно создать (он же восстановит NAT после перезагрузки):
  ```
  *filter
  :INPUT ACCEPT [0:0]
  :FORWARD ACCEPT [0:0]
  :OUTPUT ACCEPT [0:0]
  -A FORWARD -s 192.168.100.0/24 -i enp1s0 -o wlp2s0 -j ACCEPT
  -A FORWARD -d 192.168.100.0/24 -i wlp2s0 -o enp1s0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
  COMMIT
  *nat
  :PREROUTING ACCEPT [0:0]
  :INPUT ACCEPT [0:0]
  :OUTPUT ACCEPT [0:0]
  :POSTROUTING ACCEPT [0:0]
  -A POSTROUTING -s 192.168.100.0/24 -o wlp2s0 -j MASQUERADE
  COMMIT
  ```
  и выполнить `iptables-restore /etc/iptables/iptables.rules`.
* **Клиент не грузится по сети** — проверьте, что загрузка идёт в режиме Legacy BIOS/CSM
  (UEFI не поддерживается), выбран правильный интерфейс и в меню клиента сеть первая.
* **GRUB 2 не установился** — установите пакет `grub-common`/`grub2-tools`
  (`grub-mknetdir`), либо используется комплектная сборка из `vendor/grub2`.
* **ISO для PXELINUX/GRUB 2 грузится очень долго** — так работает `memdisk`: файл целиком
  передаётся по TFTP. Используйте iPXE или запись «ядро + initrd» вместо большого ISO.
* **Gentoo: `dracut Warning: CDLABEL ... does not exist`** — ISO грузился через `sanboot`
  (iPXE), а Linux не видит SAN-диск. Используйте запись «Установка Gentoo Linux (PXE)»
  (ядро + initrd + squashfs по HTTP).
* **Gentoo: застряло на `input: Video Bus`** — это не зависание, а долгая загрузка/ожидание
  dracut; подождите или проверьте, что скачивается `gentoo-image.squashfs` (журнал HTTP).
* **Gentoo: `Press [Enter] to continue` / временный overlay** — в cmdline должен быть
  `rd.live.overlay.nouserconfirmprompt` (он уже указан в готовой записи).
