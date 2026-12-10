"""Geometry verification runner and Agent Motion Diagnostic Sheet generator."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .env import package_dir, read_json, run_blender_script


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

    if plates_dir and (plates_dir / "Player_Left").is_dir():
        recipes_file = cfg.get("recipes_file")
        recipes = read_json((config_path.parent / recipes_file).resolve()) if recipes_file else cfg.get("actions", {})
        equip_suffix = cfg["render"].get("equip_plate_suffix", "equip")
        if recipes:
            generate_filmstrip_sheet(plates_dir, recipes, out_dir / "diagnostic-filmstrip.jpg", action_names=actions, equip_suffix=equip_suffix)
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
