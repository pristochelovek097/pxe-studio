#!/usr/bin/env bash
# Build the PXE Studio RTOS PXE server (FreeRTOS + FreeRTOS+TCP, bare metal).
#
# Everything is compiled from source on this machine:
#   1. clones pinned FreeRTOS-Kernel and FreeRTOS-Plus-TCP into rtos/.deps
#      (override RTOS_DEPS to reuse an existing checkout; missing deps are
#      fetched only once)
#   2. builds the tiny x86 multiboot demo payload (rtos/demo) with gcc -m32
#   3. packs undionly.kpxe, ipxe.efi, pxe-rtos.ipxe and rtos-demo.elf into
#      an arm-none-eabi assembly file using .incbin
#   4. compiles board/syscalls + FreeRTOS kernel + FreeRTOS+TCP + PXE services
#      with arm-none-eabi-gcc and links data/rtos/pxe-rtos.elf
#
# Requirements: git, gcc (with -m32 codegen), ld (binutils), python3,
#               arm-none-eabi-gcc (newlib-nano), arm-none-eabi-size.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RTOS="$ROOT/rtos"
BUILD="${RTOS_BUILD:-$RTOS/build}"
DEPS="${RTOS_DEPS:-$RTOS/.deps}"
OUT="${RTOS_OUT:-$ROOT/data/rtos}"
ARM_GCC="${ARM_GCC:-arm-none-eabi-gcc}"
ARM_SIZE="${ARM_SIZE:-arm-none-eabi-size}"
HOST_GCC="${HOST_GCC:-gcc}"
KERNEL_PIN="c47de1b5fa835d94dca33d393ff0cd9a24fa4945"
TCP_PIN="4310dc20eb8b148022610cf51d7bab8a68b8bf2d"

say() { printf '\033[36m[rtos-build]\033[0m %s\n' "$*"; }
die() { printf '\033[31m[rtos-build] ошибка:\033[0m %s\n' "$*" >&2; exit 1; }

for tool in git "$HOST_GCC" ld python3 "$ARM_GCC" "$ARM_SIZE"; do
    command -v "$tool" >/dev/null 2>&1 || die "не найден инструмент: $tool"
done

KERNEL="$DEPS/FreeRTOS-Kernel"
TCP="$DEPS/FreeRTOS-Plus-TCP"

fetch_dep() {
    local name="$1" url="$2" pin="$3" dir="$4" fallback="${5:-}"
    if [ ! -d "$dir/.git" ]; then
        if [ -n "$fallback" ] && [ -d "$fallback/.git" ]; then
            say "беру $name из локального кэша $fallback ..."
            mkdir -p "$DEPS"
            cp -a "$fallback" "$dir"
        else
            say "клонирую $name ..."
            mkdir -p "$DEPS"
            GIT_TERMINAL_PROMPT=0 git clone --quiet "$url" "$dir" || die "не удалось склонировать $name ($url)"
        fi
    fi
    if [ -n "$pin" ] && [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)" != "$pin" ]; then
        say "переключаю $name на закреплённый коммит ${pin:0:12} ..."
        if ! git -C "$dir" fetch --quiet --depth 1 origin "$pin" 2>/dev/null || \
           ! git -C "$dir" checkout --quiet "$pin" 2>/dev/null; then
            say "предупреждение: не удалось взять ${pin:0:12}, остаюсь на $(git -C "$dir" rev-parse --short HEAD)"
        fi
    fi
}

fetch_dep "FreeRTOS-Kernel" "https://github.com/FreeRTOS/FreeRTOS-Kernel.git" "$KERNEL_PIN" "$KERNEL" \
    "${RTOS_KERNEL_FALLBACK:-$HOME/.cache/rtos-src/FreeRTOS-Kernel}"
fetch_dep "FreeRTOS-Plus-TCP" "https://github.com/FreeRTOS/FreeRTOS-Plus-TCP.git" "$TCP_PIN" "$TCP" \
    "${RTOS_TCP_FALLBACK:-$HOME/.cache/freertos-tcp}"

rm -rf "$BUILD"
mkdir -p "$BUILD/assets" "$BUILD/obj" "$OUT"

# --- 1. x86 multiboot demo payload -----------------------------------------
say "собираю демо-ядро rtos-demo.elf (multiboot, x86) ..."
"$HOST_GCC" -m32 -ffreestanding -fno-pic -fno-pie -fno-stack-protector -fno-builtin \
    -O2 -Wall -Wextra -c "$RTOS/demo/boot.S" -o "$BUILD/obj/boot.o"
"$HOST_GCC" -m32 -ffreestanding -fno-pic -fno-pie -fno-stack-protector -fno-builtin \
    -O2 -Wall -Wextra -c "$RTOS/demo/demo.c" -o "$BUILD/obj/demo.o"
ld -m elf_i386 -T "$RTOS/demo/link.ld" -o "$BUILD/assets/rtos-demo.elf" \
    "$BUILD/obj/boot.o" "$BUILD/obj/demo.o"

# UEFI counterpart of the demo payload (PE32+ EFI application).
say "собираю демо-приложение rtos-demo.efi (UEFI, PE32+) ..."
if command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1; then
    EFI_CC=(x86_64-w64-mingw32-gcc)
elif command -v clang >/dev/null 2>&1; then
    EFI_CC=(clang -target x86_64-unknown-windows)
else
    die "нужен x86_64-w64-mingw32-gcc или clang для сборки UEFI-демо"
fi
command -v lld-link >/dev/null 2>&1 || die "не найден lld-link (нужен пакет lld)"
"${EFI_CC[@]}" -ffreestanding -fno-stack-protector -mno-red-zone -fno-builtin \
    -O2 -Wall -Wextra -c "$RTOS/demo/demo_efi.c" -o "$BUILD/obj/demo_efi.o"
lld-link -subsystem:efi_application -entry:efi_main -nodefaultlib \
    -out:"$BUILD/assets/rtos-demo.efi" "$BUILD/obj/demo_efi.o"

# FreeRTOS kernel for bare-metal 32-bit x86 (real scheduler, PIT tick, tasks).
say "собираю FreeRTOS для x86 (rtos-x86.elf, multiboot) ..."
X86BUILD="$BUILD/x86"
mkdir -p "$X86BUILD"
GI="$("$HOST_GCC" -m32 -print-file-name=include)"
X86CFLAGS=(
    -m32 -march=i686 -ffreestanding -fno-pic -fno-pie -fno-stack-protector
    -mno-red-zone -mno-sse -mno-sse2 -mno-mmx -msoft-float
    -O2 -Wall -Wextra -Wno-unused-parameter -Wno-unused-variable -Wno-unused-but-set-variable
    -nostdinc -isystem "$GI"
    -I"$RTOS/x86/include" -I"$RTOS/x86" -I"$KERNEL/include" -I"$KERNEL/portable/GCC"
    -I"$TCP/source/include" -I"$TCP/source/portable/Compiler/GCC"
)
"$HOST_GCC" "${X86CFLAGS[@]}" -c "$RTOS/x86/boot.S" -o "$X86BUILD/boot.o"
"$HOST_GCC" "${X86CFLAGS[@]}" -c "$RTOS/x86/port_asm.S" -o "$X86BUILD/port_asm.o"
"$HOST_GCC" "${X86CFLAGS[@]}" -c "$RTOS/x86/port.c" -o "$X86BUILD/port.o"
"$HOST_GCC" "${X86CFLAGS[@]}" -c "$RTOS/x86/e1000.c" -o "$X86BUILD/e1000.o"
"$HOST_GCC" "${X86CFLAGS[@]}" -c "$RTOS/x86/netdiag.c" -o "$X86BUILD/netdiag.o"
"$HOST_GCC" "${X86CFLAGS[@]}" -c "$RTOS/x86/main.c" -o "$X86BUILD/main.o"
for src in tasks.c list.c queue.c event_groups.c; do
    "$HOST_GCC" "${X86CFLAGS[@]}" -c "$KERNEL/$src" -o "$X86BUILD/$src.o"
done
"$HOST_GCC" "${X86CFLAGS[@]}" -c "$KERNEL/portable/MemMang/heap_4.c" -o "$X86BUILD/heap_4.o"
for src in "$TCP"/source/*.c "$TCP/source/portable/BufferManagement/BufferAllocation_2.c"; do
    base="$(basename "$src" .c)"
    "$HOST_GCC" "${X86CFLAGS[@]}" -c "$src" -o "$X86BUILD/tcp_$base.o"
done
"$HOST_GCC" -m32 -nostdlib -no-pie -Wl,--build-id=none -Wl,-T,"$RTOS/x86/link.ld" \
    -o "$X86BUILD/rtos-x86.elf" "$X86BUILD"/*.o "$("$HOST_GCC" -m32 -print-libgcc-file-name)"

# --- 2. flash assets ---------------------------------------------------------
cp "$ROOT/vendor/ipxe/undionly.kpxe" "$BUILD/assets/undionly.kpxe"
cp "$ROOT/vendor/uefi/ipxe.efi" "$BUILD/assets/ipxe.efi"
cp "$RTOS/assets/pxe-rtos.ipxe" "$BUILD/assets/pxe-rtos.ipxe"

python3 - "$BUILD/assets" "$BUILD/assets.S" <<'PY'
import sys
from pathlib import Path
assets_dir = Path(sys.argv[1])
out = Path(sys.argv[2])
items = [("undionly.kpxe", "asset_undionly"), ("ipxe.efi", "asset_ipxe_efi"),
         ("pxe-rtos.ipxe", "asset_script"), ("rtos-demo.elf", "asset_demo"),
         ("rtos-demo.efi", "asset_demo_efi")]
lines = ['/* generated by scripts/build-rtos.sh — embedded flash assets */',
         '.section .rodata.assets,"a",%progbits', '.balign 4', '']
for fname, sym in items:
    p = assets_dir / fname
    lines += [f'.global {sym}_start', f'.global {sym}_end', '.balign 4',
              f'{sym}_start:', f'.incbin "{p}"', f'{sym}_end:', '']
out.write_text('\n'.join(lines) + '\n')
PY
say "ассеты: $(du -ch "$BUILD"/assets/* | tail -1 | cut -f1)"

# --- 3. FreeRTOS + FreeRTOS+TCP + PXE services ------------------------------
say "компилирую FreeRTOS + FreeRTOS+TCP + PXE-сервер (arm-none-eabi-gcc) ..."
CFLAGS=(
    -mthumb -mcpu=cortex-m3 -Os -ffunction-sections -fdata-sections
    -Wall -Wextra -Wno-unused-parameter -Wno-unused-variable -Wno-unused-but-set-variable
    -I"$RTOS/config" -I"$RTOS/src" -I"$RTOS/board" -I"$RTOS/board/CMSIS"
    -I"$KERNEL/include" -I"$KERNEL/portable/GCC/ARM_CM3"
    -I"$TCP/source/include"
    -I"$TCP/source/portable/NetworkInterface/MPS2_AN385/ether_lan9118"
    -I"$TCP/source/portable/Compiler/GCC"
)
LDFLAGS=(
    -T "$RTOS/board/mps2_m3.ld"
    -Xlinker --gc-sections
    -Xlinker "-Map=$BUILD/pxe-rtos.map"
    -nostartfiles -specs=nano.specs -specs=nosys.specs -specs=rdimon.specs
)

"$ARM_GCC" "${CFLAGS[@]}" "${LDFLAGS[@]}" -o "$BUILD/pxe-rtos.elf" \
    "$RTOS/board/startup.c" "$RTOS/board/syscalls.c" \
    "$RTOS/src/main.c" "$RTOS/src/dhcp_server.c" "$RTOS/src/tftp_server.c" "$RTOS/src/http_server.c" \
    "$BUILD/assets.S" \
    "$KERNEL/tasks.c" "$KERNEL/list.c" "$KERNEL/queue.c" "$KERNEL/event_groups.c" \
    "$KERNEL/portable/GCC/ARM_CM3/port.c" "$KERNEL/portable/MemMang/heap_3.c" \
    "$TCP"/source/*.c \
    "$TCP/source/portable/BufferManagement/BufferAllocation_2.c" \
    "$TCP/source/portable/NetworkInterface/MPS2_AN385/NetworkInterface.c" \
    "$TCP/source/portable/NetworkInterface/MPS2_AN385/ether_lan9118/smsc9220_eth_drv.c"

"$ARM_SIZE" "$BUILD/pxe-rtos.elf"
cp "$BUILD/pxe-rtos.elf" "$OUT/pxe-rtos.elf"
cp "$BUILD/assets/rtos-demo.elf" "$OUT/rtos-demo.elf"
cp "$BUILD/assets/rtos-demo.efi" "$OUT/rtos-demo.efi"
cp "$X86BUILD/rtos-x86.elf" "$OUT/rtos-x86.elf"

# --- 4. metadata for the web UI ---------------------------------------------
python3 - "$BUILD" "$OUT" "$KERNEL" "$TCP" "$ARM_GCC" <<'PY'
import datetime, hashlib, json, platform, subprocess, sys
from pathlib import Path
build, out, kernel, tcp, arm_gcc = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5]
elf = out / "pxe-rtos.elf"
def rev(d):
    try:
        return subprocess.check_output(["git", "-C", str(d), "rev-parse", "--short=12", "HEAD"], text=True).strip()
    except Exception:
        return "?"
try:
    compiler = subprocess.check_output([arm_gcc, "--version"], text=True).splitlines()[0].strip()
except Exception:
    compiler = arm_gcc
meta = {
    "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    "built_ts": datetime.datetime.now().timestamp(),
    "elf": "pxe-rtos.elf",
    "elf_bytes": elf.stat().st_size,
    "sha256": hashlib.sha256(elf.read_bytes()).hexdigest(),
    "kernel_commit": rev(kernel),
    "tcp_commit": rev(tcp),
    "compiler": compiler,
    "host": platform.node(),
    "assets": {p.name: p.stat().st_size for p in sorted((build / "assets").iterdir())},
}
(out / "build.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(meta, ensure_ascii=False, indent=2))
PY

sha256sum "$OUT/pxe-rtos.elf" | awk '{print $1}' > "$OUT/pxe-rtos.sha256"
say "готово: $OUT/pxe-rtos.elf ($(stat -c%s "$OUT/pxe-rtos.elf") байт)"
