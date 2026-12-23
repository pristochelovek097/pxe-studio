#!/usr/bin/env bash
# Build the portable single-file CLI: dist/pxe-studio-cli (static linux/amd64).
#
# The binary embeds a relocatable CPython build, the pxe_studio package, the
# web assets and bootloader vendor files. No Python or pip is required on the
# target machine. Requires go and network access on the first build only.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="$ROOT/.cache/cli-build"
DIST="$ROOT/dist"
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
PY_SHA256="482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad"

command -v go >/dev/null 2>&1 || { echo "Ошибка: нужен Go (go build)" >&2; exit 1; }
mkdir -p "$BUILD" "$DIST" "$BUILD/tmp"
export TMPDIR="$BUILD/tmp"

PY_TAR="$BUILD/python.tar.gz"
if [ ! -f "$PY_TAR" ]; then
    echo "Скачиваю переносимый Python 3.12 (python-build-standalone)…"
    curl -fL --retry 3 -o "$PY_TAR.part" "$PY_URL"
    mv "$PY_TAR.part" "$PY_TAR"
fi
echo "$PY_SHA256  $PY_TAR" | sha256sum -c --status || {
    echo "Ошибка: контрольная сумма $PY_TAR не совпадает (ожидается $PY_SHA256)" >&2
    exit 1
}

STAGE="$BUILD/stage"
rm -rf "$STAGE"
mkdir -p "$STAGE"
tar -xzf "$PY_TAR" -C "$STAGE"

# Prune things PXE Studio never imports (Tk, tests, pip, headers, docs…).
PY="$STAGE/python"
rm -rf "$PY/include" "$PY/share" "$PY/lib/tcl9" "$PY/lib/tcl9.0" "$PY/lib/tk9.0" \
       "$PY/lib/thread3.0.7" "$PY/lib/itcl4.3.9" "$PY/lib/pkgconfig"
rm -f "$PY"/lib/libtcl* "$PY"/lib/libtk* "$PY"/lib/libpython* "$PY"/lib/libncurses* \
      "$PY"/bin/2to3* "$PY"/bin/idle* "$PY"/bin/pip* "$PY"/bin/pydoc* \
      "$PY"/bin/python3-config "$PY"/bin/python3.12-config
rm -rf "$PY/lib/python3.12/site-packages" "$PY/lib/python3.12/idlelib" \
       "$PY/lib/python3.12/tkinter" "$PY/lib/python3.12/lib2to3" \
       "$PY/lib/python3.12/pydoc_data" "$PY/lib/python3.12/ensurepip" \
       "$PY/lib/python3.12/turtledemo" "$PY/lib/python3.12/turtle.py" \
       "$PY/lib/python3.12/config-3.12-x86_64-linux-gnu" \
       "$PY/lib/python3.12/test" "$PY/lib/python3.12/unittest" \
       "$PY/lib/python3.12/venv" "$PY/lib/python3.12/ensurepip" \
       "$PY/lib/python3.12/sqlite3" "$PY/lib/python3.12/dbm" \
       "$PY/lib/python3.12/curses"
find "$PY/lib/python3.12" -type d -name test -prune -exec rm -rf {} + 2>/dev/null || true
find "$PY/lib/python3.12" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
find "$PY/lib/python3.12" -name '*.pyc' -delete 2>/dev/null || true
rm -f "$PY"/lib/python3.12/lib-dynload/_tkinter* \
      "$PY"/lib/python3.12/lib-dynload/_curses* \
      "$PY"/lib/python3.12/lib-dynload/readline* \
      "$PY"/lib/python3.12/lib-dynload/_sqlite3* \
      "$PY"/lib/python3.12/lib-dynload/_dbm* \
      "$PY"/lib/python3.12/lib-dynload/_gdbm* \
      "$PY"/lib/python3.12/lib-dynload/ossaudiodev* \
      "$PY"/lib/python3.12/lib-dynload/xxsubtype*

# Application payload.
mkdir -p "$STAGE/app"
cp -a "$ROOT/pxe_studio" "$STAGE/app/pxe_studio"
find "$STAGE/app/pxe_studio" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE/app/pxe_studio" -name '*.pyc' -delete
cp -a "$ROOT/vendor" "$STAGE/app/vendor"
cp -a "$ROOT/initrd-assets" "$STAGE/app/initrd-assets"
cat > "$STAGE/app/run_cli.py" <<'PY'
#!/usr/bin/env python3
"""Bootstrap for the embedded portable build."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pxe_studio.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
PY
chmod +x "$STAGE/app/run_cli.py"

echo "Упаковываю payload…"
tar --sort=name --mtime='UTC 2024-01-01' --owner=0 --group=0 --numeric-owner \
    -C "$STAGE" -cf - app python | gzip -9n > "$BUILD/payload.tar.gz"

GOBUILD="$BUILD/gobuild"
rm -rf "$GOBUILD"
mkdir -p "$GOBUILD"
cp "$ROOT/scripts/cli/go.mod" "$ROOT/scripts/cli/main.go" "$GOBUILD/"
cp "$BUILD/payload.tar.gz" "$GOBUILD/payload.tar.gz"
echo "Собираю статический бинарник…"
(cd "$GOBUILD" && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 \
    go build -trimpath -ldflags "-s -w -buildid=" -o "$DIST/pxe-studio-cli" .)
chmod +x "$DIST/pxe-studio-cli"

echo "Готово: $DIST/pxe-studio-cli"
ls -lh "$DIST/pxe-studio-cli" "$BUILD/payload.tar.gz"
if command -v file >/dev/null 2>&1; then file "$DIST/pxe-studio-cli"; fi
