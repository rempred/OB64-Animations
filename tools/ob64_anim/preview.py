"""Auto-framed 1080p MP4, native-resolution WebM, and offline Review.html builder."""

from __future__ import annotations

import base64
import json
import math
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from .env import find_ffmpeg, package_dir, safe_copy_file, safe_write_text


def _png_bytes(im: Image.Image) -> bytes:
    buf = BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _data_url(im: Image.Image) -> str:
    return "data:image/png;base64," + base64.b64encode(_png_bytes(im)).decode("ascii")


def _unit(v: tuple[float, float, float]) -> tuple[float, float, float]:
    mag = math.sqrt(sum(x * x for x in v))
    return (v[0] / mag, v[1] / mag, v[2] / mag)


def project_ortho(
    view_dir: tuple[float, float, float],
    point: tuple[float, float, float],
    plate_size: tuple[int, int],
    plate_scale: float,
    plate_center: tuple[float, float, float],
) -> tuple[float, float]:
    vx, vy, vz = _unit(view_dir)
    rx, ry, _ = _unit((-vy, vx, 0.0))
    x = point[0] - plate_center[0]
    y = point[1] - plate_center[1]
    z = point[2] - plate_center[2]
    px = plate_size[0] / 2.0 + plate_scale * (rx * x + ry * y)
    py = plate_size[1] / 2.0 - plate_scale * (-vz * ry * x + vz * rx * y + (vx * ry - vy * rx) * z)
    return px, py


def draw_slash_ribbon(
    pose_name: str,
    prev_pose_name: str,
    view_dir: tuple[float, float, float],
    body_img: Image.Image,
    metrics: dict,
    plate_size: tuple[int, int],
    plate_scale: float,
    plate_center: tuple[float, float, float],
) -> Image.Image:
    """Draw a body-occluded gold blade arc between two evaluated weapon samples."""
    a, b = metrics[prev_pose_name], metrics[pose_name]
    u = _unit(tuple(t - g for t, g in zip(a["tip"], a["grip"])))
    v = _unit(tuple(t - g for t, g in zip(b["tip"], b["grip"])))
    theta = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(u, v)))))
    im = Image.new("RGBA", body_img.size)
    if theta < 1e-4:
        return im
    draw = ImageDraw.Draw(im)
    sin_t = math.sin(theta)
    for thickness, radius, color in ((0.074, 0.99, (197, 149, 87, 255)), (0.028, 1.004, (254, 223, 157, 255))):
        outer, inner = [], []
        for i in range(25):
            t = 0.10 + 0.90 * i / 24.0
            f = math.sin((1.0 - t) * theta) / sin_t
            h = math.sin(t * theta) / sin_t
            direction = (f * u[0] + h * v[0], f * u[1] + h * v[1], f * u[2] + h * v[2])
            center = tuple((1.0 - t) * x + t * y for x, y in zip(a["grip"], b["grip"]))
            for row, rad in ((outer, radius), (inner, radius - thickness * ((i / 24.0) ** 0.8))):
                pt = (center[0] + rad * direction[0], center[1] + rad * direction[1], center[2] + rad * direction[2])
                row.append(project_ortho(view_dir, pt, plate_size, plate_scale, plate_center))
        draw.polygon(outer + inner[::-1], fill=color)
    im.putalpha(ImageChops.subtract(im.getchannel("A"), body_img.getchannel("A")))
    return im


def build_review_html(
    class_title: str,
    canvas: tuple[int, int],
    weapon_styles: list[str],
    views: list[str],
    sequences: list[dict],
    combo_order: list[int] | None = None,
    default_selector: str = "5",
    equip_label: str = "Equipment",
) -> str:
    """Build a self-contained offline HTML5 dual-camera sprite reviewer."""
    all_seqs = list(sequences)
    if combo_order:
        lookup = {s["selector"]: s for s in sequences}
        if all(k in lookup for k in combo_order):
            combo = {
                "selector": "review",
                "name": "Combat review combo",
                "loop": True,
                "ticks": [],
                "art": {},
            }
            for k in combo_order:
                combo["ticks"].extend(lookup[k]["ticks"])
            layer_count = len(lookup[combo_order[0]]["art"][views[0]])
            for view in views:
                combo["art"][view] = []
                for li in range(layer_count):
                    strip = Image.new("RGBA", (canvas[0] * len(combo["ticks"]), canvas[1]))
                    x = 0
                    for k in combo_order:
                        raw = base64.b64decode(lookup[k]["art"][view][li].split(",", 1)[1])
                        with Image.open(BytesIO(raw)) as part:
                            strip.paste(part, (x, 0))
                            x += part.width
                    combo["art"][view].append(_data_url(strip))
            all_seqs = [combo] + all_seqs

    template = (package_dir() / "review_template.html").read_text(encoding="utf-8")
    packet = {
        "title": class_title,
        "w": canvas[0],
        "h": canvas[1],
        "styles": weapon_styles,
        "views": views,
        "defaultSelector": default_selector,
        "equipLabel": equip_label,
        "sequences": all_seqs,
    }
    return template.replace("__TITLE__", class_title).replace("__PACKET__", json.dumps(packet))


def render_hd_sequence_movies(
    plates_dir: Path,
    metrics: dict,
    recipes: dict,
    cfg: dict,
    out_dir: Path,
    combo_actions: list[tuple[str, int]] | None = None,
    travel_rates: dict[str, float] | None = None,
    arc_poses: dict[str, str] | None = None,
    bg_hex: str = "#26282e",
) -> dict[str, Path]:
    """Render auto-framed 1080p 60 fps per-view and side-by-side review MP4s.

    Automatically scales to fit the full battlefield travel bounding box inside
    the 1080p frame with guaranteed margin, eliminating hardcoded crop crashes.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg not found")

    views_cfg = cfg["cameras"]
    canvas_w, canvas_h = cfg["canvas"]
    anchor_x, anchor_y = cfg["anchor"]
    equip_suffix = cfg["render"].get("equip_plate_suffix", "equip")
    ground_z = float(cfg["render"].get("ground_z", -0.95068))
    plate_center = tuple(float(v) for v in cfg["render"]["plate_center"])
    base_pw, base_ph = cfg["render"]["plate_size"]
    base_scale = float(cfg["render"]["plate_scale"])

    # Determine actual plate resolution from disk (supports both 1x and 2x HD plates).
    sample_png = next((plates_dir / "Player_Left").glob("*.body.png"))
    with Image.open(sample_png) as sim:
        pw, ph = sim.size
    plate_scale = base_scale * (pw / float(base_pw))

    # Build timeline of (action_name, pose_name, travel_distance), skipping actions whose plates were not rendered.
    def _action_rendered(act_name: str) -> bool:
        sched = recipes[act_name]["schedule"]
        return all((plates_dir / "Player_Left" / f"{pname}.body.png").is_file() for pname, _ in sched)

    if combo_actions is None:
        combo_actions = []
        for sel, reps in ((0, 1), (5, 2), (40, 1), (11, 2), (12, 1)):
            match = next((k for k, v in recipes.items() if v.get("selector") == sel and _action_rendered(k)), None)
            if match:
                combo_actions.append((match, reps))
    else:
        combo_actions = [(a, r) for a, r in combo_actions if a in recipes and _action_rendered(a)]
    if not combo_actions:
        first = next((k for k in recipes if _action_rendered(k)), None)
        if first is None:
            raise FileNotFoundError(f"No rendered actions found in {plates_dir}")
        combo_actions = [(first, 1)]

    rates = travel_rates or {"05-Advance": 0.062, "11-Return-to-formation": -0.03186}
    timeline: list[tuple[str, str, float]] = []
    dist = 0.0
    for folder, reps in combo_actions:
        rate = float(rates.get(folder, 0.0))
        for _ in range(reps):
            for pose_name, hold in recipes[folder]["schedule"]:
                for _t in range(hold):
                    timeline.append((folder, pose_name, dist))
                    dist += rate
    idle_folder = next((k for k, v in recipes.items() if v.get("selector") == 0), combo_actions[0][0])
    idle_pose = recipes[idle_folder]["schedule"][0][0]
    timeline.extend([(idle_folder, idle_pose, dist)] * 30)

    # Target per-view frame height = 1080, width rounded to even preserving canvas aspect.
    H = 1080
    W = int(round(H * (canvas_w / float(canvas_h)) / 2.0)) * 2
    margin = 20
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, Path] = {}

    for view_name, vlist in views_cfg.items():
        vdir = tuple(float(x) for x in vlist)
        gx, gy = project_ortho(vdir, (0.0, 0.0, ground_z), (pw, ph), plate_scale, plate_center)
        ox, oy = project_ortho(vdir, (0.0, 0.0, 0.0), (pw, ph), plate_scale, plate_center)
        tx, ty = project_ortho(vdir, (0.176, -1.0, 0.0), (pw, ph), plate_scale, plate_center)
        travel_px_x = (tx - ox) * 0.38
        travel_px_y = (ty - oy) * 0.38

        # Load unique composited plates and measure exact world-space bounding box across travel.
        raw_tiles: dict[str, tuple[Image.Image, float, float]] = {}
        for _, pname, _ in timeline:
            if pname in raw_tiles:
                continue
            bp = plates_dir / view_name / f"{pname}.body.png"
            ep = plates_dir / view_name / f"{pname}.{equip_suffix}.png"
            body = Image.open(bp).convert("RGBA")
            if ep.is_file():
                kat = Image.open(ep).convert("RGBA")
                if arc_poses and pname in arc_poses and pname in metrics and arc_poses[pname] in metrics:
                    kat = Image.alpha_composite(
                        draw_slash_ribbon(pname, arc_poses[pname], vdir, body, metrics, (pw, ph), plate_scale, plate_center),
                        kat,
                    )
                both = Image.alpha_composite(body, kat)
            else:
                both = body
            rect = both.getbbox() or (0, 0, both.width, both.height)
            raw_tiles[pname] = (both.crop(rect), rect[0] - gx, rect[1] - gy)

        # Compute full travel extent in plate pixels and auto-fit inside (W - 2*margin, H - 2*margin).
        min_x = min(raw_tiles[n][1] + d * travel_px_x for _, n, d in timeline)
        max_x = max(raw_tiles[n][1] + raw_tiles[n][0].width + d * travel_px_x for _, n, d in timeline)
        min_y = min(raw_tiles[n][2] + d * travel_px_y for _, n, d in timeline)
        max_y = max(raw_tiles[n][2] + raw_tiles[n][0].height + d * travel_px_y for _, n, d in timeline)

        span_x = max(1.0, max_x - min_x)
        span_y = max(1.0, max_y - min_y)
        nominal_scale = H / float(canvas_h * 10 * (pw / float(base_pw)))
        fit_scale = min((W - 2 * margin) / span_x, (H - 2 * margin) / span_y)
        scale = min(nominal_scale, fit_scale)

        dx = (W - (min_x + max_x) * scale) / 2.0
        dy = (H - (min_y + max_y) * scale) / 2.0

        scaled_tiles: dict[str, tuple[Image.Image, float, float]] = {}
        for pname, (crop_im, ox_p, oy_p) in raw_tiles.items():
            sw = max(1, int(round(crop_im.width * scale)))
            sh = max(1, int(round(crop_im.height * scale)))
            scaled_tiles[pname] = (crop_im.resize((sw, sh), Image.Resampling.LANCZOS), ox_p * scale + dx, oy_p * scale + dy)

        dest = out_dir / f"{view_name}-Combat-Review-1080p.mp4"
        staging = out_dir / f".{view_name}.tmp.mp4"
        cmd = [
            str(ffmpeg),
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-video_size",
            f"{W}x{H}",
            "-framerate",
            "60",
            "-i",
            "pipe:0",
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-threads",
            "4",
            "-preset",
            "fast",
            "-crf",
            "15",
            "-movflags",
            "+faststart",
            str(staging),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None
        last_key = None
        last_bytes = b""
        for _, pname, d in timeline:
            tile_im, bx, by = scaled_tiles[pname]
            px = int(round(bx + d * travel_px_x * scale))
            py = int(round(by + d * travel_px_y * scale))
            key = (pname, px, py)
            if key != last_key:
                frame = Image.new("RGB", (W, H), bg_hex)
                frame.paste(tile_im, (px, py), tile_im)
                last_bytes = frame.tobytes()
                last_key = key
            proc.stdin.write(last_bytes)
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(f"FFmpeg 1080p encode failed for {view_name}")
        safe_copy_file(staging, dest)
        staging.unlink(missing_ok=True)
        outputs[view_name] = dest

    # Combine Player + Enemy into a synchronized side-by-side 1080p MP4
    if "Player_Left" in outputs and "Enemy_Right" in outputs:
        both_path = out_dir / f"{cfg['class_name']}-Combat-Review-Both-1080p.mp4"
        staging = out_dir / ".both.tmp.mp4"
        subprocess.run(
            [
                str(ffmpeg),
                "-v",
                "error",
                "-y",
                "-i",
                str(outputs["Player_Left"]),
                "-i",
                str(outputs["Enemy_Right"]),
                "-filter_complex",
                "[0:v][1:v]hstack=inputs=2",
                "-an",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "fast",
                "-crf",
                "15",
                "-movflags",
                "+faststart",
                str(staging),
            ],
            check=True,
        )
        safe_copy_file(staging, both_path)
        staging.unlink(missing_ok=True)
        outputs["Both"] = both_path

    return outputs
