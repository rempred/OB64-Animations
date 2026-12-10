"""Unified OB64 class-pack exporter, WebM generator, and archive packager.

Uses safe_copy_file() / safe_write_bytes() for all destination writes so NTFS
ACLs always inherit cleanly from the workspace (never TemporaryDirectory().replace()).
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from .env import find_browser, find_node, package_dir, read_json, repo_root, safe_copy_file, safe_write_bytes, safe_write_text
from .native_validator import run_native_importer_on_archive
from .preview import build_review_html, draw_slash_ribbon, project_ortho
from .validate_importer import compose_video_rgb_stream, encode_lossless_webm, validate_class_archive, verify_lossless_webm


def _png_bytes(im: Image.Image) -> bytes:
    buf = BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _add_zip_member(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name)
    info.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(info, data)


def _build_palette_image(colors: list[tuple[int, int, int]]) -> Image.Image:
    uniq = sorted({(int(r), int(g), int(b)) for r, g, b in colors})
    if len(uniq) > 256:
        raise ValueError(f"Palette has {len(uniq)} colors (max 256)")
    flat = [v for rgb in uniq for v in rgb]
    flat += flat[:3] * ((768 - len(flat)) // 3)
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat)
    return pal


def _quantize_layer_auto(images: dict[tuple[str, str], Image.Image], max_colors: int, extra_colors: list[tuple[int, int, int]] | None = None) -> Image.Image:
    pixels: list[tuple[int, int, int]] = []
    for im in images.values():
        pixels.extend((r, g, b) for r, g, b, a in im.getdata() if a)
    if not pixels:
        return _build_palette_image([(0, 0, 0)])
    atlas = Image.new("RGB", (len(pixels), 1))
    atlas.putdata(pixels)
    indexed = atlas.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT)
    raw = indexed.getpalette()[: max_colors * 3]
    colors = [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)]
    if extra_colors:
        colors.extend(extra_colors)
    return _build_palette_image(colors[:256])


def refresh_pack_webms_and_zip(
    class_dir: Path,
    download_zip: Path,
    bg_hex: str = "#26282e",
) -> dict:
    """Generate/refresh lossless native-res Player_Left.webm & Enemy_Right.webm for an existing class pack and rebuild its ZIP."""
    class_dir = class_dir.resolve()
    download_zip = download_zip.resolve()
    index = read_json(class_dir / "class-animations.json")

    generated = 0
    for entry in index["sequences"]:
        body_rel = entry["body"]
        body_zip = class_dir / body_rel
        with zipfile.ZipFile(body_zip) as bz:
            meta = json.loads(bz.read("animation.json"))
        canvas = (int(meta["width"]), int(meta["height"]))
        sched = [(f["file"], int(f["durationTicks"])) for f in meta["frames"]]
        total_ticks = int(meta["totalTicks"])

        weapon_dir = None
        if entry.get("weapons"):
            weapon_dir = (class_dir / entry["weapons"][0]["path"]).parent

        parts = Path(body_rel).parts
        folder_name, view_name = parts[0], parts[1]
        webm_dest = class_dir / folder_name / f"{view_name}.webm"

        raw_rgb = compose_video_rgb_stream(body_zip.parent, weapon_dir, sched, canvas, bg_hex=bg_hex)
        tmp_webm = webm_dest.with_name(f".{view_name}.tmp.webm")
        try:
            encode_lossless_webm(tmp_webm, raw_rgb, canvas, fps=60)
            verify_lossless_webm(tmp_webm, raw_rgb, canvas, total_ticks, fps=60)
            safe_copy_file(tmp_webm, webm_dest)
        finally:
            tmp_webm.unlink(missing_ok=True)
        generated += 1

    # Rebuild downloadable class ZIP safely (using safe_copy_file, never TemporaryDirectory().replace())
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / f"{class_dir.name}.zip"
        with zipfile.ZipFile(bundle, "w") as out_zf:
            for file_path in sorted(class_dir.rglob("*")):
                if file_path.is_file() and not file_path.name.startswith("."):
                    rel = (Path(class_dir.name) / file_path.relative_to(class_dir)).as_posix()
                    _add_zip_member(out_zf, rel, file_path.read_bytes())
        summary = validate_class_archive(bundle, expected_class_name=class_dir.name, require_readme=True, require_webms=True)
        safe_copy_file(bundle, download_zip)

    native_out = run_native_importer_on_archive(download_zip, summary)
    summary["native_importer"] = native_out or "skipped (pure-Python parity passed)"
    summary["webms_refreshed"] = generated
    return summary


def pack_from_plates(
    config_path: Path,
    plates_dir: Path,
    metrics_path: Path,
    out_class_dir: Path,
    out_zip: Path,
    out_review_html: Path | None = None,
    run_browser_check: bool = True,
) -> dict:
    """Export a complete OB64 class pack (PNGs, Timed.zips, WebMs, index, README, ZIP, Review.html) from rendered plates."""
    cfg = read_json(config_path)
    metrics = read_json(metrics_path)
    recipes = read_json((config_path.parent / cfg["recipes_file"]).resolve()) if "recipes_file" in cfg else cfg["actions"]
    views = cfg["cameras"]
    canvas = (int(cfg["canvas"][0]), int(cfg["canvas"][1]))
    anchor = (int(cfg["anchor"][0]), int(cfg["anchor"][1]))
    plate_size = (int(cfg["render"]["plate_size"][0]), int(cfg["render"]["plate_size"][1]))
    plate_scale = float(cfg["render"]["plate_scale"])
    plate_center = tuple(float(v) for v in cfg["render"]["plate_center"])
    ground_z = float(cfg["render"].get("ground_z", -0.95068))
    supersample = int(cfg["render"].get("supersample", 10))
    equip_suffix = cfg["render"].get("equip_plate_suffix", "equip")

    pack_cfg = cfg["pack"]
    weapon_layer_name = pack_cfg.get("weapon_layer")
    weapon_items = pack_cfg.get("weapon_items", [])
    behind = bool(pack_cfg.get("behind", False))
    alpha_thresh_body = int(pack_cfg.get("alpha_threshold_body", 80))
    alpha_thresh_equip = int(pack_cfg.get("alpha_threshold_equip", 64))
    brightness = float(pack_cfg.get("brightness", 1.12))
    saturation = float(pack_cfg.get("saturation", 1.14))
    unsharp = pack_cfg.get("unsharp", [0.72, 98, 5])
    arc_poses = pack_cfg.get("arc_poses", {})
    enforce_distinct_min = int(pack_cfg.get("min_distinct_poses", 0))

    layers = [("Body", "body")]
    if weapon_layer_name:
        layers.append((weapon_layer_name, equip_suffix))

    unique_poses = sorted({name for job in recipes.values() for name, _ in job["schedule"]})

    # Step 1: Downsample, enhance, and threshold every unique pose/view/layer.
    prepared: dict[tuple[str, str, str], Image.Image] = {}
    for view_name, vlist in views.items():
        vdir = tuple(float(x) for x in vlist)
        gx, gy = project_ortho(vdir, (0.0, 0.0, ground_z), plate_size, plate_scale, plate_center)
        dx = round(anchor[0] * supersample - gx)
        dy = round(anchor[1] * supersample - gy)
        hi_size = (canvas[0] * supersample, canvas[1] * supersample)

        for pose_name in unique_poses:
            body_plate = Image.open(plates_dir / view_name / f"{pose_name}.body.png").convert("RGBA")
            for layer_name, suffix in layers:
                if suffix == "body":
                    src = body_plate
                else:
                    src = Image.open(plates_dir / view_name / f"{pose_name}.{suffix}.png").convert("RGBA")
                    if pose_name in arc_poses and pose_name in metrics and arc_poses[pose_name] in metrics:
                        rib = draw_slash_ribbon(pose_name, arc_poses[pose_name], vdir, body_plate, metrics, plate_size, plate_scale, plate_center)
                        src = Image.alpha_composite(rib, src)

                bb = src.getbbox()
                if bb:
                    assert bb[0] + dx >= 0 and bb[1] + dy >= 0 and bb[2] + dx <= hi_size[0] and bb[3] + dy <= hi_size[1], (
                        f"Clipped sprite plate for {pose_name} {view_name} {layer_name}: bbox={bb}, offset=({dx},{dy}), hi={hi_size}"
                    )
                canvas_hi = Image.new("RGBA", hi_size)
                canvas_hi.paste(src, (dx, dy))
                small = canvas_hi.resize(canvas, Image.Resampling.LANCZOS)
                thresh = alpha_thresh_body if layer_name == "Body" else alpha_thresh_equip
                mask = small.getchannel("A").point(lambda a, th=thresh: 255 if a >= th else 0)
                rgb = ImageEnhance.Brightness(small.convert("RGB")).enhance(brightness)
                rgb = ImageEnhance.Color(rgb).enhance(saturation)
                rgb = rgb.filter(ImageFilter.UnsharpMask(unsharp[0], int(unsharp[1]), int(unsharp[2])))
                stone = float(metrics.get(pose_name, {}).get("stone_mix", 0.0)) if layer_name == "Body" else 0.0
                if stone > 0.0:
                    gray = ImageOps.colorize(ImageOps.grayscale(rgb), black=(49, 53, 66), white=(199, 211, 214))
                    rgb = Image.blend(rgb, gray, stone)
                rgb.putalpha(mask)
                prepared[(view_name, layer_name, pose_name)] = rgb

    # Step 2: Quantize each layer to a shared fixed palette (dither=NONE).
    palettes: dict[str, Image.Image] = {}
    for layer_name, _ in layers:
        fixed = pack_cfg.get("palettes", {}).get(layer_name)
        if fixed:
            palettes[layer_name] = _build_palette_image([tuple(c) for c in fixed])
        else:
            max_c = int(pack_cfg.get("palette_size_body", 96) if layer_name == "Body" else pack_cfg.get("palette_size_equip", 32))
            extra = [tuple(c) for c in pack_cfg.get("extra_palette_colors", {}).get(layer_name, [])]
            layer_imgs = {(v, p): prepared[(v, layer_name, p)] for v in views for p in unique_poses}
            palettes[layer_name] = _quantize_layer_auto(layer_imgs, max_c, extra_colors=extra)

    quantized: dict[tuple[str, str, str], bytes] = {}
    for (view_name, layer_name, pose_name), im in prepared.items():
        qrgb = im.convert("RGB").quantize(palette=palettes[layer_name], dither=Image.Dither.NONE).convert("RGBA")
        clean = Image.new("RGBA", canvas)
        clean.paste(qrgb, (0, 0), im.getchannel("A"))
        quantized[(view_name, layer_name, pose_name)] = _png_bytes(clean)

    # Step 3: Build staged class directory and class ZIP cleanly.
    out_class_dir = out_class_dir.resolve()
    out_zip = out_zip.resolve()
    class_name = cfg["class_name"]

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / class_name
        stage.mkdir(parents=True)
        index_entries: list[dict] = []
        review_sequences: list[dict] = []

        for folder, job in recipes.items():
            sched = job["schedule"]
            ticks = [int(t) for _, t in sched]
            seq_obj = {
                "selector": job["selector"],
                "name": folder.split("-", 1)[1].replace("-", " ") if "-" in folder else folder,
                "ticks": ticks,
                "loop": bool(job["loop"]),
                "art": {},
            }
            for view_name in views:
                side = "player" if view_name == "Player_Left" else "enemy"
                if enforce_distinct_min > 0:
                    sigs = set()
                    for pose_name, _ in sched:
                        b_im = Image.open(BytesIO(quantized[(view_name, "Body", pose_name)]))
                        if weapon_layer_name:
                            w_im = Image.open(BytesIO(quantized[(view_name, weapon_layer_name, pose_name)]))
                            b_im = Image.alpha_composite(b_im, w_im)
                        sigs.add(b_im.tobytes())
                    min_req = min(enforce_distinct_min, len(sched))
                    if len(sigs) < min_req:
                        raise ValueError(f"{folder} {view_name} has only {len(sigs)} distinct visible poses (expected >= {min_req})")

                entry: dict = {
                    job["kind"]: int(job["id"]),
                    "side": side,
                    "loop": bool(job["loop"]),
                    "behind": behind,
                }
                if job.get("blocked"):
                    entry["blocked"] = True

                seq_obj["art"][view_name] = []
                body_dir = None
                weapon_dir = None
                for layer_name, _ in layers:
                    rel_zip = Path(folder) / view_name / layer_name / "Timed.zip"
                    zip_dest = stage / rel_zip
                    zip_dest.parent.mkdir(parents=True, exist_ok=True)
                    strip = Image.new("RGBA", (canvas[0] * len(sched), canvas[1]))
                    meta = {
                        "format": "lordly-frame-sequence",
                        "version": 1,
                        "width": canvas[0],
                        "height": canvas[1],
                        "origin": {"x": anchor[0], "y": anchor[1]},
                        "framesPerSecond": 60,
                        "totalTicks": sum(ticks),
                        "frames": [],
                    }
                    elapsed = 0
                    with zipfile.ZipFile(zip_dest, "w") as tzf:
                        for i, (pose_name, hold) in enumerate(sched):
                            fname = f"{i + 1:03}.png"
                            raw = quantized[(view_name, layer_name, pose_name)]
                            (zip_dest.parent / fname).write_bytes(raw)
                            _add_zip_member(tzf, fname, raw)
                            strip.paste(Image.open(BytesIO(raw)), (canvas[0] * i, 0))
                            meta["frames"].append({"file": fname, "startTick": elapsed, "durationTicks": int(hold)})
                            elapsed += int(hold)
                        _add_zip_member(tzf, "animation.json", json.dumps(meta, separators=(",", ":")).encode("utf-8"))

                    import base64

                    seq_obj["art"][view_name].append("data:image/png;base64," + base64.b64encode(_png_bytes(strip)).decode("ascii"))
                    if layer_name == "Body":
                        entry["body"] = rel_zip.as_posix()
                        body_dir = zip_dest.parent
                    else:
                        entry["weapons"] = [{"path": rel_zip.as_posix(), "items": weapon_items}]
                        weapon_dir = zip_dest.parent

                # Encode & pixel-verify native 60 fps lossless WebM
                assert body_dir is not None
                file_sched = [(f"{i + 1:03}.png", int(t)) for i, (_, t) in enumerate(sched)]
                raw_rgb = compose_video_rgb_stream(body_dir, weapon_dir, file_sched, canvas)
                webm_out = stage / folder / f"{view_name}.webm"
                encode_lossless_webm(webm_out, raw_rgb, canvas, fps=60)
                verify_lossless_webm(webm_out, raw_rgb, canvas, sum(ticks), fps=60)
                index_entries.append(entry)

            review_sequences.append(seq_obj)

        index_doc = {"format": "lordly-class-animations", "version": 1, "sequences": index_entries}
        (stage / "class-animations.json").write_text(json.dumps(index_doc, indent=2) + "\n", encoding="utf-8")

        # Include class README.md (required by OB64-Animations/AGENTS.md)
        readme_src = None
        if "readme_file" in pack_cfg:
            readme_src = (config_path.parent / pack_cfg["readme_file"]).resolve()
        elif (out_class_dir / "README.md").is_file():
            readme_src = out_class_dir / "README.md"
        if readme_src and readme_src.is_file():
            (stage / "README.md").write_bytes(readme_src.read_bytes())

        bundle = Path(tmp) / f"{class_name}.zip"
        with zipfile.ZipFile(bundle, "w") as out_zf:
            for fpath in sorted(stage.rglob("*")):
                if fpath.is_file():
                    rel = (Path(class_name) / fpath.relative_to(stage)).as_posix()
                    _add_zip_member(out_zf, rel, fpath.read_bytes())

        summary = validate_class_archive(
            bundle,
            expected_class_name=class_name,
            require_readme=bool(readme_src and readme_src.is_file()),
            require_webms=True,
            verify_webm_pixels=True,
        )

        # Copy validated files safely into destination (never move out of TemporaryDirectory!)
        staged_rels = {f.relative_to(stage) for f in stage.rglob("*") if f.is_file()}
        if out_class_dir.exists():
            for existing in list(out_class_dir.rglob("*")):
                if existing.is_file() and existing.relative_to(out_class_dir) not in staged_rels:
                    existing.unlink()
        for rel in sorted(staged_rels):
            safe_copy_file(stage / rel, out_class_dir / rel)
        safe_copy_file(bundle, out_zip)

        # Build offline HTML reviewer and optionally run headless Chrome CDP 1x playback verification.
        if out_review_html is not None:
            combo = pack_cfg.get("review_combo_selectors", [0, 5, 5, 40, 0])
            html = build_review_html(
                class_title=cfg.get("display_name", class_name),
                canvas=canvas,
                weapon_styles=[weapon_layer_name] if weapon_layer_name else [],
                views=list(views.keys()),
                sequences=review_sequences,
                combo_order=combo,
                default_selector=str(pack_cfg.get("default_review_selector", "5")),
                equip_label=pack_cfg.get("equip_label", "Equipment"),
            )
            safe_write_text(out_review_html, html)
            if run_browser_check and find_node() and find_browser():
                playback_json = out_review_html.with_name("playback.json")
                subprocess.run(
                    [
                        str(find_node()),
                        str(package_dir() / "check-playback.mjs"),
                        "--html",
                        str(out_review_html.resolve()),
                        "--out",
                        str(playback_json.resolve()),
                        "--width",
                        str(canvas[0]),
                        "--height",
                        str(canvas[1]),
                        "--hash",
                        "#sequence",
                    ],
                    check=True,
                )
                summary["browser_playback_frames"] = len(read_json(playback_json)["frames"])

    native_out = run_native_importer_on_archive(out_zip, summary)
    summary["native_importer"] = native_out or "skipped (pure-Python parity passed)"
    return summary


def validate_all_published_packs(root: Path | None = None, verify_webm_pixels: bool = True) -> list[dict]:
    base = (root or repo_root()).resolve()
    downloads = base / "downloads"
    results: list[dict] = []
    for zpath in sorted(downloads.glob("*.zip")):
        cls = zpath.stem
        summary = validate_class_archive(zpath, expected_class_name=cls, require_readme=True, require_webms=True, verify_webm_pixels=verify_webm_pixels)
        # Also confirm disk folder matches archive byte-for-byte
        with zipfile.ZipFile(zpath) as zf:
            for member in zf.namelist():
                disk_file = base / member
                if not disk_file.is_file() or disk_file.read_bytes() != zf.read(member):
                    raise AssertionError(f"Disk file out of sync with {zpath.name}: {member}")
        native_out = run_native_importer_on_archive(zpath, summary)
        summary["native_importer"] = native_out or "pure-Python parity passed"
        results.append(summary)
    return results
