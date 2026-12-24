# PXE Studio — полный список изменений от первой версии

## 1. Базовый PXE-сервер и веб-интерфейс
- Сервер на Python 3 (только стандартная библиотека), каталог проекта.
- Веб-интерфейс и HTTP-раздача файлов на `0.0.0.0:8081` (`ThreadingHTTPServer`).
- Конфигурация в `data/config.json`, TFTP-корень `data/tftp/`.
- Русский веб-интерфейс: дашборд, хосты, записи меню, файлы, прошивка, журнал, настройки.
- Обновление состояния через SSE (`/api/events`), журнал событий, тосты, модальные окна.
- Поддержка только **Legacy BIOS**; UEFI-клиенты определяются и пропускаются.
- Три режима DHCP: `proxyDHCP`, полный DHCP, только обнаружение; работа через DHCP-реле (`giaddr`).
- Раздача iPXE second stage по HTTP (`/boot.ipxe`) при user-class `iPXE`.
- TFTP-сервер только на чтение: опции `blksize`, `tsize`, `timeout`, защита от path traversal.
- Обнаружение компьютеров в сети (ARP-скан), таблица хостов, OUI-вендоры, Wake-on-LAN.
- Загрузка файлов перетаскиванием (drag-n-drop), удаление файлов, категории файлов.

## 2. Прошивки и меню загрузки
- Три загрузчика: **iPXE** (`undionly.kpxe`), **PXELINUX** (SYSLINUX 6.03), **GRUB 2** (i386-pc).
- Комплектные бинарники в `vendor/`, установка/переустановка прошивки из UI, ручная загрузка.
- Генерация меню под каждую прошивку:
  - iPXE: `boot.ipxe` (HTTP-загрузка ядер/initrd, `sanboot` для ISO и iSCSI, локальный диск);
  - PXELINUX: `pxelinux.cfg/default` (Linux-ядра, ISO через memdisk, `LOCALBOOT`);
  - GRUB 2: `grub/grub.cfg`.
- Записи меню типов: Linux-ядро, ISO-образ, локальный диск, TempOS SSD (iSCSI).
- Создание/редактирование/удаление/сортировка записей, выбор записи по умолчанию, предпросмотр меню.
- Транслитерация названий для VGA-консоли, подстановки `{http}`, `{server}`, `{port}` в cmdline.

## 3. Сеть сервера
- Отдельный сегмент на `enp1s0`: `192.168.100.1/24`, пул `192.168.100.100–200`, шлюз `192.168.100.1`.
- NAT (MASQUERADE) для клиентов через `wlp2s0`.
- Исправлено сохранение правил NAT: создан `/etc/iptables/iptables.rules`, правила вставляются в начало цепочек.
- Применение настроек интерфейса/IP/режима DHCP из веб-интерфейса.

## 4. Gentoo Linux Live по сети
- Загрузка Gentoo Live с официального minimal ISO: ядро `gentoo-kernel`, корневой `gentoo-image.squashfs`.
- Собственный initrd с HTTP-загрузчиком live-образа (`zz-http-live.sh`, `root=live:http://...`).
- Автоматический вход `root` на tty1 (`cdroot`, `fixinittab`).
- Разрешение `vga=791` для VESA 1024×768 (в ядре нет DRM/KMS).
- Настроен SSH в Gentoo Live: drop-in `/etc/ssh/sshd_config.d/00-root-login.conf` для входа root по паролю.
- Проверена загрузка real-machine клиента и получение DHCP от PXE Studio.

## 5. Автоустановка Gentoo
- Отдельный пункт **«Автоустановка Gentoo (СТЕРЕТЬ ДИСК!)»** (не по умолчанию).
- Полностью автоматическая установка из Gentoo Live:
  - выбор внутреннего диска ≥ 4 ГиБ (или `autodisk=/dev/...`);
  - GPT: BIOS boot (1 МиБ) + ext4 раздел `/`;
  - распаковка `stage3-amd64-openrc.tar.xz` (с сервера или distfiles.gentoo.org);
  - установка ядра, модулей, initramfs, настройка fstab по UUID, hostname `gentoo`, UTC;
  - `root` пароль по умолчанию `gentoo` (`rootpw=...`), `dhcpcd` в автозапуск, getty tty1–tty6 и ttyS0;
  - локальное дерево Portage из `gentoo-portage-snapshot.tar.xz`, `emerge --metadata`, fallback `emerge-webrsync`/`emerge --sync`;
  - first-boot `local.d` скрипт для повторной синхронизации без интернета;
  - установка GRUB 2 (BIOS) и завершение установки;
  - лог установки `/root/pxe-autogentoo.log`.
- Установленная система проверена в QEMU: загрузка через GRUB 2, OpenRC, `dhcpcd`.

## 6. TempOS — Gentoo Live без установки, данные на сервере
- Отдельный пункт **«TempOS — попробовать систему (данные на сервере)»**.
- Локальный диск клиента не используется и не изменяется.
- NFS-экспорт `data/tempos` (v3, rw, `no_root_squash`, `insecure`) для сети PXE + тестовых сетей.
- Управляемый блок в `/etc/exports` с маркерами `# BEGIN/END PXE Studio TempOS`, автообновление `exportfs -ra`.
- На каждый MAC создаётся разреженный ext4-образ `data/tempos/<MAC>/overlay.img` 8 ГиБ с `upper/` и `ovlwork/`.
- Initrd-хуки TempOS:
  - `tempos-mount.sh`: запрос `/tempos/prepare?mac=...`, монтирование NFS в `/run/tempos`, `losetup /dev/loop0`;
  - `rd.overlay=/dev/loop0:/upper` для dmsquash/live overlayfs;
  - `99-pxe-tempos.sh`: внедрение UI и автостарта на tty1;
  - автоподключение сетевого SSD через `local.d` скрипт.
- Пересборка initrd: `cpio --owner 0:0` + `xz --check=crc32 --threads=1` (исправлена несовместимость XZ с декодером ядра).
- Проверена персистентность: файлы и настройки переживают перезагрузки, overlay хранится на сервере.

## 7. Графический интерфейс TempOS на framebuffer
- Оконный рабочий стол в стиле Win95 (`initrd-assets/tempos-ui.py`), без X11/Wayland.
- Шрифт PSF2 `UniCyr_8x16` (латиница + кириллица) встроен в скрипт.
- Рабочий стол с иконками: TempOS, Терминал, О системе; панель задач, часы, кнопка «Пуск».
- Перетаскиваемые окна, закрытие, сворачивание через панель задач.
- Приложения: приветствие/справка, «О системе», встроенный терминал (команды от root, история, Ctrl+C/Ctrl+L).
- Управление мышью (`/dev/input/mice`) и клавиатурой (`tty1`), F1/F2/F3, Ctrl+Q — выход в консоль.
- Пункты «Пуск»: выйти в консоль, перезагрузить, выключить.
- Исправления по ходу:
  - определение кадра через `/dev/fb0`, а при отсутствии `CONFIG_FB_DEVICE` — через `/dev/mem` по адресу vesafb из `dmesg` (добавлен `iomem=relaxed`);
  - исправлена инверсия оси Y для протокола `/dev/input/mice`;
  - исправлены артефакты курсора у краёв экрана (clamp курсора);
  - убрана «сетка» фона, выровнены иконки, поправлены тексты.
- Автозапуск UI только на tty1 после `cdroot`-автологина; для обычного Gentoo Live UI не запускается.
- Проверено в QEMU/KVM: автоматический вход, рабочий стол, терминал, мышь/клавиатура, выключение.

## 8. Настройки TempOS в веб-интерфейсе
- Карточка TempOS в «Настройках»: статус NFS-экспорта, список сохранённых систем по MAC, занято/размер, удаление.
- Кнопка добавления/выключения записи TempOS в меню.
- API: `/tempos/prepare`, `/api/tempos/enable`, `/api/tempos/reset`.
- Сброс overlay больше не удаляет сетевой SSD того же MAC.

## 9. Сетевой SSD (iSCSI) для любых ОС
- Собственная iSCSI-цель на чистом Python: `pxe_studio/iscsi.py`, TCP-порт **3260**.
- На каждый MAC: разреженный ext4-диск 16 ГиБ `data/tempos/<MAC>/ssd.img` с меткой `TEMPOSSSD`.
- Цель: `iqn.2026-12.pxe-studio:<MAC>` (принимаются MAC через двоеточия/дефисы и без них), LUN 0, блок 512 байт.
- Реализованы SCSI-команды: TEST UNIT READY, INQUIRY (+ VPD 0x00/0x80/0x83/0xB0/0xB1), REPORT LUNS,
  READ/WRITE CAPACITY(10/16), MODE SENSE(6/10), REQUEST SENSE, READ(6/10/16), WRITE(6/10/16),
  SYNCHRONIZE CACHE, R2T и немедленная запись данных, UNMAP/WRITE SAME/VERIFY (принятие).
- Проверено `qemu-img`/`qemu-io`: определение диска 16 ГиБ, запись/чтение 4 КиБ и 1 МиБ.
- TempOS автоматически подключает SSD при загрузке: `iscsid` + `iscsiadm`, `/dev/tempos-ssd` → `/dev/sdX`, монтирование ext4 в `/mnt/ssd`.
- В меню добавлен пункт **«TempOS — загрузить ОС с сетевого SSD (iSCSI)»** (iPXE `sanboot iscsi:`).
- В «Настройках»: статус iSCSI, портал, список SSD с IQN, удаление, включение/выключение пункта загрузки.
- В редакторе записей добавлен тип «TempOS SSD» (iSCSI sanboot).
- API: `/tempos/ssd`, `/api/tempos/ssd/enable`, `/api/tempos/ssd/reset`.
- Проверено в QEMU/KVM: TempOS сам подключает iSCSI-диск, монтирует `/mnt/ssd`; созданный там файл остаётся в `ssd.img` на сервере.

## 10. Другие Linux-образы в TempOS (squashfs rootfs)
- В «Настройках» → TempOS форма добавления профиля другой ОС: название + файл `.squashfs`/`.sqfs`/`.img` из TFTP-корня.
- Создаётся пункт **«TempOS Live — <название>»** с параметрами `tempos=1 tempos_profile=<slug> tempos_ui=0`.
- Для каждого MAC и профиля отдельный overlay: `overlay-<профиль>.img`; изменения разных ОС не смешиваются.
- Оконный UI TempOS для таких профилей отключается (`tempos_ui=0`).
- API: `POST /api/tempos/profiles`.
- В списке сохранённых систем отображается профиль.

## 11. Облачный режим TempOS (сброс через 1 час)
- Специальный облачный режим для установки/работы ОС на iSCSI:
  - временный диск `cloud.img` 16 ГиБ + отдельный `overlay-cloud.img`;
  - цель `iqn.2026-12.pxe-studio:cloud:<MAC>`, портал `<IP>:3260`;
  - TTL 3600 секунд (`tempos_cloud_ttl`), стартует при первом обращении и не продлевается;
  - метаданные срока в `cloud.json`.
- Фоновый сборщик каждые 5 секунд удаляет просроченные облачные диски, overlay-cloud и закрывает активные iSCSI-сессии; при следующем обращении создаётся новый чистый диск.
- В меню добавлены пункты:
  - **«TempOS Облако — установка ОС на iSCSI (сброс через 1 час)»** — TempOS Live с автоподключением облачного SSD;
  - **«TempOS Облако — загрузить ОС с iSCSI (сброс через 1 час)»** — iPXE sanboot облачной цели.
- В «Настройках»: блок облачного режима, включение/выключение, активные облачные системы с обратным отсчётом, кнопка «Стереть сейчас».
- В редакторе записей TempOS SSD — галочка «Облачный режим».
- Окно «О системе» в TempOS показывает оставшееся время до автоматического стирания.
- API: `/tempos/cloud`, `/api/tempos/cloud/enable`, `/api/tempos/cloud/reset`.
- Проверено в QEMU/KVM: облачная загрузка TempOS, автоматическое подключение `/mnt/ssd`, `TEMPOS_SSD_MODE=cloud`, TTL 3600, обратный отсчёт в UI, удаление диска и overlay по API/таймеру.
- Исправлена ошибка порядка создания: создание облачного диска больше не удаляет только что созданный `overlay-cloud.img`.

## 12. Документация, тесты, эксплуатация
- README обновлён: TempOS, сетевой SSD (iSCSI), другие Linux rootfs, облачный режим, команды подключения из Linux/Windows, API, структура файлов.
- Добавлен `CHANGELOG.md` (этот файл).
- Юнит-тесты: 31/31 проходят (`tests/test_units.py`); есть e2e-тест PXE в QEMU (`tests/qemu_integration.py`).
- Исходники для сборки initrd выделены в `initrd-assets/`; распакованный initrd — `.tmpos/`.
- Все тестовые образы и временные файлы после проверок удалены; сервер работает на портах 8081 (HTTP/UI) и 3260 (iSCSI).


## 13. UEFI, CoW-снапшоты, wimboot, CHAP, Ops-фичи
- **UEFI x86_64**: собраны `ipxe.efi` и `grubx64.efi` (`vendor/uefi/`), DHCP option 93
  (`00:07`/`00:09`) выдаёт UEFI-загрузчик, генерируется `grub/grub-uefi.cfg` (HTTP-ядра).
- Переключатель платформы в «Настройках»: `BIOS + UEFI (авто)` / `Только UEFI` / `Только Legacy BIOS`.
- Автоустановка Gentoo под UEFI: GPT с ESP FAT32 512 МиБ, `/boot/efi` в fstab,
  `grub-install --target=x86_64-efi --removable --no-nvram`, cmdline без `vga=791`.
- TempOS UI понимает `efifb` (`dmesg`), рисует через `/dev/mem` как в BIOS.
- **iSCSI Copy-on-Write**: золотые образы `data/tempos/bases/*.img`, для MAC —
  `ssd.json`, `ssd.delta`, `ssd.delta.map` (64 КиБ блоки); «Сделать снапшот» (мгновенно),
  «Сбросить к эталону», запрет удаления используемого эталона, клонирование на много MAC.
- **Размеры SSD** 8/16/32/64/128 ГиБ (sparse), выбор размера по умолчанию и пересоздание в UI.
- **LUN 1 — виртуальный CD-ROM** из ISO в TFTP-корне (read-only).
- **CHAP-аутентификация iSCSI**: включение в UI, генерация пароля, проверка на таргете
  (TempOS и iPXE получают креды автоматически).
- **Windows wimboot**: `wimboot` v2.9.0 в `vendor/wimboot`, новый тип записи
  «Windows wimboot» (sanhook iSCSI + boot.wim/BCD/boot.sdi/bootmgr).
- **Профили хостов**: привязка пункта меню к MAC (iPXE auto `goto`, PXELINUX `01-MAC`).
- **Netconsole**: UDP 6666, приём логов ядра Linux и вывод в «Журнал» → Netconsole.
- Юнит-тестов теперь 32, README и `.gitignore` подготовлены для GitHub, добавлен CI workflow.


## 14. Песочница в браузере (QEMU/KVM)
- Раздел «Песочница»: виртуальный ПК на QEMU запускается из веб-интерфейса одной кнопкой
  и показывает экран прямо в браузере (без VNC/сторонних клиентов).
- `pxe_studio/sandbox.py`: запуск Linux-записей напрямую (`-kernel`/`-initrd`/`-append`),
  изолированная сеть QEMU slirp (`10.0.2.2`), собственный MAC `52:54:00:53:41:4e`
  и отдельный TempOS-overlay; HTTP, NFS-overlay и iSCSI работают без моста.
- QMP-клиент: `screendump` → PPM → PNG на чистом Python (zlib), частота ~3 к/с;
  `send-key` (физические коды клавиш, Ctrl/Alt/Shift/Meta, F1–F12, Numpad, стрелки),
  USB-планшет с абсолютными координатами (клики, перетаскивание, колесо),
  `system_reset` и корректное завершение QEMU.
- Новая вкладка UI с выбором системы и памяти (1,5–4 ГБ), статусом, разрешением экрана,
  полноэкранным режимом и подсказками; API `/api/sandbox/*` и статус в `/api/state`.
- Юнит-тестов 35 (добавлены тесты PPM→PNG и раскладки клавиш), README дополнен.

## 15. PXE-сервер на RTOS (FreeRTOS, C)
- Отдельный лёгкий PXE-сервер на ядре реального времени **FreeRTOS + FreeRTOS+TCP**
  (ARM Cortex-M3, MPS2-AN385, SMSC LAN9118) — `rtos/`, собирается из исходников
  скриптом `scripts/build-rtos.sh` (`arm-none-eabi-gcc`), результат —
  `data/rtos/pxe-rtos.elf` (~1,6 МБ) и `build.json`.
- Сервисы прямо на микроконтроллере: DHCP/67 (пул `192.168.50.100–131`, выбор
  загрузчика BIOS/UEFI/iPXE), TFTP/69 (RRQ, `blksize`/`tsize`/OACK, повторы,
  эфемерный порт), HTTP/80 (статус-страница и файлы). Адрес `192.168.50.1/24`.
- В `.rodata` вшиты `undionly.kpxe`, `ipxe.efi`, `pxe-rtos.ipxe` и два демо-пайлоада:
  `rtos-demo.elf` (32-битный multiboot, цветной VGA-экран) и `rtos-demo.efi`
  (PE32+ UEFI-приложение). Цепочка: PXE ROM → DHCP → TFTP → iPXE → HTTP → демо.
- Раздел UI **«RTOS-сервер»**: запуск/остановка сервера, пересборка из исходников,
  запуск демо-клиента PXE в QEMU (Legacy BIOS или UEFI/OVMF) в изолированном
  L2-сегменте, экран клиента через QMP, консоль UART сервера, индикаторы DHCP/TFTP/HTTP.
- Python-менеджер `pxe_studio/rtos.py`, API `/api/rtos*`, статус в `/api/state` → `rtos`,
  остановка процессов в `App.stop()`. Nucleus Plus не реализован: его исходники
  проприетарны и недоступны.
- Тип загрузочной записи **«FreeRTOS»** и пункт «FreeRTOS x86 — загрузка ядра» в
  основном меню PXE Studio (`boot.ipxe`, GRUB 2): сборка публикует `rtos-x86.elf`
  и `rtos-demo.efi` в TFTP-корень; BIOS грузит `rtos-x86.elf` через iPXE `kernel`,
  UEFI — EFI через `chain`; в PXELINUX пункт пропускается.
- Собственный порт FreeRTOS под 32-битный x86 (`rtos/x86/`): плоская защищённая
  модель, GDT/IDT, PIC, PIT 100 Гц, вытесняющее переключение задач через
  `pxCurrentTCB`, software-yield `int 0x81`, heap_4, три демо-задачи и VGA/COM1
  консоль. Проверено в QEMU: тики идут, задачи переключаются, на экране живой
  статус FreeRTOS V11.1.0+.
- Исправлен запуск пункта FreeRTOS из основного меню BIOS: строка
  `iseq ${platform} efi && goto ...` завершалась ошибкой `-ERANGE` («Result too
  large») и обрывала весь iPXE-скрипт до загрузки ядра; теперь используется
  `iseq ${platform} efi || goto bootN_bios` (как в `pxe-rtos.ipxe`).
- Юнит-тестов 45 (добавлены тесты RTOS-хелперов и пункта меню FreeRTOS), README дополнен.

## 16. Интерактивная консоль FreeRTOS x86
- В `rtos/x86/main.c` добавлена задача `console` (PS/2 + COM1): на экране статуса
  клавиша **C** переключает на стандартный экран FreeRTOS (ASCII-баннер,
  версия ядра, порт, сборка) и оболочку `freertos> `; Esc / `exit` возвращают
  экран статуса (анимация и часы продолжают работать).
- Полезные команды на реальном API ядра: `tasks` (`uxTaskGetSystemState` +
  stack high-water mark по задачам), `mem` (`xPortGetFreeHeapSize`,
  `xPortGetMinimumEverFreeHeapSize`, `xTaskGetSchedulerState`), `heap`
  (самотест `pvPortMalloc`/`vPortFree` на 24 блоках с проверкой утечки),
  `bench` (1 МиБ fill+CRC32 с замером тиков), `load on|off`
  (`xTaskCreate`/`vTaskDelete` фоновой задачи-нагрузки), `uptime`, `ver`,
  `clear`, `exit`.
- В `FreeRTOSConfig.h` включены `configUSE_TRACE_FACILITY`,
  `INCLUDE_eTaskGetState`, `INCLUDE_uxTaskGetStackHighWaterMark`,
  `INCLUDE_xTaskGetSchedulerState`; `rtos-x86.elf` пересобран, проверен в QEMU
  (все команды, скриншот VGA, COM1).
- Проверен репозиторий `arm7star/NucleusPlus`: в нём нет исходников ядра
  (`src/` — только `Makefile` и `README.txt` со списком файлов, сборка падает на
  `nucleus.h`), есть лишь BSP/пример и бинарник `SMDK2440.bin`; полноценный
  Nucleus Plus под x86 собрать нельзя, поэтому проект остаётся на FreeRTOS.
- Версия 1.3.0, юнит-тестов 46.

## Текущее меню загрузки
1. Локальный диск
2. Установка Gentoo Linux (PXE)
3. Автоустановка Gentoo (СТЕРЕТЬ ДИСК!)
4. Автоустановка Debian 13 (СТЕРЕТЬ ДИСК!)
5. Автоустановка Ubuntu Server 26.04 (СТЕРЕТЬ ДИСК, 6+ ГБ ОЗУ!)
6. Автоустановка Arch Linux (СТЕРЕТЬ ДИСК, 4+ ГБ ОЗУ!)
7. Автоустановка Linux Mint 27 (СТЕРЕТЬ ДИСК, 6+ ГБ ОЗУ!)
8. Автоустановка FreeBSD 15.2 (СТЕРЕТЬ ДИСК!)
9. TempOS — попробовать систему (данные на сервере)
10. TempOS — загрузить ОС с сетевого SSD (iSCSI)
11. TempOS Облако — установка ОС на iSCSI (сброс через 1 час)
12. TempOS Облако — загрузить ОС с iSCSI (сброс через 1 час)
13. FreeRTOS x86 — загрузка ядра — по умолчанию

## 17. Переносимый CLI и статическая сборка (v1.4.0)
- Новый терминальный интерфейс `pxe_studio/cli.py`: команды `init` (в т.ч.
  интерактивный мастер), `serve`, `status`, `interfaces`, `entries`
  (`list/add/remove/default/enable/disable/rename`), `files` (`list/add/remove`),
  `firmware` (`list/install/select`), `menu`. `serve` сам перезапускается через
  sudo/doas, понимает разовые переопределения (`--interface`, `--mode`, `--ip`,
  `--pool`, `--firmware`, порты) и корректно завершается по SIGTERM.
- `scripts/build-cli.sh` собирает **один статический бинарник** `dist/pxe-studio-cli`
  (Linux x86_64, ~17 МБ): Go-launcher с встроенным gzip-payload, куда входят
  переносимый CPython 3.12 (python-build-standalone, SHA-256 закреплён),
  `pxe_studio`, веб-интерфейс, `vendor/` и `initrd-assets/`. На другой машине не
  нужны Python, pip или репозиторий; при первом запуске payload распаковывается в
  `~/.cache/pxe-studio-cli/`.
- `App(..., background=False)` и `App.start_background()`: CLI-команды работают с
  конфигом без запуска iSCSI/NFS/netconsole/RTOS-менеджеров; `update_settings()`
  получил `apply_ip`/`restart` для безопасной настройки без немедленного bind.
- Юнит-тесты CLI (init, файлы, записи, прошивки, меню, интерактивный мастер,
  сокращённые пулы): всего 50 тестов, все проходят. Версия 1.4.0.

## 18. Автоустановка Debian 13, Ubuntu 26.04, Arch, Mint 27 и FreeBSD 15.2
- В меню добавлены пять реальных автоматических установок по сети (не просто
  интерактивный netboot); существующие пункты и порядок сохранены, по умолчанию
  остаётся **FreeRTOS x86**. Новые пункты явно предупреждают о стирании диска.
- **Debian 13.8 (trixie)**: netboot-ядро `debian-linux` + `debian-initrd.gz`,
  preseed `data/tftp/debian-preseed.cfg` по HTTP (`auto=true priority=critical
  url={http}/files/debian-preseed.cfg ip=dhcp ---`). Авторазметка `/dev/sda`,
  `root` / `pxe` и `pxe` / `pxe` (sudo), hostname `debian-auto`, SSH и базовые пакеты.
- **Ubuntu Server 26.04.1 LTS**: netboot-ядро `ubuntu-vmlinuz` + `ubuntu-initrd`,
  полный ISO `ubuntu-26.04.1-live-server-amd64.iso` по `iso-url=`, cloud-init
  autoinstall из `user-data` / `meta-data` на `{http}/files/`
  (`ds=nocloud-net;s={http}/files/`). Разметка `direct` по самому большому диску,
  пользователь `pxe` / `pxe` с sudo без пароля, SSH, перезагрузка; нужно ~6+ ГБ ОЗУ.
- **Arch Linux (rolling, 2026.12.01)**: `arch-vmlinuz-linux`,
  `arch-initramfs-linux.img`, `arch-airootfs.sfs`; из-за отсутствия вложенных путей
  `/files/` в HTTP-сервере используется обходной URL `arch-airootfs.sfs?x=`.
  Скрипт `autoinstall/arch-install.sh` (`/files/arch-install.sh`) ставит GPT
  (BIOS boot 1 МиБ + ESP 1 ГиБ + ext4 `/`), `pacstrap` с ядром, GRUB, NetworkManager,
  OpenSSH и sudo; `root` / `pxe` или `rootpw=...`, `pxe` / `pxe`, параметры
  `targetdisk=`, `hostname=`. Лог `/tmp/arch-autoinstall.log`.
- **Linux Mint 27 Cinnamon**: собран патченый `mint-initrd.lz` скриптом
  `scripts/build-mint-initrd.py` (основной cpio: casper-хук
  `casper-bottom/61pxe_mint_autoinstall` в `ORDER` и headless-драйвер
  `/opt/pxe-mint-autoinstall/mint-installer.py`). Хук по `mint-autoinstall` создаёт
  systemd-сервис и отключает графический вход; драйвер использует настоящий
  `/usr/lib/live-installer/installer.py` с headless-заменой `partitioning`
  (GPT, FAT32 ESP, ext4 `/`, в BIOS 1 МиБ `bios_grub`). Загрузка ядра
  `mint-vmlinuz` и полного ISO по `iso-url=` требует ~6+ ГБ ОЗУ. Параметры:
  `mintdisk=`, `mintuser=`, `mintpass=`, `minthost=`, `mintlang=`, `minttz=`,
  `mintswap=`, `mintpower=reboot|poweroff`; лог `/var/log/pxe-mint-autoinstall.log`.
- **FreeBSD 15.2**: `freebsd-15.2-autoinstall.iso` пересобран (~437 МБ): снаружи
  только `/boot` с ядром, загрузчиком и сжатым `root.img.gz`; `loader.conf` грузит
  `root.img` в память как `md0` (`mdroot_load`, `mdroot_type="md_image"`,
  `mdroot_name="/boot/root.img"`, `vfs.root.mountfrom="cd9660:/dev/md0"`), что
  устраняет `mountroot: waiting for device /dev/iso9660/15_2_RELEASE_AMD64_BO...`
  (error 19) после передачи управления от BIOS/iPXE sanboot. Внутри `root.img` —
  полный корень live-среды с `/etc/installerconfig` и `/usr/freebsd-dist/` (`MANIFEST`,
  `kernel.txz`, `base.txz`, SHA-256 сверены с `MANIFEST`), поэтому установка идёт
  офлайн без интерактивного `mirrorselect`. Внутренние файлы имеют владельца root/gid 0
  (иначе `login.conf`/`setuid` ломались), `/etc/fstab` внутри — `/dev/md0 / cd9660 ro`.
  `/etc/installerconfig` сам выбирает первый реальный диск из `sysctl kern.disks`
  (исключая `md0`, `cd*`, `fd*`, `sg*`) и запускает `scriptedpart <диск>`; создаются
  `root` / `pxe`, `pxe` / `pxe` (wheel), hostname `pxe-freebsd`, DHCP, `sshd` с входом
  по паролю. El Torito-записи BIOS и UEFI есть.
- **GRUB 2 и `;` в cmdline**: `bootmenu.generate_grub2` теперь экранирует `;` как
  `\;` (GRUB трактует его как разделитель команд), тогда как iPXE и PXELINUX
  получают `ds=nocloud-net;s=...` без изменений. Добавлен юнит-тест
  `test_cmdline_semicolon_escaping`; всего 51 тест, все проходят.
- **Проверка**: все файлы `/files/*` отдаются с HTTP 200, Range — 206; `boot.ipxe`
  содержит новые пункты; по TFTP `pxelinux.cfg/default` и `boot.ipxe` передают `;`
  как есть, `grub/grub.cfg` и `grub/grub-uefi.cfg` — с `\;`. Вложенных файлов в
  `data/tftp` (кроме штатных каталогов загрузчиков) нет. FreeBSD 15.2 прошёл полную
  автоматическую установку в QEMU (BIOS, 8 ГиБ диск, 1536 МиБ ОЗУ): разметка `ada0`,
  проверка SHA-256 и распаковка `kernel.txz`/`base.txz`, создание `root` / `pxe` и
  `pxe` / `pxe` (wheel), hostname, DHCP, `sshd` и ключи SSH подтверждены на диске после
  установки; UEFI-загрузка также стартует установку. Финальный ISO проверен по HTTP
  (полный SHA-256 совпал) и TFTP. Полные QEMU-установки Mint/Ubuntu не запускались
  из-за нехватки ОЗУ на хосте (нужно 5–6 ГБ).

## 19. Сетевой стек в FreeRTOS x86 (e1000 + FreeRTOS+TCP)
- В bare-metal образ `rtos-x86.elf` добавлены **FreeRTOS+TCP** и опросный драйвер
  Intel **e1000** (`rtos/x86/e1000.c`: PCI BAR0 MMIO, сброс/инициализация 82540EM,
  RX/TX-кольца по 8 дескрипторов, MAC из RAL0/RAH0, счётчики RX/TX/drop/link).
  Драйвер подключается к стеку штатными хуками `NetworkInterface_t`
  (`pxFillInterfaceDescriptor`, `xNetworkInterfaceInitialise`,
  `xNetworkInterfaceOutput`, `xNetworkInterfacePhyLinkStatus`); RX опрашивается
  отдельной задачей FreeRTOS с задержкой 1 тик (10 мс).
- Конфигурация стека — `rtos/x86/FreeRTOSIPConfig.h` (IPv4, DHCP-клиент с
  fallback `192.168.50.150`, небольшие буферы/очереди, ICMP echo, TCP, без
  IPv6/DNS/логов). Heap ядра увеличен до 1 МиБ под задачи и сетевые буферы;
  добавлены минимальные `stdio.h`/`ctype.h`, `snprintf`, 64-битные
  `__udivdi3`/`__umoddi3` и хуки `xApplicationGetRandomNumber`,
  `ulApplicationGetNextSequenceNumber`, `xApplicationDHCPHook`.
- После получения DHCP-аренды ядро автоматически проверяет PXE-сервер
  (`netdiag.c`): TFTP RRQ `pxe-rtos.ipxe` с откатом на `boot.ipxe` (octet,
  повторы, ACK блоков, подсчёт байт/блоков) и HTTP GET `/` (TCP-сокет
  FreeRTOS+TCP; порт 80 для RTOS-сервера, иначе 8081 для основного PXE Studio).
  Результаты показываются на экране статуса в строках `NET`/`DIAG` и пишутся в
  COM1; ошибки TFTP/HTTP не роняют ядро.
- В консоли `freertos>` добавлены команды `net` (link, MAC, IPv4/маска/шлюз/DNS,
  RX/TX/drop, последние результаты TFTP/HTTP), `diag` (повторить проверку) и
  `ping <a.b.c.d>` (4 ICMP echo-запроса через `FreeRTOS_SendPingRequest` и
  `vApplicationPingReplyHook`). Остальные команды и экран статуса сохранены.
- `scripts/build-rtos.sh` компилирует новые x86-исходники и все `.c` стека
  FreeRTOS+TCP, не меняя сборку ARM-сервера `pxe-rtos.elf` и `rtos-demo.*`.
  Проверено в QEMU/KVM с ARM RTOS-сервером: DHCP `192.168.50.100`, TFTP
  `pxe-rtos.ipxe` 901 байт / 2 блока, HTTP `GET /` 200 OK, `ping 192.168.50.1`
  (4/4 ответа), VGA-скриншот и консоль `net`/`ping`/`exit`; также проверен
  DHCP/HTTP через QEMU user-net (10.0.2.15). Все 51 юнит-тест проходят.
