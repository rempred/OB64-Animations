"""Host-side wrapper for headless Blender plate rendering."""

from __future__ import annotations

from pathlib import Path

from .env import package_dir, read_json, run_blender_script


def render_class(
    config_path: Path,
    out_dir: Path,
    blend_override: Path | None = None,
    hd: bool = False,
    backend: str = "raster",
    actions: list[str] | None = None,
    threads: int = 4,
    force_numpy: bool = False,
) -> Path:
    cfg = read_json(config_path)
    blend_path = blend_override or (config_path.parent / cfg["scene"]["blend"]).resolve()
    args = ["--config", str(config_path.resolve()), "--out", str(out_dir.resolve()), "--backend", backend]
    if hd:
        args.append("--hd")
    if force_numpy:
        args.append("--force-numpy")
    if actions:
        args.append("--actions")
        args.extend(actions)
    run_blender_script(blend_path, package_dir() / "blender_render.py", args, threads=threads)
    return out_dir / "metrics.json"
