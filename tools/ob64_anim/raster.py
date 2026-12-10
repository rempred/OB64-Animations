"""Dual-layer orthographic z-buffered software rasterizer (C++ DLL with NumPy fallback)."""

from __future__ import annotations

import ctypes
import hashlib
import subprocess
import sys
from pathlib import Path
from typing import Any

from .env import build_dir, find_cpp_compiler, package_dir

_CACHED_FN = None
_CACHED_BACKEND = None


def _lib_filename() -> str:
    if sys.platform == "win32":
        return "raster.dll"
    if sys.platform == "darwin":
        return "libraster.dylib"
    return "libraster.so"


def ensure_native_library(force_rebuild: bool = False) -> Path | None:
    """Compile raster.cpp into tools/ob64_anim/_build/ when a C++ compiler is available."""
    src = package_dir() / "raster.cpp"
    out_dir = build_dir()
    lib_path = out_dir / _lib_filename()
    stamp = out_dir / "raster.sha256"
    src_hash = hashlib.sha256(src.read_bytes()).hexdigest()

    if not force_rebuild and lib_path.is_file() and stamp.is_file() and stamp.read_text().strip() == src_hash:
        return lib_path

    compiler = find_cpp_compiler()
    if not compiler:
        return None
    kind, tool_path = compiler

    try:
        if kind == "msvc":
            bat = out_dir / "build_raster.cmd"
            bat.write_text(
                f'@echo off\n'
                f'call "{tool_path}" >nul\n'
                f'cl /nologo /std:c++20 /O2 /LD /Fe:"{lib_path}" /Fo:"{out_dir / "raster.obj"}" "{src}"\n',
                encoding="utf-8",
            )
            subprocess.run(["cmd.exe", "/c", str(bat)], check=True, cwd=str(out_dir), capture_output=True, text=True)
        else:
            flag = "-dynamiclib" if sys.platform == "darwin" else "-shared"
            subprocess.run(
                [str(tool_path), "-std=c++20", "-O3", "-fPIC", flag, str(src), "-o", str(lib_path)],
                check=True,
                capture_output=True,
                text=True,
            )
        stamp.write_text(src_hash, encoding="utf-8")
        return lib_path
    except Exception:
        return None


def _load_native_fn():
    global _CACHED_FN, _CACHED_BACKEND
    if _CACHED_BACKEND is not None:
        return _CACHED_FN
    lib_path = ensure_native_library()
    if lib_path and lib_path.is_file():
        lib = ctypes.CDLL(str(lib_path))
        fn = lib.plates
        ptr = ctypes.c_void_p
        c_int = ctypes.c_int
        fn.argtypes = [c_int, c_int, c_int, ptr, ptr, ptr, ptr, ptr, c_int, ptr, c_int, c_int, ptr, ptr]
        fn.restype = None
        _CACHED_FN = fn
        _CACHED_BACKEND = "cpp"
        return fn
    _CACHED_BACKEND = "numpy"
    return None


def backend_name() -> str:
    _load_native_fn()
    return _CACHED_BACKEND or "numpy"


def raster_numpy(
    size: tuple[int, int],
    pts: Any,
    faces: Any,
    uv: Any,
    light: Any,
    part: Any,
    tex: Any,
) -> tuple[Any, Any]:
    """Pure-NumPy fallback matching raster.cpp for environments without a C++ compiler."""
    import numpy as np

    w, h = size
    th, tw, _ = tex.shape
    db = np.full((h, w), -1e20, dtype=np.float32)
    ds = np.full((h, w), -1e20, dtype=np.float32)
    body = np.zeros((h, w, 4), dtype=np.uint8)
    equip = np.zeros((h, w, 4), dtype=np.uint8)

    for t in range(len(faces)):
        a, b, c = int(faces[t, 0]), int(faces[t, 1]), int(faces[t, 2])
        A, B, C = pts[a], pts[b], pts[c]
        u, v = float(B[0] - A[0]), float(B[1] - A[1])
        x, y = float(C[0] - A[0]), float(C[1] - A[1])
        det = u * y - v * x
        if abs(det) < 1e-7:
            continue
        is_equip = int(part[t]) != 0
        depth = ds if is_equip else db
        rgba = equip if is_equip else body

        l = max(0, int(np.ceil(min(A[0], B[0], C[0]) - 0.5)))
        r = min(w - 1, int(np.floor(max(A[0], B[0], C[0]) - 0.5)))
        top = max(0, int(np.ceil(min(A[1], B[1], C[1]) - 0.5)))
        bot = min(h - 1, int(np.floor(max(A[1], B[1], C[1]) - 0.5)))
        if l > r or top > bot:
            continue

        xs = np.arange(l, r + 1, dtype=np.float32) + 0.5 - A[0]
        ys = np.arange(top, bot + 1, dtype=np.float32) + 0.5 - A[1]
        dx, dy = np.meshgrid(xs, ys)
        hb = (dx * y - dy * x) / det
        kb = (u * dy - v * dx) / det
        gb = 1.0 - hb - kb
        inside = (hb >= -1e-5) & (kb >= -1e-5) & (gb >= -1e-5)
        if not np.any(inside):
            continue

        z = gb * A[2] + hb * B[2] + kb * C[2]
        sub_d = depth[top : bot + 1, l : r + 1]
        mask = inside & (z > sub_d)
        if not np.any(mask):
            continue

        sub_d[mask] = z[mask]
        tri_uv = uv[t]
        U = gb[mask] * tri_uv[0, 0] + hb[mask] * tri_uv[1, 0] + kb[mask] * tri_uv[2, 0]
        F = gb[mask] * tri_uv[0, 1] + hb[mask] * tri_uv[1, 1] + kb[mask] * tri_uv[2, 1]
        tx = np.clip((U * tw).astype(np.int32), 0, tw - 1)
        ty = np.clip(((1.0 - F) * th).astype(np.int32), 0, th - 1)
        col = tex[ty, tx].astype(np.float32)
        lv = (gb[mask] * light[a] + hb[mask] * light[b] + kb[mask] * light[c])[:, None]
        rgb = np.clip(np.floor(col * lv + 0.5), 0, 255).astype(np.uint8)
        sub_rgba = rgba[top : bot + 1, l : r + 1]
        sub_rgba[mask, :3] = rgb
        sub_rgba[mask, 3] = 255

    equip[ds < db] = 0
    return body, equip


def raster_plates(
    world_xyz: Any,
    faces: Any,
    uv: Any,
    part: Any,
    view_dir: tuple[float, float, float],
    size: tuple[int, int],
    scale: float,
    center: tuple[float, float, float],
    tex_rgb: Any,
    normals: Any | None = None,
    key_light_dir: tuple[float, float, float] = (-0.45, -0.50, 0.74),
    force_numpy: bool = False,
) -> tuple[Any, Any]:
    """Rasterize world-space triangles into (body_rgba, occluded_equip_rgba)."""
    import numpy as np

    v = np.asarray(view_dir, dtype=np.float64)
    v /= np.linalg.norm(v)
    right = np.cross([0.0, 0.0, 1.0], v)
    right /= np.linalg.norm(right)
    up = np.cross(v, right)
    axes = np.array([right, -up, v], dtype=np.float64)

    delta = np.asarray(world_xyz, dtype=np.float64) - np.asarray(center, dtype=np.float64)
    pts = delta @ axes.T
    pts[:, :2] = pts[:, :2] * float(scale) + np.array([size[0] / 2.0, size[1] / 2.0])
    pts_f = np.ascontiguousarray(pts, dtype=np.float32)

    if normals is None:
        light = np.ones(len(pts_f), dtype=np.float32)
    else:
        nrm = np.asarray(normals, dtype=np.float64)
        lvec = np.asarray(key_light_dir, dtype=np.float64)
        light = np.clip(0.82 + 0.21 * (nrm @ lvec) + 0.08 * (nrm @ v), 0.65, 1.12).astype(np.float32)
    light = np.ascontiguousarray(light, dtype=np.float32)

    faces_i = np.ascontiguousarray(faces, dtype=np.int32)
    uv_f = np.ascontiguousarray(uv, dtype=np.float32)
    part_b = np.ascontiguousarray(part, dtype=np.uint8)
    tex_c = np.ascontiguousarray(tex_rgb, dtype=np.uint8)
    if tex_c.ndim != 3 or tex_c.shape[2] != 3:
        raise ValueError(f"Expected HxWx3 RGB texture array, got shape {tex_c.shape}")
    th, tw, _ = tex_c.shape

    fn = None if force_numpy else _load_native_fn()
    if fn is None:
        return raster_numpy(size, pts_f, faces_i, uv_f, light, part_b, tex_c)

    body = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    equip = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    fn(
        int(size[0]),
        int(size[1]),
        len(pts_f),
        pts_f.ctypes.data,
        faces_i.ctypes.data,
        uv_f.ctypes.data,
        light.ctypes.data,
        part_b.ctypes.data,
        len(faces_i),
        tex_c.ctypes.data,
        int(tw),
        int(th),
        body.ctypes.data,
        equip.ctypes.data,
    )
    return body, equip
