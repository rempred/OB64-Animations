"""Geometry verification runner and Agent Motion Diagnostic Sheet generator."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

from .env import package_dir, read_json, run_blender_script


def _time_ramp_rgb(u: float) -> tuple[int, int, int]:
    """Perceptual blue -> cyan -> emerald -> amber -> crimson ramp across normalized time [0, 1]."""
    stops = [
        (0.00, (59, 130, 246)),   # Blue (start)
        (0.25, (6, 182, 212)),    # Cyan
        (0.50, (34, 197, 94)),    # Emerald (mid)
        (0.75, (245, 158, 11)),   # Amber
        (1.00, (239, 68, 68)),    # Crimson (end)
    ]
    t = max(0.0, min(1.0, float(u)))
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t0 <= t <= t1:
            w = (t - t0) / max(t1 - t0, 1e-6)
            return (
                int(round(c0[0] + (c1[0] - c0[0]) * w)),
                int(round(c0[1] + (c1[1] - c0[1]) * w)),
                int(round(c0[2] + (c1[2] - c0[2]) * w)),
            )
    return stops[-1][1]


def _ortho_basis(view_dir: tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    vx, vy, vz = view_dir
    mag = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
    vx, vy, vz = vx / mag, vy / mag, vz / mag
    # right = normalize(up_world x view_dir) so looking from +X toward origin puts -Y (forward) to the right
    rx, ry, rz = -vy, vx, 0.0
    rmag = math.sqrt(rx * rx + ry * ry + rz * rz)
    if rmag < 1e-6:
        rx, ry, rz = 1.0, 0.0, 0.0
    else:
        rx, ry, rz = rx / rmag, ry / rmag, rz / rmag
    # up = view_dir x right
    ux = vy * rz - vz * ry
    uy = vz * rx - vx * rz
    uz = vx * ry - vy * rx
    umag = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    return (rx, ry, rz), (ux / umag, uy / umag, uz / umag)


def _render_chronophoto_panel(
    skeletons: list[dict[str, list[list[float]]]],
    view_dir: tuple[float, float, float],
    panel_w: int,
    panel_h: int,
    title: str,
    ground_z: float | None = None,
    weapon_bone: str | None = None,
    holds: list[int] | None = None,
) -> Image.Image:
    """Render one anti-aliased RGBA Timelapse Skeleton + Motion-Path panel."""
    right, up = _ortho_basis(view_dir)

    def proj_raw(pt: list[float]) -> tuple[float, float]:
        return (
            pt[0] * right[0] + pt[1] * right[1] + pt[2] * right[2],
            pt[0] * up[0] + pt[1] * up[1] + pt[2] * up[2],
        )

    # Collect all 2D projected points to auto-frame with generous margin
    all_u: list[float] = []
    all_v: list[float] = []
    for sk in skeletons:
        for seg in sk.values():
            for pt in seg:
                u, v = proj_raw(pt)
                all_u.append(u)
                all_v.append(v)
    if ground_z is not None:
        _, gv = proj_raw([0.0, 0.0, ground_z])
        all_v.append(gv)
    if not all_u:
        return Image.new("RGB", (panel_w, panel_h), "#171a21")

    umin, umax = min(all_u), max(all_u)
    vmin, vmax = min(all_v), max(all_v)
    span_u = max(umax - umin, 0.35)
    span_v = max(vmax - vmin, 0.35)
    cu = 0.5 * (umin + umax)
    cv = 0.5 * (vmin + vmax)
    pad_top, pad_bot, pad_x = 34, 18, 22
    scale = min((panel_w - 2 * pad_x) / (span_u * 1.18), (panel_h - pad_top - pad_bot) / (span_v * 1.18))

    def to_px(pt: list[float]) -> tuple[float, float]:
        u, v = proj_raw(pt)
        px = panel_w * 0.5 + (u - cu) * scale
        py = pad_top + (panel_h - pad_top - pad_bot) * 0.5 - (v - cv) * scale
        return (px, py)

    base = Image.new("RGBA", (panel_w, panel_h), (20, 23, 30, 255))
    ov = Image.new("RGBA", (panel_w, panel_h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)

    # Subtle reference grid
    for step in range(-4, 5):
        gx = panel_w * 0.5 + step * 0.25 * scale
        if 8 < gx < panel_w - 8:
            od.line([(gx, pad_top), (gx, panel_h - 8)], fill=(42, 48, 62, 110), width=1)
        gy = pad_top + (panel_h - pad_top - pad_bot) * 0.5 - step * 0.25 * scale
        if pad_top < gy < panel_h - 8:
            od.line([(8, gy), (panel_w - 8, gy)], fill=(42, 48, 62, 110), width=1)

    # Ground plane line
    if ground_z is not None:
        _, gpy = to_px([0.0, 0.0, ground_z])
        if pad_top < gpy < panel_h - 4:
            od.line([(10, gpy), (panel_w - 10, gpy)], fill=(230, 100, 100, 180), width=2)
            od.text((14, max(pad_top, gpy - 14)), "ground", fill=(230, 120, 120, 210))

    n = len(skeletons)
    weapon_candidates = {weapon_bone} if weapon_bone else {"Sword", "Katana", "Spear", "Staff", "Weapon"}

    # Draw overlaid time-colored stick skeletons (chronophotography / onion-skin!)
    for idx, sk in enumerate(skeletons):
        u = idx / float(max(1, n - 1))
        r, g, b = _time_ramp_rgb(u)
        is_endpoint = idx == 0 or idx == n - 1
        alpha = 215 if is_endpoint else 112
        width = 3 if is_endpoint else 2
        for bname, seg in sk.items():
            p0 = to_px(seg[0])
            p1 = to_px(seg[1])
            if bname in weapon_candidates:
                w_alpha = 235 if is_endpoint else 155
                od.line([p0, p1], fill=(min(255, r + 55), min(255, g + 55), min(255, b + 55), w_alpha), width=2 if not is_endpoint else 3)
            else:
                od.line([p0, p1], fill=(r, g, b, alpha), width=width)
            # Subtle joint dot at bone head
            od.ellipse([p0[0] - 2, p0[1] - 2, p0[0] + 2, p0[1] + 2], fill=(r, g, b, min(255, alpha + 30)))

    # Draw bold 3D Motion Paths (trajectories + per-pose spacing dots!)
    w_key = next((wk for wk in weapon_candidates if wk and skeletons and wk in skeletons[0]), None)
    trails: list[tuple[str, str, int, tuple[int, int, int, int]]] = [
        ("Root", "Root", 0, (232, 121, 249, 235)),         # Pelvis / COM (magenta)
        ("Head", "Head", 1, (56, 189, 248, 225)),          # Head tip (cyan)
        ("Foot.L", "Foot.L", 1, (134, 239, 172, 230)),     # Left toe (lime)
        ("Foot.R", "Foot.R", 1, (253, 186, 116, 230)),     # Right toe (orange)
        ("Hand.L", "Forearm.L", 1, (147, 197, 253, 215)),  # Shield / L wrist (sky)
    ]
    if w_key:
        trails.append(("Weapon", w_key, 1, (254, 240, 138, 250)))  # Weapon tip (bright gold!)
    elif skeletons and "Hand.R" in skeletons[0]:
        trails.append(("Hand.R", "Hand.R", 1, (254, 240, 138, 240)))

    for _, bkey, end_idx, col in trails:
        pts = [to_px(sk[bkey][end_idx]) for sk in skeletons if bkey in sk]
        if len(pts) >= 2:
            od.line(pts, fill=col, width=2)
            for idx, pt in enumerate(pts):
                u = idx / float(max(1, len(pts) - 1))
                r, g, b = _time_ramp_rgb(u)
                # Slightly larger dot when hold ticks are long -> visually exposes holds/ease clusters!
                rad = 4 if (holds and idx < len(holds) and holds[idx] >= 5) else 2.6
                od.ellipse([pt[0] - rad, pt[1] - rad, pt[0] + rad, pt[1] + rad], fill=(r, g, b, 245), outline=col)

    out = Image.alpha_composite(base, ov).convert("RGB")
    draw = ImageDraw.Draw(out)
    draw.rectangle((0, 0, panel_w - 1, panel_h - 1), outline="#3a4152")
    draw.rectangle((1, 1, panel_w - 2, 26), fill="#232834")
    draw.text((10, 6), title, fill="#e8edf8")
    return out


def generate_chronophoto_sheet(
    report: dict,
    out_png: Path,
    focus_actions: list[str] | None = None,
    camera_view: tuple[float, float, float] = (0.98, 0.68, 0.39),
    ground_z: float | None = -0.95068,
    weapon_bone: str | None = None,
) -> Path:
    """Render a 3-view Timelapse Skeleton + Motion-Path Overlay (Chronophotography) sheet.

    Overlaps every pose's stick skeleton color-ramped across time (blue -> cyan -> green ->
    amber -> red) plus tick-spaced 3D trajectories for Pelvis, Head, Feet, Shield/Hand.L,
    and Weapon Tip across Side Profile, Front, and Combat Camera views.
    """
    actions = report.get("actions", {})
    names = focus_actions or [k for k in actions if actions[k].get("selector") in (0, 5, 40, 11)] or list(actions)[:4]
    names = [n for n in names if n in actions and any("skeleton" in r for r in actions[n].get("telemetry", []))]
    if not names:
        return out_png

    pw, ph = 540, 390
    header_h = 62
    row_head_h = 28
    total_w = 16 + pw * 3 + 20
    total_h = header_h + len(names) * (row_head_h + ph + 14) + 12

    sheet = Image.new("RGB", (total_w, total_h), "#151820")
    draw = ImageDraw.Draw(sheet)
    draw.text((16, 10), "OB64 Timelapse Skeleton & Motion-Path Chronophotography (Agent Spacing / Arc / Overlap Diagnostic)", fill="#f2f5ff")
    draw.text(
        (16, 32),
        "Time: Blue(start) -> Cyan -> Green -> Amber -> Red(end)   |   Trails: Gold=Weapon Tip  Magenta=Pelvis  Cyan=Head  Lime=L_Foot  Orange=R_Foot  Sky=L_Hand/Shield",
        fill="#a8b4cc",
    )
    # Draw small color legend strip at top-right
    lx0, lx1 = total_w - 220, total_w - 20
    for x in range(lx0, lx1):
        col = _time_ramp_rgb((x - lx0) / max(1, lx1 - lx0 - 1))
        draw.line([(x, 12), (x, 26)], fill=col)
    draw.rectangle((lx0, 12, lx1, 26), outline="#606a80")

    views = [
        ("Side Profile (+X, facing left -Y)", (1.0, 0.0, 0.0)),
        ("Front View (-Y)", (0.0, -1.0, 0.0)),
        ("Combat Camera (Player_Left)", camera_view),
    ]

    for r_idx, act_name in enumerate(names):
        rep = actions[act_name]
        tel = rep.get("telemetry", [])
        skels = [r["skeleton"] for r in tel if "skeleton" in r]
        holds = [int(r.get("hold", 1)) for r in tel if "skeleton" in r]
        y0 = header_h + r_idx * (row_head_h + ph + 14)
        total_ticks = sum(holds)
        strain_info = rep.get("mesh_strain", {})
        loco_info = rep.get("locomotion_audit", {})
        extra = ""
        if strain_info:
            extra += f"  |  strain_p99={strain_info.get('worst_p99', 1.0):.2f}x(waist={strain_info.get('worst_waist_p99', 1.0):.2f}x,max={strain_info.get('worst_max', 1.0):.2f}x)"
        if loco_info and rep.get("selector") in (5, 11):
            extra += f"  |  sway={loco_info.get('pelvis_lat_sway', 0.0):.3f}m roll={loco_info.get('max_chest_roll_deg', 0.0):.1f}d sweep={loco_info.get('weapon_sweep_deg', 0.0):.1f}d"
        summary = (
            f"{act_name}  ({len(skels)} poses / {total_ticks} ticks)  |  "
            f"head_bob={rep.get('head_bob', 0.0):.3f}  |  "
            f"frozen={rep.get('frozen_hold_ticks', 0)}t  |  "
            f"poles={len(rep.get('pole_spikes', []))}"
            f"{extra}"
        )
        draw.text((16, y0 + 5), summary, fill="#f0e6d2")

        for c_idx, (vtitle, vdir) in enumerate(views):
            panel = _render_chronophoto_panel(
                skels,
                view_dir=vdir,
                panel_w=pw,
                panel_h=ph,
                title=vtitle,
                ground_z=ground_z,
                weapon_bone=weapon_bone,
                holds=holds,
            )
            sheet.paste(panel, (16 + c_idx * (pw + 8), y0 + row_head_h))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    return out_png


def generate_donor_chronophoto(
    donor_json: Path,
    out_png: Path,
    title: str | None = None,
    max_frames: int = 20,
    camera_view: tuple[float, float, float] = (0.98, 0.68, 0.39),
) -> Path:
    """Render a 3-view Timelapse Skeleton sheet directly from a sampled donor JSON."""
    data = read_json(donor_json)
    samples = data.get("samples", [])[:max_frames]
    skels: list[dict[str, list[list[float]]]] = []
    min_z = float("inf")
    for s in samples:
        sk: dict[str, list[list[float]]] = {}
        for bn, bd in s.get("bones", {}).items():
            h, t = bd["head"], bd["tail"]
            sk[bn] = [h, t]
            min_z = min(min_z, float(h[2]), float(t[2]))
        skels.append(sk)

    act_label = title or f"Donor: {data.get('action', donor_json.stem)} ({data.get('preset', '')})"
    fake_report = {
        "actions": {
            act_label: {
                "selector": 5,
                "head_bob": 0.0,
                "frozen_hold_ticks": 0,
                "upper_body_travel": 0.0,
                "pole_spikes": [],
                "telemetry": [{"skeleton": sk, "hold": 2} for sk in skels],
            }
        }
    }
    return generate_chronophoto_sheet(
        fake_report,
        out_png,
        focus_actions=[act_label],
        camera_view=camera_view,
        ground_z=min_z if min_z < 1e6 else 0.0,
    )


def generate_telemetry_chart(report: dict, out_png: Path, focus_actions: list[str] | None = None) -> Path:
    """Render an agent-readable motion telemetry PNG (head bob, heel/toe tracks, pole jumps)."""
    actions = report["actions"]
    names = focus_actions or [k for k in actions if actions[k].get("selector") in (0, 5, 40)] or list(actions)[:3]
    names = [n for n in names if n in actions]
    if not names:
        names = list(actions)[:3]

    row_h = 210
    w = 960
    h = 44 + row_h * len(names)
    im = Image.new("RGB", (w, h), "#1a1d24")
    draw = ImageDraw.Draw(im)
    status_col = "#59d98e" if report["passed"] else "#ff6b6b"
    skin = report.get("skin", {})
    draw.text(
        (14, 12),
        f"OB64 Motion Telemetry | passed={report.get('passed')} | unweighted={skin.get('unweighted_vertices', 0)} | leaks={skin.get('zone_leaks', {})}",
        fill=status_col,
    )

    for row_idx, act_name in enumerate(names):
        rep = actions[act_name]
        tel = rep.get("telemetry", [])
        y0 = 40 + row_idx * row_h
        draw.rectangle((10, y0, w - 10, y0 + row_h - 10), fill="#232732", outline="#3c4252")
        header = (
            f"{act_name} ({rep.get('frames', len(tel))} poses) | head_bob={rep.get('head_bob', 0.0):.4f} | "
            f"wrist_max={rep.get('worst_wrist_deg', 0.0):.1f}deg | grip_gap={rep.get('worst_grip_gap', 0.0):.5f} | "
            f"pole_spikes={len(rep.get('pole_spikes', []))}"
        )
        draw.text((20, y0 + 8), header, fill="#efe9dc")

        if len(tel) < 2:
            continue

        # Left chart: Head Z + L/R toe Z normalized
        gx0, gy0, gx1, gy1 = 24, y0 + 34, 460, y0 + row_h - 24
        draw.rectangle((gx0, gy0, gx1, gy1), fill="#171a21", outline="#353b4a")
        draw.text((gx0 + 6, gy0 + 4), "Head Z (cyan) | L_toe Z (green) | R_toe Z (orange)", fill="#a8b0c2")

        def plot_series(vals: list[float], color: str, lo: float | None = None, hi: float | None = None) -> None:
            if len(vals) < 2:
                return
            vmin = min(vals) if lo is None else lo
            vmax = max(vals) if hi is None else hi
            span = max(vmax - vmin, 1e-4)
            pts = []
            for i, v in enumerate(vals):
                px = gx0 + 8 + (gx1 - gx0 - 16) * i / (len(vals) - 1)
                py = gy1 - 10 - (gy1 - gy0 - 28) * ((v - vmin) / span)
                pts.append((px, py))
            draw.line(pts, fill=color, width=2)

        head_zs = [r["head_z"] for r in tel if "head_z" in r]
        if head_zs:
            plot_series(head_zs, "#5ccfe6")
        l_toe = [r["sole"]["L_toe"][2] for r in tel if "sole" in r and "L_toe" in r["sole"]]
        r_toe = [r["sole"]["R_toe"][2] for r in tel if "sole" in r and "R_toe" in r["sole"]]
        if l_toe and r_toe:
            z_lo = min(min(l_toe), min(r_toe))
            z_hi = max(max(l_toe), max(r_toe))
            plot_series(l_toe, "#6ee787", z_lo, z_hi)
            plot_series(r_toe, "#ffa657", z_lo, z_hi)

        # Right chart: Per-frame max limb pole jump (degrees)
        bx0, by0, bx1, by1 = 486, y0 + 34, w - 24, y0 + row_h - 24
        draw.rectangle((bx0, by0, bx1, by1), fill="#171a21", outline="#353b4a")
        draw.text((bx0 + 6, by0 + 4), "Per-frame max limb pole jump deg (red > 75 deg)", fill="#a8b0c2")
        jumps = [float(r.get("max_pole_jump_deg", 0.0)) for r in tel]
        ymax = max(90.0, max(jumps, default=1.0))
        bar_w = max(4, (bx1 - bx0 - 16) / max(len(jumps), 1))
        for i, jdeg in enumerate(jumps):
            x_left = bx0 + 8 + i * bar_w
            bh = (by1 - by0 - 26) * (jdeg / ymax)
            col = "#ff5c5c" if jdeg > 75.0 else "#7aa2f7"
            draw.rectangle((x_left, by1 - 8 - bh, x_left + max(2, bar_w - 2), by1 - 8), fill=col)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def generate_filmstrip_sheet(
    plates_dir: Path,
    recipes: dict,
    out_jpg: Path,
    action_names: list[str] | None = None,
    equip_suffix: str = "equip",
    max_cols: int = 10,
) -> Path:
    """Create a dense dual-view contact strip so headless agents can inspect full motion arcs."""
    chosen = action_names or [k for k in recipes if recipes[k].get("selector") in (5, 40)] or list(recipes)[:2]
    chosen = [a for a in chosen if a in recipes]
    views = ("Player_Left", "Enemy_Right")
    tile_w, tile_h = 180, 168

    rows_data: list[tuple[str, str, list[tuple[str, Image.Image]]]] = []
    for act in chosen:
        sched = recipes[act]["schedule"]
        step = max(1, len(sched) // max_cols)
        picked = sched[::step][:max_cols]
        for view in views:
            row_tiles: list[tuple[str, Image.Image]] = []
            for pose_name, hold in picked:
                bp = plates_dir / view / f"{pose_name}.body.png"
                ep = plates_dir / view / f"{pose_name}.{equip_suffix}.png"
                if not bp.is_file():
                    continue
                body = Image.open(bp).convert("RGBA")
                if ep.is_file():
                    body = Image.alpha_composite(body, Image.open(ep).convert("RGBA"))
                bb = body.getbbox()
                if bb:
                    pad = 24
                    l = max(0, bb[0] - pad)
                    t = max(0, bb[1] - pad)
                    r = min(body.width, bb[2] + pad)
                    b = min(body.height, bb[3] + pad)
                    body = body.crop((l, t, r, b))
                body.thumbnail((tile_w - 8, tile_h - 24), Image.Resampling.LANCZOS)
                row_tiles.append((f"{pose_name} ({hold}t)", body))
            if row_tiles:
                rows_data.append((act, view, row_tiles))

    if not rows_data:
        raise RuntimeError(f"No rendered plates found in {plates_dir} for actions {chosen}")

    cols = max(len(r[2]) for r in rows_data)
    sheet = Image.new("RGB", (cols * tile_w + 16, len(rows_data) * (tile_h + 22) + 16), "#22252d")
    draw = ImageDraw.Draw(sheet)

    for r_idx, (act, view, tiles) in enumerate(rows_data):
        y0 = 8 + r_idx * (tile_h + 22)
        draw.text((10, y0), f"{act} | {view}", fill="#f0eadc")
        for c_idx, (label, thumb) in enumerate(tiles):
            x0 = 8 + c_idx * tile_w
            draw.rectangle((x0 + 2, y0 + 18, x0 + tile_w - 2, y0 + tile_h + 16), fill="#2c303a", outline="#3f4554")
            px = x0 + (tile_w - thumb.width) // 2
            py = y0 + 20 + (tile_h - 24 - thumb.height) // 2
            sheet.paste(thumb, (px, py), thumb)
            draw.text((x0 + 6, y0 + tile_h - 2), label, fill="#c9c4b7")

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg, quality=92)
    return out_jpg


def generate_grip_closeup_sheet(
    plates_dir: Path,
    metrics: dict,
    out_jpg: Path,
    pose_names: list[str],
    views: dict[str, list[float]],
    plate_size: tuple[int, int],
    plate_scale: float,
    plate_center: tuple[float, float, float],
    equip_suffix: str = "equip",
) -> Path:
    """Auto-crop 4-beat grip & wrist close-ups around the evaluated 3D weapon grip."""
    import math

    def _norm3(a):
        n = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
        return (a[0] / n, a[1] / n, a[2] / n)

    def _cross3(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    def project_pt(vdir, pt):
        v = _norm3(vdir)
        right = _norm3(_cross3((0.0, 0.0, 1.0), v))
        up = _cross3(v, right)
        d = (pt[0] - plate_center[0], pt[1] - plate_center[1], pt[2] - plate_center[2])
        dot_r = d[0] * right[0] + d[1] * right[1] + d[2] * right[2]
        dot_u = d[0] * up[0] + d[1] * up[1] + d[2] * up[2]
        return (
            plate_size[0] / 2.0 + dot_r * plate_scale,
            plate_size[1] / 2.0 - dot_u * plate_scale,
        )

    valid_poses = [p for p in pose_names if p in metrics and "grip" in metrics[p]]
    if not valid_poses:
        # Spread samples across distinct actions (e.g. Idle, Advance, Attack windup/impact).
        by_action: dict[str, list[str]] = {}
        for pname in sorted(metrics):
            if "grip" in metrics[pname]:
                act = metrics[pname].get("action", "default")
                by_action.setdefault(act, []).append(pname)
        picked: list[str] = []
        for act_poses in by_action.values():
            picked.append(act_poses[0])
            if len(act_poses) > 4:
                picked.append(act_poses[len(act_poses) // 2])
        valid_poses = picked[:4] or [p for p in sorted(metrics) if "grip" in metrics[p]][:4]
    view_names = list(views.keys())
    cell = 280
    sheet = Image.new("RGB", (len(valid_poses) * cell + 16, len(view_names) * (cell + 24) + 16), "#1e2128")
    draw = ImageDraw.Draw(sheet)

    for v_idx, vname in enumerate(view_names):
        y0 = 8 + v_idx * (cell + 24)
        for p_idx, pname in enumerate(valid_poses):
            bp = plates_dir / vname / f"{pname}.body.png"
            ep = plates_dir / vname / f"{pname}.{equip_suffix}.png"
            if not bp.is_file():
                continue
            im = Image.open(bp).convert("RGBA")
            if ep.is_file():
                im = Image.alpha_composite(im, Image.open(ep).convert("RGBA"))
            gx, gy = project_pt(views[vname], metrics[pname]["grip"])
            half = int(round(0.24 * plate_scale))
            l = max(0, int(gx) - half)
            t = max(0, int(gy) - half)
            r = min(im.width, int(gx) + half)
            b = min(im.height, int(gy) + half)
            crop = im.crop((l, t, r, b)).resize((cell - 8, cell - 8), Image.Resampling.LANCZOS)
            bg = Image.new("RGB", (cell - 8, cell - 8), "#2c303a")
            bg.paste(crop, (0, 0), crop)
            x0 = 8 + p_idx * cell
            sheet.paste(bg, (x0 + 4, y0 + 20))
            draw.text((x0 + 8, y0 + 3), f"{vname.split('_')[0]} | {pname}", fill="#f0eadc")

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg, quality=93)
    return out_jpg


def _strain_color_rgba(ratio: float) -> tuple[int, int, int, int]:
    if ratio >= 2.20:
        return (255, 56, 68, 240)
    if ratio >= 1.70:
        return (255, 148, 42, 225)
    return (250, 224, 72, 200)


def generate_strain_heatmap_sheet(
    report: dict,
    out_png: Path,
    focus_actions: list[str] | None = None,
    camera_view: tuple[float, float, float] = (0.98, 0.68, 0.39),
    ground_z: float | None = -0.95068,
) -> Path:
    """Render a 3-view Mesh Edge-Strain Heatmap & Culprit Weight Diagnostic sheet.

    Plots stretched mesh edge midpoints (>1.35x yellow, >1.70x orange, >2.20x crimson)
    overlaid on the worst-strain pose's 3-view skeleton, with culprit vertex-group
    weights and locomotion anti-waddle / weapon-carry audit values.
    """
    actions = report.get("actions", {})
    names = focus_actions or [k for k in actions if actions[k].get("selector") in (5, 40, 11, 0)] or list(actions)[:4]
    names = [n for n in names if n in actions and actions[n].get("mesh_strain")]
    if not names:
        return out_png

    pw, ph = 460, 340
    header_h = 66
    row_head_h = 46
    total_w = 16 + pw * 3 + 20
    total_h = header_h + len(names) * (row_head_h + ph + 14) + 12

    sheet = Image.new("RGB", (total_w, total_h), "#151820")
    draw = ImageDraw.Draw(sheet)
    status_col = "#59d98e" if report.get("passed", True) else "#ff6b6b"
    pv = report.get("skin", {}).get("preserve_volume", False)
    draw.text(
        (16, 10),
        f"OB64 Mesh Edge-Strain Heatmap & Locomotion Guardrails  |  passed={report.get('passed')}  |  preserve_volume(DQ)={pv}",
        fill=status_col,
    )
    draw.text(
        (16, 34),
        "Strain Dots: Yellow = 1.35x..1.70x   |   Orange = 1.70x..2.20x   |   Crimson = >2.20x (taffy pull / weight bleed)",
        fill="#a8b4cc",
    )

    views = [
        ("Side Profile (+X)", (1.0, 0.0, 0.0)),
        ("Front View (-Y)", (0.0, -1.0, 0.0)),
        ("Combat Camera", camera_view),
    ]

    for r_idx, act_name in enumerate(names):
        rep = actions[act_name]
        ms = rep["mesh_strain"]
        wf = ms.get("worst_frame", {})
        loco = rep.get("locomotion_audit", {})
        y0 = header_h + r_idx * (row_head_h + ph + 14)

        culprits = wf.get("culprits", [])
        top_c = culprits[0] if culprits else {}
        c_str = f"top_culprit={top_c.get('ratio', 1.0):.2f}x@{top_c.get('rest_pos', [])} {top_c.get('weights', {})}" if top_c else "no_edges>1.35x"
        bands = wf.get("bands", {})
        b_summary = "  ".join(f"{bk}:{bv.get('p99', 1.0):.2f}/{bv.get('max', 1.0):.2f}x" for bk, bv in bands.items())
        line1 = (
            f"{act_name} (worst={wf.get('pose', '?')})  |  p99={ms.get('worst_p99', 1.0):.3f}x  "
            f"waist_p99={ms.get('worst_waist_p99', 1.0):.3f}x  max={ms.get('worst_max', 1.0):.2f}x  "
            f"over_peak={ms.get('worst_over_peak_edges', 0)}  |  "
            f"sway={loco.get('pelvis_lat_sway', 0.0):.3f}m  roll={loco.get('max_chest_roll_deg', 0.0):.1f}d  "
            f"opp_roll={loco.get('max_opposing_roll_deg', 0.0):.1f}d  sweep={loco.get('weapon_sweep_deg', 0.0):.1f}d  "
            f"grip={loco.get('weapon_grip_travel', 0.0):.3f}m"
        )
        line2 = f"  Bands(p99/max): {b_summary}  |  {c_str}"
        draw.text((16, y0 + 2), line1[:195], fill="#f0e6d2")
        draw.text((16, y0 + 22), line2[:200], fill="#9cb0cc")

        # Find skeleton for the worst-strain pose
        tel = rep.get("telemetry", [])
        target_pose = wf.get("pose")
        skel = next((t["skeleton"] for t in tel if t.get("pose") == target_pose and "skeleton" in t), None)
        if skel is None and tel:
            skel = tel[0].get("skeleton", {})
        hot_pts = wf.get("hot_points", [])

        for c_idx, (vtitle, vdir) in enumerate(views):
            right, up = _ortho_basis(vdir)

            def proj_raw(pt: list[float]) -> tuple[float, float]:
                return (
                    pt[0] * right[0] + pt[1] * right[1] + pt[2] * right[2],
                    pt[0] * up[0] + pt[1] * up[1] + pt[2] * up[2],
                )

            all_u: list[float] = []
            all_v: list[float] = []
            if skel:
                for seg in skel.values():
                    for pt in seg:
                        u, v = proj_raw(pt)
                        all_u.append(u)
                        all_v.append(v)
            for hp in hot_pts:
                u, v = proj_raw(hp[:3])
                all_u.append(u)
                all_v.append(v)
            if ground_z is not None:
                _, gv = proj_raw([0.0, 0.0, ground_z])
                all_v.append(gv)
            if not all_u:
                panel = Image.new("RGB", (pw, ph), "#171a21")
            else:
                umin, umax = min(all_u), max(all_u)
                vmin, vmax = min(all_v), max(all_v)
                span_u = max(umax - umin, 0.35)
                span_v = max(vmax - vmin, 0.35)
                cu, cv = 0.5 * (umin + umax), 0.5 * (vmin + vmax)
                pad_top, pad_bot, pad_x = 30, 14, 18
                scale = min((pw - 2 * pad_x) / (span_u * 1.18), (ph - pad_top - pad_bot) / (span_v * 1.18))

                def to_px(pt: list[float]) -> tuple[float, float]:
                    u, v = proj_raw(pt)
                    return (
                        pw * 0.5 + (u - cu) * scale,
                        pad_top + (ph - pad_top - pad_bot) * 0.5 - (v - cv) * scale,
                    )

                base = Image.new("RGBA", (pw, ph), (20, 23, 30, 255))
                ov = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
                od = ImageDraw.Draw(ov)
                if ground_z is not None:
                    _, gpy = to_px([0.0, 0.0, ground_z])
                    if pad_top < gpy < ph - 4:
                        od.line([(10, gpy), (pw - 10, gpy)], fill=(200, 90, 90, 150), width=1)
                if skel:
                    for seg in skel.values():
                        p0, p1 = to_px(seg[0]), to_px(seg[1])
                        od.line([p0, p1], fill=(120, 145, 185, 190), width=2)
                # Plot stretched edge points (lowest ratio first so crimson hotspots render on top)
                for hp in sorted(hot_pts, key=lambda x: x[3]):
                    px, py = to_px(hp[:3])
                    col = _strain_color_rgba(float(hp[3]))
                    rad = 4.2 if hp[3] >= 2.20 else (3.0 if hp[3] >= 1.70 else 2.2)
                    od.ellipse([px - rad, py - rad, px + rad, py + rad], fill=col)
                panel = Image.alpha_composite(base, ov).convert("RGB")
                pdraw = ImageDraw.Draw(panel)
                pdraw.rectangle((0, 0, pw - 1, ph - 1), outline="#3a4152")
                pdraw.rectangle((1, 1, pw - 2, 24), fill="#232834")
                pdraw.text((8, 5), f"{vtitle} | {wf.get('pose', '?')} ({len(hot_pts)} hot samples)", fill="#e8edf8")
            sheet.paste(panel, (16 + c_idx * (pw + 8), y0 + row_head_h))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    return out_png


def generate_onionskin_sheet(
    plates_dir: Path,
    recipes: dict,
    report: dict,
    out_png: Path,
    action_names: list[str] | None = None,
    equip_suffix: str = "equip",
    view: str = "Player_Left",
) -> Path:
    """Render a Rendered-Mesh Onion-Skin Timelapse + 640px Worst-Strain Close-Up sheet.

    Composites 5 evenly spaced rendered armor plates with time-ramped alpha on the left
    (exposing actual silhouette waddle, waist deformation, and blade sweep envelope),
    paired with a full-detail close-up of the worst-strain pose on the right.
    """
    vdir = plates_dir / view
    if not vdir.is_dir():
        return out_png
    chosen = action_names or [k for k in recipes if recipes[k].get("selector") in (5, 40, 11, 0)] or list(recipes)[:4]
    chosen = [a for a in chosen if a in recipes]
    if not chosen:
        return out_png

    def load_plate(pose_name: str) -> Image.Image | None:
        bp = vdir / f"{pose_name}.body.png"
        if not bp.is_file():
            return None
        im = Image.open(bp).convert("RGBA")
        ep = vdir / f"{pose_name}.{equip_suffix}.png"
        if ep.is_file():
            im = Image.alpha_composite(im, Image.open(ep).convert("RGBA"))
        return im

    cell_w, cell_h = 620, 560
    header_h = 54
    row_head_h = 28
    total_w = 16 + cell_w * 2 + 12 + 16
    total_h = header_h + len(chosen) * (row_head_h + cell_h + 14) + 12
    sheet = Image.new("RGB", (total_w, total_h), "#161922")
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (16, 10),
        f"OB64 Rendered Mesh Onion-Skin Timelapse & Worst-Strain Close-Up ({view})",
        fill="#f2f5ff",
    )
    draw.text(
        (16, 30),
        "Left: 5-pose rendered mesh overlay across cycle (exposes torso lean, waddle & sword sweep)  |  Right: High-res close-up of worst-strain pose",
        fill="#a8b4cc",
    )

    actions_rep = report.get("actions", {})
    for r_idx, act_name in enumerate(chosen):
        sched = recipes[act_name]["schedule"]
        n = len(sched)
        if n == 0:
            continue
        idxs = sorted({int(round(i * (n - 1) / 4.0)) for i in range(min(5, n))})
        loaded = [(sched[i][0], load_plate(sched[i][0])) for i in idxs]
        loaded = [(pn, im) for pn, im in loaded if im is not None]
        if not loaded:
            continue

        # Unified crop box across the 5 frames so motion amplitude is honest
        l_min, t_min, r_max, b_max = 10**9, 10**9, 0, 0
        for _, im in loaded:
            bb = im.getbbox()
            if bb:
                l_min = min(l_min, bb[0])
                t_min = min(t_min, bb[1])
                r_max = max(r_max, bb[2])
                b_max = max(b_max, bb[3])
        w0, h0 = loaded[0][1].size
        pad = 36
        crop_box = (max(0, l_min - pad), max(0, t_min - pad), min(w0, r_max + pad), min(h0, b_max + pad))

        # Build time-weighted rendered onion-skin composite
        onion_canvas = Image.new("RGBA", (crop_box[2] - crop_box[0], crop_box[3] - crop_box[1]), (34, 38, 48, 255))
        alphas = [0.24, 0.34, 0.48, 0.65, 1.0]
        tints = [(110, 165, 255), (90, 220, 235), (120, 230, 155), (245, 200, 115), (255, 255, 255)]
        for k, (_, im) in enumerate(loaded):
            sub = im.crop(crop_box)
            a_scale = alphas[min(k, len(alphas) - 1)]
            tr, tg, tb = tints[min(k, len(tints) - 1)]
            r_ch, g_ch, b_ch, a_ch = sub.split()
            if k < len(loaded) - 1:
                r_ch = r_ch.point(lambda v, t=tr: int(v * 0.65 + t * 0.35))
                g_ch = g_ch.point(lambda v, t=tg: int(v * 0.65 + t * 0.35))
                b_ch = b_ch.point(lambda v, t=tb: int(v * 0.65 + t * 0.35))
            a_ch = a_ch.point(lambda v, s=a_scale: int(v * s))
            tinted = Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch))
            onion_canvas = Image.alpha_composite(onion_canvas, tinted)
        onion_rgb = onion_canvas.convert("RGB")
        onion_rgb.thumbnail((cell_w - 8, cell_h - 8), Image.Resampling.LANCZOS)

        # Right pane: high-res tight crop of worst-strain pose (or middle pose fallback)
        wf = actions_rep.get(act_name, {}).get("mesh_strain", {}).get("worst_frame", {})
        worst_pn = wf.get("pose") or loaded[len(loaded) // 2][0]
        worst_im = load_plate(worst_pn) or loaded[0][1]
        wbb = worst_im.getbbox()
        if wbb:
            wpad = 24
            wc = worst_im.crop(
                (max(0, wbb[0] - wpad), max(0, wbb[1] - wpad), min(worst_im.width, wbb[2] + wpad), min(worst_im.height, wbb[3] + wpad))
            )
        else:
            wc = worst_im
        wc.thumbnail((cell_w - 8, cell_h - 8), Image.Resampling.LANCZOS)
        worst_bg = Image.new("RGB", (cell_w - 8, cell_h - 8), (34, 38, 48))
        worst_bg.paste(wc, ((cell_w - 8 - wc.width) // 2, (cell_h - 8 - wc.height) // 2), wc)

        y0 = header_h + r_idx * (row_head_h + cell_h + 14)
        ms = actions_rep.get(act_name, {}).get("mesh_strain", {})
        draw.text(
            (16, y0 + 5),
            f"{act_name}  |  Onion-skin poses: {[p for p, _ in loaded]}  |  Right close-up: {worst_pn} (p99={ms.get('worst_p99', 1.0):.2f}x, waist={ms.get('worst_waist_p99', 1.0):.2f}x, max={ms.get('worst_max', 1.0):.2f}x)",
            fill="#f0e6d2",
        )

        # Paste left onion-skin
        lx = 16
        ly = y0 + row_head_h
        draw.rectangle((lx, ly, lx + cell_w, ly + cell_h), fill="#222630", outline="#3c4355")
        sheet.paste(onion_rgb, (lx + (cell_w - onion_rgb.width) // 2, ly + (cell_h - onion_rgb.height) // 2))

        # Paste right close-up
        rx = 16 + cell_w + 12
        draw.rectangle((rx, ly, rx + cell_w, ly + cell_h), fill="#222630", outline="#3c4355")
        sheet.paste(worst_bg, (rx + 4, ly + 4))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    return out_png


def verify_class(
    config_path: Path,
    out_dir: Path,
    blend_override: Path | None = None,
    plates_dir: Path | None = None,
    actions: list[str] | None = None,
    threads: int = 4,
) -> dict:
    cfg = read_json(config_path)
    blend_path = blend_override or (config_path.parent / cfg["scene"]["blend"]).resolve()
    report_path = out_dir.resolve() / "verification_report.json"
    args = ["--config", str(config_path.resolve()), "--out", str(report_path)]
    if actions:
        args.append("--actions")
        args.extend(actions)
    run_blender_script(blend_path, package_dir() / "blender_verify.py", args, threads=threads)
    report = read_json(report_path)

    generate_telemetry_chart(report, out_dir / "diagnostic-telemetry.png", focus_actions=actions)
    cam_views = cfg.get("cameras", {})
    primary_cam = tuple(float(v) for v in cam_views.get("Player_Left", next(iter(cam_views.values()), [0.98, 0.68, 0.39])))
    generate_chronophoto_sheet(
        report,
        out_dir / "diagnostic-chronophoto.png",
        focus_actions=actions,
        camera_view=primary_cam,
        ground_z=cfg.get("render", {}).get("ground_z", -0.95068),
        weapon_bone=cfg.get("metrics", {}).get("weapon_bone"),
    )
    generate_strain_heatmap_sheet(
        report,
        out_dir / "diagnostic-strain.png",
        focus_actions=actions,
        camera_view=primary_cam,
        ground_z=cfg.get("render", {}).get("ground_z", -0.95068),
    )

    if plates_dir and (plates_dir / "Player_Left").is_dir():
        recipes_file = cfg.get("recipes_file")
        recipes = read_json((config_path.parent / recipes_file).resolve()) if recipes_file else cfg.get("actions", {})
        equip_suffix = cfg["render"].get("equip_plate_suffix", "equip")
        if recipes:
            generate_filmstrip_sheet(plates_dir, recipes, out_dir / "diagnostic-filmstrip.jpg", action_names=actions, equip_suffix=equip_suffix)
            generate_onionskin_sheet(plates_dir, recipes, report, out_dir / "diagnostic-onionskin.png", action_names=actions, equip_suffix=equip_suffix)
        metrics_file = plates_dir.parent / "metrics.json"
        if metrics_file.is_file():
            metrics = read_json(metrics_file)
            key_poses = cfg.get("verify", {}).get("grip_closeup_poses", [])
            sample_img = next((plates_dir / "Player_Left").glob("*.body.png"), None)
            if sample_img:
                with Image.open(sample_img) as sim:
                    psize = sim.size
                scale_mult = psize[0] / float(cfg["render"]["plate_size"][0])
                generate_grip_closeup_sheet(
                    plates_dir,
                    metrics,
                    out_dir / "diagnostic-grips.jpg",
                    pose_names=key_poses,
                    views=cfg["cameras"],
                    plate_size=psize,
                    plate_scale=float(cfg["render"]["plate_scale"]) * scale_mult,
                    plate_center=tuple(float(v) for v in cfg["render"]["plate_center"]),
                    equip_suffix=equip_suffix,
                )
    return report
