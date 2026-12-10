"""Environment preflight checks for the ob64_anim headless Blender pipeline."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .env import (
    find_blender,
    find_browser,
    find_cpp_compiler,
    find_ffmpeg,
    find_ffprobe,
    find_node,
    repo_root,
)
from .raster import backend_name, ensure_native_library


def _first_line(cmd: list[str]) -> str:
    return subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT).splitlines()[0].strip()


def run_doctor(strict: bool = False) -> int:
    ok = True
    checks: list[tuple[str, str, str]] = []

    def record(name: str, status: str, detail: str) -> None:
        nonlocal ok
        if status == "FAIL":
            ok = False
        checks.append((name, status, detail))

    # Python packages (Pillow required on host; NumPy optional on host because Blender bundles NumPy)
    try:
        import PIL

        pil_ver = PIL.__version__
    except Exception as exc:
        pil_ver = None
        record("Python + Pillow", "FAIL", f"Missing Pillow: {exc}. Run: pip install pillow")
    if pil_ver is not None:
        try:
            import numpy as np

            record("Python + Pillow", "OK", f"Python {sys.version.split()[0]}, Pillow {pil_ver}, NumPy {np.__version__}")
        except Exception:
            record(
                "Python + Pillow",
                "OK",
                f"Python {sys.version.split()[0]}, Pillow {pil_ver} (host NumPy absent; Blender bundles NumPy)",
            )

    # Blender
    blender = find_blender()
    if blender:
        try:
            ver = _first_line([str(blender), "--version"])
            record("Blender CLI", "OK", f"{ver} ({blender})")
        except Exception as exc:
            record("Blender CLI", "FAIL", f"Found {blender} but failed to launch: {exc}")
    else:
        record("Blender CLI", "FAIL", "Not found. Install Blender 5.x or set BLENDER_EXE.")

    # FFmpeg + VP9 + x264
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        try:
            ver = _first_line([str(ffmpeg), "-version"])
            encs = subprocess.check_output([str(ffmpeg), "-hide_banner", "-encoders"], text=True, stderr=subprocess.STDOUT)
            has_vp9 = "libvpx-vp9" in encs
            has_x264 = "libx264" in encs
            if has_vp9 and has_x264:
                record("FFmpeg", "OK", f"{ver} (libvpx-vp9 + libx264)")
            else:
                record("FFmpeg", "WARN", f"{ver} (vp9={has_vp9}, x264={has_x264})")
        except Exception as exc:
            record("FFmpeg", "FAIL", str(exc))
    else:
        record("FFmpeg", "FAIL", "Not found. Install FFmpeg with libvpx-vp9 and libx264.")

    ffprobe = find_ffprobe()
    record("FFprobe", "OK" if ffprobe else "FAIL", str(ffprobe or "Not found alongside FFmpeg"))

    # Node + Headless Chrome/Edge (optional for CDP playback check)
    node = find_node()
    if node:
        try:
            record("Node.js", "OK", f"{_first_line([str(node), '--version'])} ({node})")
        except Exception as exc:
            record("Node.js", "WARN", str(exc))
    else:
        record("Node.js", "WARN", "Not found (needed only for headless browser Review.html playback test)")

    browser = find_browser()
    record(
        "Headless Browser",
        "OK" if browser else "WARN",
        str(browser or "Chrome/Edge not found (optional; set OB64_CHROME_EXE for CDP playback test)"),
    )

    # C++ compiler & rasterizer library
    comp = find_cpp_compiler()
    lib = ensure_native_library()
    if lib and lib.is_file():
        record("Rasterizer", "OK", f"Native C++ library ready ({backend_name()}): {lib}")
    elif comp:
        record("Rasterizer", "WARN", f"Compiler {comp[0]} found but build failed; using NumPy fallback")
    else:
        record("Rasterizer", "WARN", "No C++ compiler found; using pure-NumPy fallback (slower)")

    # Git LFS
    try:
        lfs = _first_line(["git", "lfs", "version"])
        record("Git LFS", "OK", lfs)
    except Exception:
        record("Git LFS", "WARN", "git-lfs not found (required to pull/push Blender-Sources/*.blend)")

    # Workspace write permission sanity check
    root = repo_root()
    probe = root / "_staging" / ".doctor_write_test"
    try:
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        assert probe.read_text(encoding="utf-8") == "ok"
        probe.unlink()
        try:
            probe.parent.rmdir()
        except OSError:
            pass
        record("Workspace I/O", "OK", f"Read/write verified in {root}")
    except Exception as exc:
        record("Workspace I/O", "FAIL", f"Permission error in {root}: {exc}")

    # Optional Lordly Caliber native importer check
    from .native_validator import _discover_native_env

    native_env = _discover_native_env()
    if native_env:
        ed_root, qt_root = native_env
        record("Lordly Caliber Native", "OK", f"Editor={ed_root}, Qt={qt_root.parent.name}")
    else:
        record("Lordly Caliber Native", "INFO", "OB64_EDITOR_ROOT not set (pure-Python importer parity checks still active)")

    print("OB64 Animation Pipeline Doctor")
    print("=" * 60)
    for name, status, detail in checks:
        print(f"  [{status:4s}] {name:24s} {detail}")
    print("=" * 60)
    if not ok or (strict and any(s == "WARN" for _, s, _ in checks)):
        return 1
    return 0
