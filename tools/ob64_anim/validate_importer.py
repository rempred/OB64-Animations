"""Pure-Python Lordly Caliber importer parity checker, WebM pixel verifier, and class pack validator."""

from __future__ import annotations

import json
import subprocess
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image

from .env import find_ffmpeg, find_ffprobe, read_json

# Editor hard ceilings from animation_file_import.cpp and sprite_object.cpp
MAX_CANVAS_DIM = 4096
MAX_PIXEL_BUDGET = 64 * 1024 * 1024
MAX_LOOSE_PNGS = 1024
MAX_FRAME_PIXELS = 4_194_304


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def compose_video_rgb_stream(
    body_track_dir: Path,
    weapon_track_dir: Path | None,
    schedule: list[tuple[str, int]],
    canvas: tuple[int, int],
    bg_hex: str = "#26282e",
) -> bytes:
    """Composite ordered body (+ default weapon) frames on a neutral background at 60 Hz."""
    chunks: list[bytes] = []
    for filename, ticks in schedule:
        body_im = Image.open(body_track_dir / filename).convert("RGBA")
        if weapon_track_dir is not None:
            weap_im = Image.open(weapon_track_dir / filename).convert("RGBA")
            comp = Image.alpha_composite(body_im, weap_im)
        else:
            comp = body_im
        frame = Image.new("RGB", canvas, bg_hex)
        frame.paste(comp, (0, 0), comp.getchannel("A"))
        chunks.append(frame.tobytes() * ticks)
    return b"".join(chunks)


def encode_lossless_webm(
    output_webm: Path,
    raw_rgb24: bytes,
    canvas: tuple[int, int],
    fps: int = 60,
) -> Path:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg not found")
    output_webm.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{canvas[0]}x{canvas[1]}",
            "-framerate",
            str(fps),
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libvpx-vp9",
            "-lossless",
            "1",
            "-pix_fmt",
            "gbrp",
            "-colorspace",
            "rgb",
            "-color_range",
            "pc",
            "-threads",
            "2",
            "-deadline",
            "good",
            "-cpu-used",
            "5",
            str(output_webm),
        ],
        input=raw_rgb24,
        check=True,
    )
    return output_webm


def verify_lossless_webm(
    video_path: Path,
    expected_rgb24: bytes,
    canvas: tuple[int, int],
    expected_ticks: int,
    fps: int = 60,
) -> None:
    ffmpeg = find_ffmpeg()
    ffprobe = find_ffprobe()
    if not ffmpeg or not ffprobe:
        raise FileNotFoundError("ffmpeg/ffprobe required for WebM verification")
    require(video_path.is_file(), f"Missing native preview video: {video_path}")

    probe = subprocess.check_output(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,width,height,r_frame_rate:frame=best_effort_timestamp_time",
            "-of",
            "json",
            str(video_path),
        ]
    )
    info = json.loads(probe)
    require(
        info["streams"] == [{"codec_name": "vp9", "width": canvas[0], "height": canvas[1], "r_frame_rate": f"{fps}/1"}],
        f"Unexpected WebM stream metadata in {video_path}: {info['streams']}",
    )
    require(len(info["frames"]) == expected_ticks, f"Frame count mismatch in {video_path}: {len(info['frames'])} != {expected_ticks}")
    for tick, fdata in enumerate(info["frames"]):
        ts = float(fdata["best_effort_timestamp_time"])
        require(abs(ts - tick / float(fps)) < 0.0006, f"Timestamp drift at tick {tick} in {video_path}: {ts}")

    decoded = subprocess.check_output(
        [str(ffmpeg), "-v", "error", "-i", str(video_path), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    )
    require(decoded == expected_rgb24, f"Decoded RGB pixel mismatch in {video_path}")


def validate_timed_track_zip(zip_path: Path, check_loose_siblings: bool = True) -> dict:
    """Validate one Timed.zip (and optional sibling PNGs) against Lordly Caliber rules."""
    with zipfile.ZipFile(zip_path) as zf:
        require(zf.testzip() is None, f"Corrupt ZIP archive: {zip_path}")
        meta = json.loads(zf.read("animation.json"))
        require(meta.get("format") == "lordly-frame-sequence", f"Bad format in {zip_path}")
        require(meta.get("version") == 1, f"Bad version in {zip_path}")
        w, h = int(meta["width"]), int(meta["height"])
        fps = int(meta["framesPerSecond"])
        require(1 <= w <= MAX_CANVAS_DIM and 1 <= h <= MAX_CANVAS_DIM, f"Canvas out of bounds in {zip_path}: {w}x{h}")
        require(w * h <= MAX_FRAME_PIXELS, f"Frame exceeds pixel ceiling in {zip_path}")
        require(fps == 60, f"Expected 60 Hz framesPerSecond in {zip_path}, got {fps}")
        origin = meta.get("origin")
        require(isinstance(origin, dict) and "x" in origin and "y" in origin, f"Missing origin in {zip_path}")

        frames = meta.get("frames", [])
        require(1 <= len(frames) <= MAX_LOOSE_PNGS, f"Invalid frame count in {zip_path}: {len(frames)}")
        require(w * h * len(frames) <= MAX_PIXEL_BUDGET, f"Track exceeds 64 Mi-pixel budget in {zip_path}")

        expected_members = {"animation.json"}
        elapsed = 0
        for fobj in frames:
            fname = fobj["file"]
            dur = fobj["durationTicks"]
            require(isinstance(dur, int) and dur > 0, f"Non-positive durationTicks in {zip_path}: {fobj}")
            require(fobj["startTick"] == elapsed, f"Non-contiguous startTick in {zip_path}: {fobj} expected {elapsed}")
            elapsed += dur
            expected_members.add(fname)
            raw = zf.read(fname)
            if check_loose_siblings:
                sibling = zip_path.parent / fname
                require(sibling.is_file(), f"Missing loose sibling PNG {sibling}")
                require(sibling.read_bytes() == raw, f"Loose PNG differs from Timed.zip member: {sibling}")
            with Image.open(BytesIO(raw)) as im:
                require(im.size == (w, h) and im.mode == "RGBA", f"Bad PNG dimensions/mode in {zip_path}/{fname}")
                alpha_hist = im.getchannel("A").histogram()
                require(not any(alpha_hist[1:255]), f"Non-binary alpha detected in {zip_path}/{fname}")

        require(elapsed == int(meta["totalTicks"]), f"totalTicks mismatch in {zip_path}: {elapsed} != {meta['totalTicks']}")
        require(set(zf.namelist()) == expected_members, f"Unexpected ZIP members in {zip_path}")
        return meta


def validate_class_archive(
    archive_path: Path,
    expected_class_name: str | None = None,
    require_readme: bool = True,
    require_webms: bool = True,
    verify_webm_pixels: bool = True,
) -> dict:
    """Extract a class ZIP into a renamed isolated folder and verify every contract invariant."""
    require(archive_path.is_file(), f"Missing archive: {archive_path}")
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(archive_path) as outer:
            require(outer.testzip() is None, f"Corrupt class archive: {archive_path}")
            top_dirs = {n.split("/", 1)[0] for n in outer.namelist() if "/" in n}
            require(len(top_dirs) == 1, f"Archive must contain exactly one top-level folder, found {top_dirs}")
            top_name = next(iter(top_dirs))
            if expected_class_name:
                require(top_name == expected_class_name, f"Top-level folder {top_name} != {expected_class_name}")
            outer.extractall(tmp)

        installed = (Path(tmp) / top_name).rename(Path(tmp) / "IsolatedImportCheck")
        index_path = installed / "class-animations.json"
        require(index_path.is_file(), f"Missing class-animations.json in {archive_path}")
        index = read_json(index_path)
        require(index.get("format") == "lordly-class-animations" and index.get("version") == 1, f"Bad index header in {archive_path}")

        used: set[Path] = {index_path}
        readme = installed / "README.md"
        if require_readme:
            require(readme.is_file() and readme.stat().st_size > 40, f"Missing or empty class README.md in {archive_path}")
        if readme.is_file():
            used.add(readme)

        seen_ids: set[tuple] = set()
        canvas: tuple[int, int] | None = None
        origin: dict | None = None
        track_count = 0
        png_count = 0
        webm_count = 0

        for entry in index["sequences"]:
            has_m = "motion" in entry
            has_a = "attack" in entry
            require(has_m ^ has_a, f"Entry must set exactly one of motion or attack: {entry}")
            kind = "attack" if has_a else "motion"
            side = entry["side"]
            require(side in ("player", "enemy"), f"Invalid side: {side}")
            blocked = bool(entry.get("blocked", False))
            if blocked:
                require(kind == "attack", f"blocked=true only allowed on attacks: {entry}")
            require(isinstance(entry.get("loop"), bool), f"Missing explicit boolean loop: {entry}")
            require(isinstance(entry.get("behind"), bool), f"Missing explicit boolean behind: {entry}")
            ident = (kind, entry[kind], side, blocked)
            require(ident not in seen_ids, f"Duplicate action/side/mode entry: {ident}")
            seen_ids.add(ident)

            body_rel = entry["body"]
            body_zip = (installed / body_rel).resolve()
            require(body_zip.is_relative_to(installed.resolve()), f"Escaping body path: {body_rel}")
            body_meta = validate_timed_track_zip(body_zip, check_loose_siblings=True)
            used.add(body_zip)
            for fobj in body_meta["frames"]:
                used.add(body_zip.parent / fobj["file"])
            track_count += 1
            png_count += len(body_meta["frames"])

            entry_canvas = (int(body_meta["width"]), int(body_meta["height"]))
            entry_origin = body_meta["origin"]
            if canvas is None:
                canvas = entry_canvas
                origin = entry_origin
            else:
                require(entry_canvas == canvas, f"Inconsistent canvas across class: {entry_canvas} != {canvas}")
                require(entry_origin == origin, f"Inconsistent origin across class: {entry_origin} != {origin}")

            # Validate all weapon tracks and disjoint item assignments
            seen_items: set[int] = set()
            first_weapon_dir: Path | None = None
            for w_idx, wentry in enumerate(entry.get("weapons", [])):
                witems = wentry["items"]
                require(len(witems) > 0 and all(isinstance(i, int) for i in witems), f"Invalid weapon items: {wentry}")
                overlap = seen_items.intersection(witems)
                require(not overlap, f"Overlapping item IDs {overlap} in {ident}")
                seen_items.update(witems)
                wzip = (installed / wentry["path"]).resolve()
                require(wzip.is_relative_to(installed.resolve()), f"Escaping weapon path: {wentry['path']}")
                wmeta = validate_timed_track_zip(wzip, check_loose_siblings=True)
                require(
                    (wmeta["width"], wmeta["height"], wmeta["origin"], wmeta["frames"])
                    == (body_meta["width"], body_meta["height"], body_meta["origin"], body_meta["frames"]),
                    f"Weapon track timing/canvas mismatch vs body: {wentry['path']}",
                )
                used.add(wzip)
                for fobj in wmeta["frames"]:
                    used.add(wzip.parent / fobj["file"])
                if w_idx == 0:
                    first_weapon_dir = wzip.parent
                track_count += 1
                png_count += len(wmeta["frames"])

            # Verify native-resolution WebM preview in the numbered sequence folder
            parts = Path(body_rel).parts
            folder_name, view_name = parts[0], parts[1]
            expected_view = "Player_Left" if side == "player" else "Enemy_Right"
            require(view_name == expected_view, f"View folder {view_name} does not match side {side}")
            webm_path = installed / folder_name / f"{view_name}.webm"
            if require_webms:
                require(webm_path.is_file(), f"Missing native-resolution WebM: {folder_name}/{view_name}.webm")
            if webm_path.is_file():
                used.add(webm_path)
                webm_count += 1
                if verify_webm_pixels:
                    sched = [(f["file"], int(f["durationTicks"])) for f in body_meta["frames"]]
                    expected_rgb = compose_video_rgb_stream(body_zip.parent, first_weapon_dir, sched, entry_canvas)
                    verify_lossless_webm(webm_path, expected_rgb, entry_canvas, int(body_meta["totalTicks"]))

        all_files = {p.resolve() for p in installed.rglob("*") if p.is_file()}
        used_resolved = {p.resolve() for p in used}
        extra = sorted(str(p.relative_to(installed.resolve())) for p in (all_files - used_resolved))
        require(not extra, f"Unindexed/stale files inside {archive_path}: {extra[:10]}")

        return {
            "class": top_name,
            "entries": len(seen_ids),
            "tracks": track_count,
            "pngs": png_count,
            "webms": webm_count,
            "canvas": list(canvas) if canvas else None,
            "origin": origin,
            "archive_bytes": archive_path.stat().st_size,
        }
