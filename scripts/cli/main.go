// Static launcher for the portable PXE Studio CLI build.
//
// A fully static Go binary with an embedded tar.gz payload containing a
// relocatable CPython distribution plus the pxe_studio package, web assets and
// bootloader vendor files. On first run the payload is unpacked into the
// user's cache directory; the embedded interpreter is then executed with the
// original command-line arguments, so no Python or pip is needed on the host.
package main

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
)

//go:embed payload.tar.gz
var payloadFS embed.FS

const pyRelative = "python/bin/python3.12"

func cacheRoot() string {
	if xdg := os.Getenv("XDG_CACHE_HOME"); xdg != "" {
		return filepath.Join(xdg, "pxe-studio-cli")
	}
	home, err := os.UserHomeDir()
	if err != nil || home == "" {
		return filepath.Join(os.TempDir(), "pxe-studio-cli")
	}
	return filepath.Join(home, ".cache", "pxe-studio-cli")
}

func extractPayload(dst string) error {
	data, err := payloadFS.ReadFile("payload.tar.gz")
	if err != nil {
		return err
	}
	gz, err := gzip.NewReader(bytes.NewReader(data))
	if err != nil {
		return err
	}
	defer gz.Close()
	tr := tar.NewReader(gz)
	for {
		hdr, err := tr.Next()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return err
		}
		name := filepath.Clean(hdr.Name)
		if name == "." || name == "" || filepath.IsAbs(name) || strings.HasPrefix(name, ".."+string(os.PathSeparator)) || name == ".." {
			continue
		}
		target := filepath.Join(dst, name)
		mode := hdr.FileInfo().Mode()
		switch hdr.Typeflag {
		case tar.TypeDir:
			if err := os.MkdirAll(target, 0o755); err != nil {
				return err
			}
		case tar.TypeReg, tar.TypeRegA:
			if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
				return err
			}
			if err := os.RemoveAll(target); err != nil {
				return err
			}
			f, err := os.OpenFile(target, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, mode.Perm()|0o600)
			if err != nil {
				return err
			}
			if _, err := io.Copy(f, tr); err != nil {
				f.Close()
				return err
			}
			if err := f.Close(); err != nil {
				return err
			}
			if err := os.Chmod(target, mode.Perm()); err != nil {
				return err
			}
		case tar.TypeSymlink:
			if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
				return err
			}
			if err := os.RemoveAll(target); err != nil {
				return err
			}
			if err := os.Symlink(hdr.Linkname, target); err != nil {
				return err
			}
		case tar.TypeLink:
			if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
				return err
			}
			if err := os.RemoveAll(target); err != nil {
				return err
			}
			if err := os.Link(filepath.Join(dst, hdr.Linkname), target); err != nil {
				return err
			}
		}
	}
	return nil
}

func ensureExtracted() (string, error) {
	data, err := payloadFS.ReadFile("payload.tar.gz")
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(data)
	version := hex.EncodeToString(sum[:8])
	root := filepath.Join(cacheRoot(), version)
	py := filepath.Join(root, filepath.FromSlash(pyRelative))
	run := filepath.Join(root, "app", "run_cli.py")
	if _, err := os.Stat(py); err == nil {
		if _, err := os.Stat(run); err == nil {
			return root, nil
		}
	}
	if err := os.MkdirAll(cacheRoot(), 0o755); err != nil {
		return "", err
	}
	tmp, err := os.MkdirTemp(cacheRoot(), ".extract-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(tmp)
	if err := extractPayload(tmp); err != nil {
		return "", fmt.Errorf("распаковка встроенных файлов: %w", err)
	}
	// Mark the cache directory read-only for the owning user? No: CLI updates
	// user data separately; the code cache only needs to be executable.
	if err := os.Rename(tmp, root); err != nil {
		if _, statErr := os.Stat(py); statErr == nil {
			return root, nil // another process won the race
		}
		return "", err
	}
	return root, nil
}

func main() {
	if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" {
		fmt.Fprintln(os.Stderr, "pxe-studio-cli: этот бинарник собран для linux/amd64")
		os.Exit(1)
	}
	root, err := ensureExtracted()
	if err != nil {
		fmt.Fprintf(os.Stderr, "pxe-studio-cli: %v\n", err)
		os.Exit(1)
	}
	exe := filepath.Join(root, "python", "bin", "python3.12")
	script := filepath.Join(root, "app", "run_cli.py")
	args := append([]string{exe, script}, os.Args[1:]...)
	env := append(os.Environ(), "PXE_STUDIO_EMBEDDED=1")
	// Replace the launcher process so signals, exit codes and sudo re-exec
	// behave exactly as if the embedded Python had been started directly.
	if err := syscall.Exec(exe, args, env); err != nil {
		fmt.Fprintf(os.Stderr, "pxe-studio-cli: не удалось запустить встроенный Python: %v\n", err)
		os.Exit(1)
	}
}
