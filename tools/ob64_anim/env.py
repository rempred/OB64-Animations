"""Environment discovery and Windows-safe filesystem helpers for ob64_anim."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def package_dir() -> Path:
    return Path(__file__).resolve().parent


def tools_dir() -> Path:
    return package_dir().parent


def repo_root() -> Path:
    return tools_dir().parent


def build_dir() -> Path:
    d = package_dir() / "_build"
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_blender() -> Path | None:
    env = os.environ.get("BLENDER_EXE")
    if env and Path(env).is_file():
        return Path(env)
    found = shutil.which("blender")
    if found:
        return Path(found)
    if sys.platform == "win32":
        base = Path(r"C:\Program Files\Blender Foundation")
        if base.is_dir():
            candidates = sorted(base.glob("Blender */blender.exe"), reverse=True)
            if candidates:
                return candidates[0]
    elif sys.platform == "darwin":
        mac = Path("/Applications/Blender.app/Contents/MacOS/Blender")
        if mac.is_file():
            return mac
    return None


def find_ffmpeg() -> Path | None:
    env = os.environ.get("FFMPEG_EXE")
    if env and Path(env).is_file():
        return Path(env)
    found = shutil.which("ffmpeg")
    return Path(found) if found else None


def find_ffprobe() -> Path | None:
    env = os.environ.get("FFPROBE_EXE")
    if env and Path(env).is_file():
        return Path(env)
    found = shutil.which("ffprobe")
    if found:
        return Path(found)
    ff = find_ffmpeg()
    if ff:
        sib = ff.with_name("ffprobe" + ff.suffix)
        if sib.is_file():
            return sib
    return None


def find_node() -> Path | None:
    env = os.environ.get("NODE_EXE")
    if env and Path(env).is_file():
        return Path(env)
    found = shutil.which("node")
    return Path(found) if found else None


def find_browser() -> Path | None:
    env = os.environ.get("OB64_CHROME_EXE") or os.environ.get("CHROME_EXE")
    if env and Path(env).is_file():
        return Path(env)
    for name in ("chrome", "chromium", "chromium-browser", "google-chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return Path(found)
    if sys.platform == "win32":
        candidates = [
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ]
        for c in candidates:
            if c.is_file():
                return c
    elif sys.platform == "darwin":
        mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        if mac.is_file():
            return mac
    return None


def find_vcvars64() -> Path | None:
    env = os.environ.get("VCVARS64")
    if env and Path(env).is_file():
        return Path(env)
    if sys.platform != "win32":
        return None
    vswhere = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    if vswhere.is_file():
        try:
            inst = subprocess.check_output(
                [str(vswhere), "-latest", "-products", "*", "-property", "installationPath"],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            if inst:
                cand = Path(inst) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
                if cand.is_file():
                    return cand
        except Exception:
            pass
    return None


def find_cpp_compiler() -> tuple[str, Path] | None:
    if sys.platform == "win32":
        vc = find_vcvars64()
        if vc:
            return ("msvc", vc)
    for name in ("g++", "clang++", "c++"):
        found = shutil.which(name)
        if found:
            return (name, Path(found))
    return None


def safe_copy_file(src: Path, dst: Path) -> None:
    """Copy a file while preserving destination folder NTFS ACL inheritance.

    On Windows, moving a file out of tempfile.TemporaryDirectory() via Path.replace()
    carries the restricted temporary directory DACL onto the destination file, which
    can lock the file under sandboxed accounts. Copying bytes directly into the
    destination directory ensures inherited workspace permissions are preserved.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".writing")
    try:
        shutil.copyfile(src, tmp)
        # Writing tmp inside dst.parent already gives it dst.parent's inherited ACLs.
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def safe_write_bytes(dst: Path, data: bytes) -> None:
    """Atomically write bytes inside dst.parent so destination ACLs are inherited."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".writing")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def safe_write_text(dst: Path, text: str, encoding: str = "utf-8") -> None:
    safe_write_bytes(dst, text.encode(encoding))


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, data: Any, indent: int = 2) -> None:
    safe_write_text(path, json.dumps(data, indent=indent) + "\n")


def run_blender_script(
    blend_path: Path | None,
    script_path: Path,
    script_args: list[str],
    threads: int = 4,
    factory_startup: bool = False,
) -> subprocess.CompletedProcess[str]:
    blender = find_blender()
    if not blender:
        raise FileNotFoundError("Blender executable not found. Set BLENDER_EXE or add blender to PATH.")
    cmd = [str(blender), "-b"]
    if factory_startup:
        cmd.append("--factory-startup")
    if blend_path is not None:
        cmd.append(str(blend_path.resolve()))
    cmd.extend(["-t", str(threads), "--python-exit-code", "1", "--python", str(script_path.resolve()), "--"])
    cmd.extend(script_args)
    return subprocess.run(cmd, check=True, text=True)
