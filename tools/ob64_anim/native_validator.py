"""Optional Lordly Caliber C++ native importer test runner (stored in gitignored tools/native_validator/build)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

from .env import find_vcvars64, tools_dir

NATIVE_MAIN_CPP = r"""#include "engine/animation_file_import.h"
#include <QCoreApplication>
#include <QDir>
#include <QDirIterator>
#include <iostream>

int main(int argc, char** argv) {
    QCoreApplication app(argc, argv);
    if (argc < 7) {
        std::cerr << "Usage: main.exe <class_dir> <width> <height> <origin_x> <origin_y> <expected_tracks>\n";
        return 1;
    }
    const QString root = QString::fromLocal8Bit(argv[1]);
    const int expW = std::atoi(argv[2]);
    const int expH = std::atoi(argv[3]);
    const int expOx = std::atoi(argv[4]);
    const int expOy = std::atoi(argv[5]);
    const int expTracks = std::atoi(argv[6]);

    QDirIterator it(root, {"Timed.zip"}, QDir::Files, QDirIterator::Subdirectories);
    int count = 0;
    while (it.hasNext()) {
        const QString path = it.next();
        try {
            auto timed = lordly::importAnimationFiles({path});
            QDir dir = it.fileInfo().dir();
            QStringList pngs;
            for (const auto& name : dir.entryList({"*.png"}, QDir::Files, QDir::Name)) {
                pngs << dir.absoluteFilePath(name);
            }
            auto loose = lordly::importAnimationFiles(pngs);
            if (timed.anchor != QPoint(expOx, expOy) || timed.size != QSize(expW, expH) ||
                loose.size != timed.size || timed.frames.empty() || loose.frames.empty()) {
                std::cerr << "Dimension/anchor mismatch in " << path.toStdString() << "\n";
                return 2;
            }
        } catch (const std::exception& ex) {
            std::cerr << path.toStdString() << " " << ex.what() << "\n";
            return 3;
        }
        ++count;
    }
    std::cout << count << " timed ZIP imports and " << count << " loose PNG sequence imports passed\n";
    return count == expTracks ? 0 : 4;
}
"""


def _discover_native_env() -> tuple[Path, Path] | None:
    ed_env = os.environ.get("OB64_EDITOR_ROOT")
    qt_env = os.environ.get("OB64_QT_ROOT")
    ed = Path(ed_env) if ed_env else None
    qt = Path(qt_env) if qt_env else None

    if ed is None:
        cand = Path.home() / "Projects" / "OgreBattlel64" / "editor"
        if (cand / "native" / "build" / "Release" / "lordly_engine.lib").is_file():
            ed = cand
    if qt is None:
        qt_root = Path.home() / ".codex" / "lordly-native-toolchain" / "Qt"
        if qt_root.is_dir():
            cands = sorted(qt_root.glob("*/msvc*_64"), reverse=True)
            if cands:
                qt = cands[0]

    if ed and qt and (ed / "native" / "build" / "Release" / "lordly_engine.lib").is_file() and (qt / "bin" / "Qt6Core.dll").is_file():
        return ed, qt
    return None


def ensure_native_validator_exe(force_rebuild: bool = False) -> tuple[Path, Path] | None:
    """Compile parameterized Lordly Caliber C++ validator into persistent tools/native_validator/build/."""
    env = _discover_native_env()
    vcvars = find_vcvars64()
    if not env or not vcvars:
        return None
    ed, qt = env
    bdir = tools_dir() / "native_validator" / "build"
    bdir.mkdir(parents=True, exist_ok=True)
    exe = bdir / "ob64_native_check.exe"
    src = bdir / "main.cpp"

    if not force_rebuild and exe.is_file() and src.is_file() and src.read_text(encoding="utf-8") == NATIVE_MAIN_CPP:
        return exe, qt / "bin"

    src.write_text(NATIVE_MAIN_CPP, encoding="utf-8")
    native_dir = ed / "native"
    bat = bdir / "build.cmd"
    bat.write_text(
        f'@echo off\n'
        f'call "{vcvars}" >nul\n'
        f'cl /nologo /std:c++20 /Zc:__cplusplus /permissive- /EHsc /O2 /MD '
        f'/I"{native_dir}" /I"{qt / "include"}" /I"{qt / "include" / "QtCore"}" /I"{qt / "include" / "QtGui"}" '
        f'"{src}" /Fe:"{exe}" /link /LIBPATH:"{qt / "lib"}" "{native_dir / "build" / "Release" / "lordly_engine.lib"}" Qt6Core.lib Qt6Gui.lib\n',
        encoding="utf-8",
    )
    subprocess.run(["cmd.exe", "/c", str(bat)], check=True, cwd=str(bdir), capture_output=True, text=True)
    return exe, qt / "bin"


def run_native_importer_on_archive(archive_path: Path, summary: dict) -> str | None:
    """Run the real compiled Lordly Caliber C++ importer on an extracted class ZIP when available."""
    built = ensure_native_validator_exe()
    if built is None:
        return None
    exe, qt_bin = built
    env = os.environ.copy()
    env["PATH"] = f"{qt_bin}{os.pathsep}{env.get('PATH', '')}"

    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(archive_path) as zf:
            zf.extractall(tmp)
        class_dir = Path(tmp) / summary["class"]
        proc = subprocess.run(
            [
                str(exe),
                str(class_dir),
                str(summary["canvas"][0]),
                str(summary["canvas"][1]),
                str(summary["origin"]["x"]),
                str(summary["origin"]["y"]),
                str(summary["tracks"]),
            ],
            check=True,
            env=env,
            text=True,
            capture_output=True,
        )
        return proc.stdout.strip()
