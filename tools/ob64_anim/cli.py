"""Command-line interface for the shared OB64 headless Blender animation toolkit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .doctor import run_doctor
from .env import read_json, repo_root
from .pack import pack_from_plates, refresh_pack_webms_and_zip, validate_all_published_packs
from .preview import render_hd_sequence_movies
from .render import render_class
from .retarget import list_presets, sample_donor_action
from .validate_importer import validate_class_archive
from .verify import verify_class


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m ob64_anim", description="OB64 headless Blender animation and class-pack toolkit")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="Check Blender, Python, FFmpeg, Node, browser, compiler, and repo permissions")
    d.add_argument("--strict", action="store_true", help="Treat warnings as failures")

    r = sub.add_parser("render", help="Render body + occluded equipment plates and metrics.json in headless Blender")
    r.add_argument("--config", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--blend", type=Path, default=None)
    r.add_argument("--hd", action="store_true")
    r.add_argument("--backend", choices=("raster", "eevee"), default="raster")
    r.add_argument("--actions", nargs="*", default=None)
    r.add_argument("--threads", type=int, default=4)
    r.add_argument("--force-numpy", action="store_true")

    v = sub.add_parser("verify", help="Run geometry-level rig/grip/pop/foot checks and generate diagnostic sheets")
    v.add_argument("--config", type=Path, required=True)
    v.add_argument("--out", type=Path, required=True)
    v.add_argument("--blend", type=Path, default=None)
    v.add_argument("--plates", type=Path, default=None)
    v.add_argument("--actions", nargs="*", default=None)
    v.add_argument("--threads", type=int, default=4)

    pr = sub.add_parser("preview", help="Render auto-framed 1080p 60 fps side-by-side and per-view MP4 review clips")
    pr.add_argument("--config", type=Path, required=True)
    pr.add_argument("--plates", type=Path, required=True)
    pr.add_argument("--metrics", type=Path, required=True)
    pr.add_argument("--out", type=Path, required=True)

    pk = sub.add_parser("pack", help="Export loose PNGs, Timed.zips, WebMs, index, README, Review.html, and class ZIP")
    pk.add_argument("--config", type=Path, required=True)
    pk.add_argument("--plates", type=Path, required=True)
    pk.add_argument("--metrics", type=Path, required=True)
    pk.add_argument("--class-dir", type=Path, required=True)
    pk.add_argument("--download", type=Path, required=True)
    pk.add_argument("--review-html", type=Path, default=None)
    pk.add_argument("--skip-browser", action="store_true")

    rw = sub.add_parser("refresh-webms", help="Generate/refresh native-res WebMs and rebuild ZIP for an existing class pack")
    rw.add_argument("--class-dir", type=Path, required=True)
    rw.add_argument("--download", type=Path, required=True)

    val = sub.add_parser("validate", help="Validate one class ZIP or all published packs in downloads/")
    val.add_argument("--all", action="store_true", help="Validate all published packs in downloads/")
    val.add_argument("--archive", type=Path, default=None)
    val.add_argument("--root", type=Path, default=None)
    val.add_argument("--fast", action="store_true", help="Skip full WebM pixel decode comparison")

    ret = sub.add_parser("sample-donor", help="Evaluate a donor .blend action into canonical JSON bone samples")
    ret.add_argument("--donor", type=Path, required=True)
    ret.add_argument("--armature", required=True)
    ret.add_argument("--action", required=True)
    ret.add_argument("--out", type=Path, required=True)
    ret.add_argument("--preset", default="quaternius_knight", choices=sorted(list_presets()))
    ret.add_argument("--frame-start", type=int, default=None)
    ret.add_argument("--frame-end", type=int, default=None)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "doctor":
        return run_doctor(strict=args.strict)
    if args.command == "render":
        metrics = render_class(
            args.config,
            args.out,
            blend_override=args.blend,
            hd=args.hd,
            backend=args.backend,
            actions=args.actions,
            threads=args.threads,
            force_numpy=args.force_numpy,
        )
        print(f"Wrote {metrics}")
        return 0
    if args.command == "verify":
        rep = verify_class(args.config, args.out, blend_override=args.blend, plates_dir=args.plates, actions=args.actions, threads=args.threads)
        print(json.dumps({"passed": rep["passed"], "issues": rep["issues"], "skin": rep["skin"]}, indent=2))
        return 0 if rep["passed"] else 1
    if args.command == "preview":
        cfg = read_json(args.config)
        recipes = read_json((args.config.parent / cfg["recipes_file"]).resolve()) if "recipes_file" in cfg else cfg["actions"]
        metrics = read_json(args.metrics)
        out = render_hd_sequence_movies(
            args.plates,
            metrics,
            recipes,
            cfg,
            args.out,
            arc_poses=cfg.get("pack", {}).get("arc_poses"),
        )
        for k, v in out.items():
            print(f"{k}: {v}")
        return 0
    if args.command == "pack":
        summary = pack_from_plates(
            args.config,
            args.plates,
            args.metrics,
            args.class_dir,
            args.download,
            out_review_html=args.review_html,
            run_browser_check=not args.skip_browser,
        )
        print(json.dumps(summary, indent=2))
        return 0
    if args.command == "refresh-webms":
        summary = refresh_pack_webms_and_zip(args.class_dir, args.download)
        print(json.dumps(summary, indent=2))
        return 0
    if args.command == "validate":
        if args.all:
            results = validate_all_published_packs(args.root or repo_root(), verify_webm_pixels=not args.fast)
            print(json.dumps(results, indent=2))
            return 0
        if not args.archive:
            raise SystemExit("Pass --all or --archive <path>")
        summary = validate_class_archive(args.archive, verify_webm_pixels=not args.fast)
        print(json.dumps(summary, indent=2))
        return 0
    if args.command == "sample-donor":
        out = sample_donor_action(args.donor, args.armature, args.action, args.out, preset=args.preset, frame_start=args.frame_start, frame_end=args.frame_end)
        print(f"Wrote {out}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
