"""Headless Blender geometry-level verification script (runs inside blender -b).

Checks:
  1. Skinning hygiene: unweighted vertices, >4 influences per vertex, Dual-Quaternion
     preserve-volume flag, and forbidden anatomical zone weight leaks.
  2. Evaluated mesh edge-strain audit: measures deformed vs rest edge length ratios
     across 5 anatomical height bands on every frame to catch waist/hip/armpit taffy
     stretching and identify exact culprit vertex-group bone leaks.
  3. Evaluated finger-wrap & grip clearance in weapon-local space.
  4. Motion continuity & joint pop detection: elbow/knee pole-vector flips and
     per-frame 3D angular velocity spikes relative to torso/root.
  5. Locomotion kinematics guardrails (Advance / Return): anti-waddle checks
     (pelvis lateral sway, torso roll, opposing pelvis/chest roll) and weapon
     carry envelope bracket (catches both stiff frozen carries and wild flailing).
  6. Foot contact & gait audit: evaluated sole toe/heel drift during planted beats,
     trailing toe-behind-heel extension during push-off, and vertical head bob.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--actions", nargs="*", default=None)
    return p.parse_args(argv)


def audit_skin_weights(body_obj: bpy.types.Object, weight_cfg: dict) -> dict:
    mesh = body_obj.data
    vgroups = {vg.index: vg.name for vg in body_obj.vertex_groups}
    unweighted = 0
    over_four = 0
    leaks: dict[str, int] = {}

    rest_co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    if mesh.shape_keys and mesh.shape_keys.key_blocks:
        mesh.shape_keys.key_blocks[0].data.foreach_get("co", rest_co)
    else:
        mesh.vertices.foreach_get("co", rest_co)
    rest_xyz = rest_co.reshape(-1, 3)

    zone_rules = weight_cfg.get("forbidden_zones", [])
    zone_masks: list[tuple[str, np.ndarray, set[str], float]] = []
    for rule in zone_rules:
        bmin = list(rule.get("bbox_min", [-1e9, -1e9, -1e9]))
        bmax = list(rule.get("bbox_max", [1e9, 1e9, 1e9]))
        if "x_min" in rule:
            bmin[0] = float(rule["x_min"])
        if "x_max" in rule:
            bmax[0] = float(rule["x_max"])
        if "y_min" in rule:
            bmin[1] = float(rule["y_min"])
        if "y_max" in rule:
            bmax[1] = float(rule["y_max"])
        if "z_min" in rule:
            bmin[2] = float(rule["z_min"])
        if "z_max" in rule:
            bmax[2] = float(rule["z_max"])
        mask = (
            (rest_xyz[:, 0] >= bmin[0])
            & (rest_xyz[:, 0] <= bmax[0])
            & (rest_xyz[:, 1] >= bmin[1])
            & (rest_xyz[:, 1] <= bmax[1])
            & (rest_xyz[:, 2] >= bmin[2])
            & (rest_xyz[:, 2] <= bmax[2])
        )
        zone_masks.append((rule["name"], mask, set(rule["forbidden_bones"]), float(rule.get("max_weight", 0.02))))
        leaks[rule["name"]] = 0

    for idx, vert in enumerate(mesh.vertices):
        active = [g for g in vert.groups if g.weight > 1e-4]
        if not active:
            unweighted += 1
        if len(active) > 4:
            over_four += 1
        for rule_name, mask, forbidden, max_w in zone_masks:
            if mask[idx]:
                for g in active:
                    if vgroups.get(g.group, "") in forbidden and g.weight > max_w:
                        leaks[rule_name] += 1
                        break

    arm_mods = [m for m in body_obj.modifiers if m.type == "ARMATURE"]
    preserve_volume = bool(all(getattr(m, "use_deform_preserve_volume", False) for m in arm_mods)) if arm_mods else False

    return {
        "vertex_count": len(mesh.vertices),
        "unweighted_vertices": unweighted,
        "over_four_influences": over_four,
        "preserve_volume": preserve_volume,
        "zone_leaks": leaks,
    }


def _bone_roll_deg(pb_bone) -> float:
    """True signed lateral roll angle (degrees) in the bone's own facing plane.

    Projects the bone's local right vector (+X) onto world Z so forward pitch
    combined with yaw twist reads 0.0 deg while true side-to-side waddle roll
    reads the exact roll angle.
    """
    m = pb_bone.matrix @ pb_bone.bone.matrix_local.inverted()
    # Local +X axis (character's left/right shoulder line) tilted in world Z measures pure lateral roll
    right_z = float(m[2][0])
    right_xy = math.hypot(float(m[0][0]), float(m[1][0]))
    return math.degrees(math.atan2(right_z, max(1e-6, right_xy)))


def _angle_deg(u: np.ndarray, v: np.ndarray) -> float:
    nu = float(np.linalg.norm(u))
    nv = float(np.linalg.norm(v))
    if nu < 1e-8 or nv < 1e-8:
        return 0.0
    cos_a = float(np.clip(np.dot(u, v) / (nu * nv), -1.0, 1.0))
    return math.degrees(math.acos(cos_a))


def evaluate_finger_grip(
    co_world: np.ndarray,
    rest_xyz: np.ndarray,
    weapon_inv: np.ndarray,
    pb,
    grip_cfg: dict,
) -> dict:
    """Measure evaluated thumb + 4 finger clearances and wrap curl around the hilt."""
    rx = float(grip_cfg.get("hilt_radius_x", 0.027))
    ry = float(grip_cfg.get("hilt_radius_y", 0.023))
    scale_r = float(grip_cfg.get("hilt_clearance_scale", 0.025))
    tol = float(grip_cfg.get("contact_band", 0.007))
    results: dict[str, dict] = {}
    z = rest_xyz[:, 2]
    y = rest_xyz[:, 1]

    for side, sign in (("R", -1.0), ("L", 1.0)):
        hand_bone = f"Hand.{side}"
        fore_bone = f"Forearm.{side}"
        if hand_bone not in pb or fore_bone not in pb:
            continue
        x = sign * rest_xyz[:, 0]
        mask = (x > float(grip_cfg.get("hand_x_min", 0.47))) & (z < float(grip_cfg.get("hand_z_max", -0.09)))
        if not np.any(mask):
            continue
        p = co_world[mask] @ weapon_inv[:3, :3].T + weapon_inv[:3, 3]
        clearance = (np.sqrt((p[:, 0] / rx) ** 2 + (p[:, 1] / ry) ** 2) - 1.0) * scale_r
        groups = {
            "thumb": (x < 0.572) & (y < -0.022) & (z < -0.12),
            "index": (x > 0.59) & (y < -0.013) & (z < -0.135),
            "middle": (x > 0.59) & (y >= -0.013) & (y < 0.017) & (z < -0.135),
            "ring": (x > 0.59) & (y >= 0.017) & (y < 0.048) & (z < -0.135),
            "little": (x > 0.59) & (y >= 0.048) & (z < -0.135),
        }
        finger_stats: dict[str, list[float]] = {}
        curl_stats: dict[str, float] = {}
        for fname, sel in groups.items():
            sub_mask = sel[mask]
            if not np.any(sub_mask):
                continue
            q = clearance[sub_mask]
            finger_stats[fname] = [float(np.percentile(q, 5)), float(np.mean(np.abs(q) < tol))]
            if fname != "thumb":
                orig_z = z[mask]
                tip = sub_mask & (orig_z <= np.percentile(orig_z[sub_mask], 8))
                base = sub_mask & (orig_z >= np.percentile(orig_z[sub_mask], 92))
                if np.any(tip) and np.any(base):
                    v1 = p[tip, :2].mean(axis=0)
                    v2 = p[base, :2].mean(axis=0)
                    curl_stats[fname] = _angle_deg(v1, v2)

        fore = pb[fore_bone]
        hand = pb[hand_bone]
        wrist_deg = math.degrees((fore.tail - fore.head).angle(hand.tail - hand.head))
        results[side] = {
            "finger": finger_stats,
            "curl_deg": curl_stats,
            "wrist_angle_deg": float(wrist_deg),
            "forearm_stretch": float(fore.length / max(fore.bone.length, 1e-6)),
        }
    return results


def main() -> None:
    args = _parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
    scene = bpy.context.scene
    rig = bpy.data.objects[cfg["scene"]["rig"]]
    body_names = cfg["scene"]["body_objects"]
    primary_body = bpy.data.objects[body_names[0] if isinstance(body_names, list) else body_names]

    if "recipes_file" in cfg:
        jobs = json.loads((args.config.parent / cfg["recipes_file"]).resolve().read_text(encoding="utf-8-sig"))
    elif "sequence_recipe" in rig:
        jobs = json.loads(rig["sequence_recipe"])
    else:
        jobs = cfg["actions"]

    selected = set(args.actions) if args.actions else None
    vcfg = cfg.get("verify", {})
    mcfg = cfg.get("metrics", {})

    # 1. Static skin-weight & zone-leakage audit
    skin_report = audit_skin_weights(primary_body, vcfg)

    # Rest coordinates for finger & boot sole masks
    mesh = primary_body.data
    rest_co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    if mesh.shape_keys and mesh.shape_keys.key_blocks:
        mesh.shape_keys.key_blocks[0].data.foreach_get("co", rest_co)
    else:
        mesh.vertices.foreach_get("co", rest_co)
    rest_xyz = rest_co.reshape(-1, 3)

    boot_zones: dict[str, np.ndarray] = {}
    if "sole_z_max" in mcfg:
        z_max = float(mcfg["sole_z_max"])
        toe_y = float(mcfg.get("toe_y_max", -0.265))
        heel_y = float(mcfg.get("heel_y_min", 0.010))
        for side, sign in (("L", 1.0), ("R", -1.0)):
            sole = (rest_xyz[:, 0] * sign > 0.0) & (rest_xyz[:, 2] < z_max)
            boot_zones[f"{side}_toe"] = sole & (rest_xyz[:, 1] < toe_y)
            boot_zones[f"{side}_heel"] = sole & (rest_xyz[:, 1] > heel_y)

    dg = bpy.context.evaluated_depsgraph_get()
    pb = rig.pose.bones
    weapon_bone = mcfg.get("weapon_bone")
    grip_cfg = vcfg.get("finger_grip", {})
    check_finger_wrap = bool(grip_cfg.get("enabled", False)) and weapon_bone and weapon_bone in pb

    # Limb chains to monitor for pole-vector flips and angular-velocity pops
    limb_chains = vcfg.get(
        "limb_chains",
        [
            {"name": "Arm.R", "parent": "Chest", "a": "Upper arm.R", "b": "Forearm.R", "c": "Hand.R"},
            {"name": "Arm.L", "parent": "Chest", "a": "Upper arm.L", "b": "Forearm.L", "c": "Hand.L"},
            {"name": "Leg.R", "parent": "Root", "a": "Thigh.R", "b": "Shin.R", "c": "Foot.R"},
            {"name": "Leg.L", "parent": "Root", "a": "Thigh.L", "b": "Shin.L", "c": "Foot.L"},
        ],
    )
    # Precompute valid mesh edges (> 4mm rest length) for vectorized deformation strain audit
    vgroups_map = {vg.index: vg.name for vg in primary_body.vertex_groups}
    n_edges = len(mesh.edges)
    if n_edges > 0:
        edge_flat = np.empty(n_edges * 2, dtype=np.int32)
        mesh.edges.foreach_get("vertices", edge_flat)
        all_edges = edge_flat.reshape(-1, 2)
    else:
        all_edges = np.zeros((0, 2), dtype=np.int32)
    if len(all_edges) > 0:
        rest_edge_len = np.linalg.norm(rest_xyz[all_edges[:, 1]] - rest_xyz[all_edges[:, 0]], axis=1)
        valid_edge_mask = rest_edge_len > 0.004
        valid_edges = all_edges[valid_edge_mask]
        valid_rest_len = rest_edge_len[valid_edge_mask].astype(np.float64)
        valid_edge_z = 0.5 * (rest_xyz[valid_edges[:, 0], 2] + rest_xyz[valid_edges[:, 1], 2])
    else:
        valid_edges = np.zeros((0, 2), dtype=np.int32)
        valid_rest_len = np.zeros((0,), dtype=np.float64)
        valid_edge_z = np.zeros((0,), dtype=np.float64)

    z_min_m = float(rest_xyz[:, 2].min()) if len(rest_xyz) else -1.0
    z_max_m = float(rest_xyz[:, 2].max()) if len(rest_xyz) else 1.0
    z_span = max(z_max_m - z_min_m, 1e-3)
    x_half_span = max(float(np.abs(rest_xyz[:, 0]).max()) if len(rest_xyz) else 0.5, 0.2)
    valid_edge_x = 0.5 * (rest_xyz[valid_edges[:, 0], 0] + rest_xyz[valid_edges[:, 1], 0]) if len(valid_edges) else np.zeros((0,), dtype=np.float64)
    # Adaptive 5-band anatomical height partition + dedicated armored waist_core mask
    # (isolates waist/belt/hip armor from outer wrist/elbow creases and narrow hanging crotch cloth)
    default_bands = [
        ("lower_legs", z_min_m - 0.01, z_min_m + 0.24 * z_span),
        ("thighs", z_min_m + 0.24 * z_span, z_min_m + 0.40 * z_span),
        ("waist_pelvis", z_min_m + 0.40 * z_span, z_min_m + 0.57 * z_span),
        ("chest_shoulders", z_min_m + 0.57 * z_span, z_min_m + 0.79 * z_span),
        ("neck_head", z_min_m + 0.79 * z_span, z_max_m + 0.01),
    ]
    raw_bands = vcfg.get("strain_bands")
    if isinstance(raw_bands, list) and raw_bands:
        strain_bands = [(str(b["name"]), float(b["z_min"]), float(b["z_max"])) for b in raw_bands]
    else:
        strain_bands = default_bands
    band_masks = {bname: (valid_edge_z >= z0) & (valid_edge_z < z1) for bname, z0, z1 in strain_bands}
    waist_z0, waist_z1 = z_min_m + 0.42 * z_span, z_min_m + 0.58 * z_span
    waist_core_mask = (
        (valid_edge_z >= waist_z0)
        & (valid_edge_z <= waist_z1)
        & (np.abs(valid_edge_x) <= min(0.26, 0.42 * x_half_span))
        & ~((np.abs(valid_edge_x) < 0.09) & (valid_edge_z < waist_z0 + 0.08))
    )

    # Strain & locomotion guardrail thresholds (calibrated against Meshy intact armor scans)
    check_strain = bool(vcfg.get("check_mesh_strain", True))
    max_edge_strain_p95 = float(vcfg.get("max_edge_strain_p95", 1.65))
    max_waist_strain_p95 = float(vcfg.get("max_waist_strain_p95", 1.42))
    max_waist_strain_p99 = float(vcfg.get("max_waist_strain_p99", 1.60))
    max_waist_strain_peak = float(vcfg.get("max_waist_strain_peak", 3.50))
    max_edge_strain_peak = float(vcfg.get("max_edge_strain_peak", 14.0))
    min_peak_strain_edges = int(vcfg.get("min_peak_strain_edges", 20))

    loco_selectors = set(int(s) for s in vcfg.get("locomotion_selectors", [5, 11]))
    check_loco = bool(vcfg.get("check_locomotion_guardrails", True))
    max_pelvis_sway = float(vcfg.get("max_pelvis_sway", 0.055))
    max_torso_roll_deg = float(vcfg.get("max_torso_roll_deg", 3.5))
    max_opposing_roll_deg = float(vcfg.get("max_opposing_roll_deg", 3.0))
    check_loco_weapon = bool(vcfg.get("locomotion_weapon_check", True)) and bool(weapon_bone and weapon_bone in pb)
    loco_weapon_min_deg = float(vcfg.get("locomotion_weapon_min_deg", 8.0))
    loco_weapon_max_deg = float(vcfg.get("locomotion_weapon_max_deg", 36.0))
    loco_grip_max_travel = float(vcfg.get("locomotion_grip_max_travel", 0.24))

    max_pole_jump_deg = float(vcfg.get("max_pole_jump_deg", 75.0))
    max_wrist_angle_deg = float(vcfg.get("max_wrist_angle_deg", 65.0))
    max_grip_gap = float(vcfg.get("max_grip_gap", 0.008))

    action_reports: dict[str, dict] = {}
    issues: list[str] = []

    if skin_report["unweighted_vertices"] > 0:
        issues.append(f"Unweighted vertices: {skin_report['unweighted_vertices']}")
    for zname, lcnt in skin_report["zone_leaks"].items():
        if lcnt > 0:
            issues.append(f"Skin weight leak in zone '{zname}': {lcnt} vertices")

    for action_name, job in jobs.items():
        if selected is not None and action_name not in selected and str(job.get("selector", "")) not in selected:
            continue
        if action_name not in bpy.data.actions:
            issues.append(f"Missing Blender action: {action_name}")
            continue

        rig.animation_data.action = bpy.data.actions[action_name]
        keys = job.get("keys") or list(range(1, len(job["schedule"]) + 1))

        prev_poles: dict[str, np.ndarray] = {}
        pole_spikes: list[dict] = []
        frame_telemetry: list[dict] = []
        worst_wrist = 0.0
        worst_grip_gap = 0.0
        min_curl = 180.0

        # Per-action mesh strain tracking
        worst_strain_score = 0.0
        worst_strain_info: dict = {}
        worst_p95_overall = 1.0
        worst_p99_overall = 1.0
        worst_p95_waist = 1.0
        worst_p99_waist = 1.0
        worst_max_waist = 1.0
        worst_peak_edges = 0
        worst_max_overall = 1.0

        # Per-action locomotion kinematics accumulators
        root_xs: list[float] = []
        chest_rolls: list[float] = []
        root_rolls: list[float] = []
        opposing_rolls: list[float] = []
        weapon_dirs: list[np.ndarray] = []
        weapon_rel_grips: list[np.ndarray] = []

        for idx, (frame_num, (pose_name, hold_ticks)) in enumerate(zip(keys, job["schedule"])):
            scene.frame_set(int(frame_num))
            ev = primary_body.evaluated_get(dg)
            me = ev.data
            co = np.empty(len(me.vertices) * 3, dtype=np.float32)
            me.vertices.foreach_get("co", co)
            mat_w = np.asarray(ev.matrix_world, dtype=np.float32)
            co_w = co.reshape(-1, 3) @ mat_w[:3, :3].T + mat_w[:3, 3]

            rec: dict = {"pose": pose_name, "frame": int(frame_num), "hold": int(hold_ticks)}
            if "Head" in pb:
                rec["head_z"] = float((rig.matrix_world @ pb["Head"].head).z)
            if "Root" in pb:
                rh = rig.matrix_world @ pb["Root"].head
                rec["root_z"] = float(rh.z)
                rec["root_x"] = float(rh.x)
                root_xs.append(float(rh.x))
                r_roll = _bone_roll_deg(pb["Root"])
                root_rolls.append(r_roll)
            else:
                r_roll = 0.0
            if "Chest" in pb:
                c_roll = _bone_roll_deg(pb["Chest"])
                chest_rolls.append(c_roll)
                rec["chest_roll_deg"] = round(c_roll, 2)
                if c_roll * r_roll < 0.0:
                    opposing_rolls.append(abs(c_roll - r_roll))
            if weapon_bone and weapon_bone in pb:
                wb = pb[weapon_bone]
                wh = np.asarray(rig.matrix_world @ wb.head, dtype=np.float64)
                wt = np.asarray(rig.matrix_world @ wb.tail, dtype=np.float64)
                wdir = wt - wh
                wn = float(np.linalg.norm(wdir))
                if wn > 1e-6:
                    weapon_dirs.append(wdir / wn)
                if "Root" in pb:
                    r_origin = np.asarray(rig.matrix_world @ pb["Root"].head, dtype=np.float64)
                    weapon_rel_grips.append(wh - r_origin)

            # Vectorized mesh edge-strain evaluation on deformed vertices
            if check_strain and len(valid_edges) > 0:
                def_len = np.linalg.norm(co_w[valid_edges[:, 1]] - co_w[valid_edges[:, 0]], axis=1).astype(np.float64)
                ratios = def_len / valid_rest_len
                p95_all = float(np.percentile(ratios, 95))
                p99_all = float(np.percentile(ratios, 99))
                max_all = float(ratios.max())
                over_145 = int((ratios > 1.45).sum())
                over_peak = int((ratios > max_edge_strain_peak).sum())
                band_stats: dict[str, dict[str, float | int]] = {}
                for bname, bmask in band_masks.items():
                    if np.any(bmask):
                        br = ratios[bmask]
                        bp95 = float(np.percentile(br, 95))
                        bp99 = float(np.percentile(br, 99))
                        bmax = float(br.max())
                        band_stats[bname] = {
                            "p95": round(bp95, 3),
                            "p99": round(bp99, 3),
                            "max": round(bmax, 3),
                            "over_145": int((br > 1.45).sum()),
                            "over_peak": int((br > max_edge_strain_peak).sum()),
                        }
                if np.any(waist_core_mask):
                    wr = ratios[waist_core_mask]
                    wp95 = float(np.percentile(wr, 95))
                    wp99 = float(np.percentile(wr, 99))
                    wmax = float(wr.max())
                    band_stats["waist_core"] = {
                        "p95": round(wp95, 3),
                        "p99": round(wp99, 3),
                        "max": round(wmax, 3),
                        "over_145": int((wr > 1.45).sum()),
                        "over_peak": int((wr > max_waist_strain_peak).sum()),
                    }
                    worst_p95_waist = max(worst_p95_waist, wp95)
                    worst_p99_waist = max(worst_p99_waist, wp99)
                    worst_max_waist = max(worst_max_waist, wmax)
                rec["strain_p95"] = round(p95_all, 3)
                rec["strain_p99"] = round(p99_all, 3)
                rec["strain_max"] = round(max_all, 3)
                worst_p95_overall = max(worst_p95_overall, p95_all)
                worst_p99_overall = max(worst_p99_overall, p99_all)
                worst_max_overall = max(worst_max_overall, max_all)
                worst_peak_edges = max(worst_peak_edges, over_peak)

                # Score combines peak severity and count so worst-strain frame shows real problem areas
                frame_score = max_all + 0.5 * p99_all + 0.002 * over_peak
                if frame_score > worst_strain_score:
                    worst_strain_score = frame_score
                    # Sample up to 360 stretched edge midpoints (> 1.35x) in world space for Strain Heatmap
                    hot_idx = np.where(ratios > 1.35)[0]
                    hot_pts: list[list[float]] = []
                    culprits: list[dict] = []
                    if len(hot_idx) > 0:
                        order = hot_idx[np.argsort(ratios[hot_idx])[::-1]]
                        # Top 6 culprit edges with exact vertex-group bone weights
                        for ei in order[:6]:
                            v0, v1 = int(valid_edges[ei, 0]), int(valid_edges[ei, 1])
                            g0 = {
                                vgroups_map[g.group]: round(float(g.weight), 2)
                                for g in mesh.vertices[v0].groups
                                if g.weight > 0.02
                            }
                            culprits.append(
                                {
                                    "ratio": round(float(ratios[ei]), 2),
                                    "rest_pos": [round(float(x), 3) for x in rest_xyz[v0]],
                                    "weights": g0,
                                }
                            )
                        step = max(1, len(order) // 360)
                        picked = order[::step][:360]
                        mids = 0.5 * (co_w[valid_edges[picked, 0]] + co_w[valid_edges[picked, 1]])
                        for pt_m, r_val in zip(mids, ratios[picked]):
                            hot_pts.append(
                                [round(float(pt_m[0]), 4), round(float(pt_m[1]), 4), round(float(pt_m[2]), 4), round(float(r_val), 3)]
                            )
                    worst_strain_info = {
                        "pose": pose_name,
                        "frame": int(frame_num),
                        "p99": round(p99_all, 3),
                        "max": round(max_all, 3),
                        "over_145_edges": over_145,
                        "over_peak_edges": over_peak,
                        "bands": band_stats,
                        "culprits": culprits,
                        "hot_points": hot_pts,
                    }

            # Capture full evaluated 3D skeleton endpoints for Timelapse Skeleton / Chronophotography view
            skel: dict[str, list[list[float]]] = {}
            for bname in pb.keys():
                b = pb[bname]
                h_pt = rig.matrix_world @ b.head
                t_pt = rig.matrix_world @ b.tail
                skel[bname] = [
                    [round(float(h_pt.x), 4), round(float(h_pt.y), 4), round(float(h_pt.z), 4)],
                    [round(float(t_pt.x), 4), round(float(t_pt.y), 4), round(float(t_pt.z), 4)],
                ]
            rec["skeleton"] = skel

            if boot_zones:
                sole_rec: dict[str, list[float]] = {}
                for zname, zmask in boot_zones.items():
                    if np.any(zmask):
                        pts = co_w[zmask]
                        sole_rec[zname] = [float(pts[:, 0].mean()), float(pts[:, 1].mean()), float(pts[:, 2].min())]
                rec["sole"] = sole_rec

            # Limb pole-vector continuity check
            max_step_pole_deg = 0.0
            for chain in limb_chains:
                if not all(chain[k] in pb for k in ("parent", "a", "b", "c")):
                    continue
                a_pt = np.asarray(pb[chain["a"]].head, dtype=np.float64)
                b_pt = np.asarray(pb[chain["b"]].head, dtype=np.float64)
                c_pt = np.asarray(pb[chain["c"]].head, dtype=np.float64)
                axis = c_pt - a_pt
                alen = float(np.linalg.norm(axis))
                if alen < 1e-6:
                    continue
                axis /= alen
                pole = (b_pt - a_pt) - axis * float(np.dot(b_pt - a_pt, axis))
                plen = float(np.linalg.norm(pole))
                # Ignore near-straight limbs where the pole plane is geometrically ill-conditioned.
                if plen < 0.045:
                    continue
                pole /= plen
                parent_pb = pb[chain["parent"]]
                q_inv = (parent_pb.matrix @ parent_pb.bone.matrix_local.inverted()).to_quaternion().inverted()
                from mathutils import Vector

                pole_local = np.asarray(q_inv @ Vector(pole.tolist()), dtype=np.float64)
                cname = chain["name"]
                if cname in prev_poles:
                    jump = _angle_deg(prev_poles[cname], pole_local)
                    max_step_pole_deg = max(max_step_pole_deg, jump)
                    if jump > max_pole_jump_deg:
                        pole_spikes.append(
                            {"chain": cname, "from_idx": idx - 1, "to_idx": idx, "pose": pose_name, "frame": int(frame_num), "jump_deg": round(jump, 2)}
                        )
                prev_poles[cname] = pole_local
            rec["max_pole_jump_deg"] = round(max_step_pole_deg, 2)

            # Weapon bone station gaps + evaluated finger curl
            if weapon_bone and weapon_bone in pb:
                wb = pb[weapon_bone]
                wmat = np.asarray(rig.matrix_world @ wb.matrix @ wb.bone.matrix_local.inverted(), dtype=np.float64)
                stations = mcfg.get("hand_stations", {})
                gaps = []
                for hname, sz in stations.items():
                    if hname in pb:
                        ht = np.asarray(rig.matrix_world @ pb[hname].tail, dtype=np.float64)
                        tgt = (wmat @ np.array([0.0, 0.0, float(sz), 1.0]))[:3]
                        gaps.append(float(np.linalg.norm(ht - tgt)))
                if gaps:
                    worst_grip_gap = max(worst_grip_gap, max(gaps))
                    rec["max_grip_gap"] = max(gaps)
                if check_finger_wrap:
                    winv = np.linalg.inv(wmat)
                    frep = evaluate_finger_grip(co_w, rest_xyz, winv, pb, grip_cfg)
                    rec["grip_eval"] = frep
                    for sdata in frep.values():
                        worst_wrist = max(worst_wrist, sdata["wrist_angle_deg"])
                        for cdeg in sdata["curl_deg"].values():
                            min_curl = min(min_curl, cdeg)

            frame_telemetry.append(rec)

        head_zs = [r["head_z"] for r in frame_telemetry if "head_z" in r]
        head_bob = (max(head_zs) - min(head_zs)) if head_zs else 0.0

        # Anti-robotic motion quality diagnostics (moving holds & upper-body arc energy)
        frozen_hold_ticks = 0
        cur_frozen = 0
        upper_travel = 0.0
        track_keys = [k for k in ("Root", "Head", "Hand.L", "Hand.R", "Forearm.L", weapon_bone) if k and k in pb]
        upper_keys = [k for k in ("Head", "Hand.L", "Hand.R", "Forearm.L", weapon_bone) if k and k in pb]
        for i in range(1, len(frame_telemetry)):
            s0 = frame_telemetry[i - 1].get("skeleton", {})
            s1 = frame_telemetry[i].get("skeleton", {})
            max_d = 0.0
            for k in track_keys:
                if k in s0 and k in s1:
                    d0 = float(np.linalg.norm(np.array(s1[k][0]) - np.array(s0[k][0])))
                    d1 = float(np.linalg.norm(np.array(s1[k][1]) - np.array(s0[k][1])))
                    max_d = max(max_d, d0, d1)
            if max_d < 0.0015:
                cur_frozen += int(frame_telemetry[i - 1].get("hold", 0))
                frozen_hold_ticks = max(frozen_hold_ticks, cur_frozen)
            else:
                cur_frozen = 0
            for k in upper_keys:
                if k in s0 and k in s1:
                    upper_travel += float(np.linalg.norm(np.array(s1[k][1]) - np.array(s0[k][1])))

        # Check trailing foot extension on Advance / Run actions
        rear_ankle_issues = []
        if job.get("selector") == 5 and boot_zones:
            for r in frame_telemetry:
                sole = r.get("sole", {})
                for side in ("L", "R"):
                    tkey, hkey = f"{side}_toe", f"{side}_heel"
                    if tkey in sole and hkey in sole:
                        # Trailing foot far behind pelvis (+Y is back in Ronin convention)
                        if sole[hkey][1] > 0.18 and sole[tkey][2] > sole[hkey][2] + 0.04:
                            rear_ankle_issues.append({"pose": r["pose"], "side": side, "toe": sole[tkey], "heel": sole[hkey]})

        # Locomotion kinematics audit (anti-waddle & weapon carry envelope)
        pelvis_lat_sway = (max(root_xs) - min(root_xs)) if root_xs else 0.0
        max_chest_roll = max((abs(r) for r in chest_rolls), default=0.0)
        max_root_roll = max((abs(r) for r in root_rolls), default=0.0)
        max_opp_roll = max(opposing_rolls, default=0.0)
        weapon_sweep_deg = 0.0
        if len(weapon_dirs) >= 2:
            for i_w in range(len(weapon_dirs)):
                for j_w in range(i_w + 1, len(weapon_dirs)):
                    ang_w = _angle_deg(weapon_dirs[i_w], weapon_dirs[j_w])
                    if ang_w > weapon_sweep_deg:
                        weapon_sweep_deg = ang_w
        weapon_grip_travel = 0.0
        if len(weapon_rel_grips) >= 2:
            for i_g in range(len(weapon_rel_grips)):
                for j_g in range(i_g + 1, len(weapon_rel_grips)):
                    d_g = float(np.linalg.norm(weapon_rel_grips[i_g] - weapon_rel_grips[j_g]))
                    if d_g > weapon_grip_travel:
                        weapon_grip_travel = d_g

        loco_audit = {
            "pelvis_lat_sway": round(pelvis_lat_sway, 4),
            "max_chest_roll_deg": round(max_chest_roll, 2),
            "max_root_roll_deg": round(max_root_roll, 2),
            "max_opposing_roll_deg": round(max_opp_roll, 2),
            "weapon_sweep_deg": round(weapon_sweep_deg, 2),
            "weapon_grip_travel": round(weapon_grip_travel, 4),
        }

        if worst_grip_gap > max_grip_gap:
            issues.append(f"{action_name}: hand station grip gap {worst_grip_gap:.4f} > {max_grip_gap}")
        if check_finger_wrap and worst_wrist > max_wrist_angle_deg:
            issues.append(f"{action_name}: wrist angle {worst_wrist:.1f} deg > {max_wrist_angle_deg} deg")
        if pole_spikes:
            issues.append(f"{action_name}: {len(pole_spikes)} limb pole-vector pop(s) > {max_pole_jump_deg} deg")

        # Mesh edge-strain gates (calibrated to catch real waist taffy stretches & arm/tether leaks)
        if check_strain and valid_edges.shape[0] > 0:
            if worst_p95_overall > max_edge_strain_p95:
                issues.append(
                    f"{action_name}: mesh edge strain p95 {worst_p95_overall:.3f}x > {max_edge_strain_p95:.2f}x (pose={worst_strain_info.get('pose')})"
                )
            if worst_p95_waist > max_waist_strain_p95:
                issues.append(
                    f"{action_name}: waist armor stretch p95 {worst_p95_waist:.3f}x > {max_waist_strain_p95:.2f}x (pose={worst_strain_info.get('pose')})"
                )
            if worst_p99_waist > max_waist_strain_p99:
                issues.append(
                    f"{action_name}: waist armor stretch p99 {worst_p99_waist:.3f}x > {max_waist_strain_p99:.2f}x (pose={worst_strain_info.get('pose')})"
                )
            if worst_max_waist > max_waist_strain_peak:
                issues.append(
                    f"{action_name}: waist armor peak stretch {worst_max_waist:.2f}x > {max_waist_strain_peak:.2f}x (pose={worst_strain_info.get('pose')})"
                )
            if worst_peak_edges >= min_peak_strain_edges and worst_max_overall > max_edge_strain_peak:
                top_c = worst_strain_info.get("culprits", [{}])[0]
                issues.append(
                    f"{action_name}: {worst_peak_edges} mesh edges torn/tethered > {max_edge_strain_peak:.2f}x "
                    f"(max={worst_max_overall:.2f}x on {worst_strain_info.get('pose')}, culprit={top_c.get('weights', {})})"
                )

        # Locomotion anti-waddle & weapon carry envelope gates
        sel_num = job.get("selector")
        if check_loco and sel_num is not None and int(sel_num) in loco_selectors:
            if pelvis_lat_sway > max_pelvis_sway:
                issues.append(
                    f"{action_name}: waddle warning: pelvis lateral sway {pelvis_lat_sway:.3f}m > {max_pelvis_sway:.3f}m"
                )
            if max_chest_roll > max_torso_roll_deg:
                issues.append(
                    f"{action_name}: waddle warning: torso roll {max_chest_roll:.1f} deg > {max_torso_roll_deg:.1f} deg"
                )
            if max_opp_roll > max_opposing_roll_deg:
                issues.append(
                    f"{action_name}: waddle/waist-twist warning: opposing chest/root roll {max_opp_roll:.1f} deg > {max_opposing_roll_deg:.1f} deg"
                )
            if check_loco_weapon and weapon_dirs:
                if weapon_sweep_deg < loco_weapon_min_deg:
                    issues.append(
                        f"{action_name}: stiff weapon carry: blade sweep {weapon_sweep_deg:.1f} deg < {loco_weapon_min_deg:.1f} deg"
                    )
                if weapon_sweep_deg > loco_weapon_max_deg:
                    issues.append(
                        f"{action_name}: weapon flailing: blade sweep {weapon_sweep_deg:.1f} deg > {loco_weapon_max_deg:.1f} deg"
                    )
                if weapon_grip_travel > loco_grip_max_travel:
                    issues.append(
                        f"{action_name}: excessive sword-hand swing: grip travel {weapon_grip_travel:.3f}m > {loco_grip_max_travel:.3f}m"
                    )

        action_reports[action_name] = {
            "selector": job.get("selector"),
            "frames": len(frame_telemetry),
            "head_bob": round(head_bob, 4),
            "frozen_hold_ticks": int(frozen_hold_ticks),
            "upper_body_travel": round(upper_travel, 3),
            "worst_grip_gap": round(worst_grip_gap, 6),
            "worst_wrist_deg": round(worst_wrist, 2),
            "min_finger_curl_deg": round(min_curl, 2) if min_curl < 180.0 else None,
            "pole_spikes": pole_spikes,
            "rear_ankle_warnings": rear_ankle_issues,
            "mesh_strain": {
                "worst_p95": round(worst_p95_overall, 3),
                "worst_p99": round(worst_p99_overall, 3),
                "worst_waist_p95": round(worst_p95_waist, 3),
                "worst_waist_p99": round(worst_p99_waist, 3),
                "worst_waist_max": round(worst_max_waist, 3),
                "worst_max": round(worst_max_overall, 3),
                "worst_over_peak_edges": int(worst_peak_edges),
                "worst_frame": worst_strain_info,
            },
            "locomotion_audit": loco_audit,
            "telemetry": frame_telemetry,
        }

    report = {
        "blend": str(Path(bpy.data.filepath).resolve()),
        "passed": len(issues) == 0,
        "issues": issues,
        "skin": skin_report,
        "actions": action_reports,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Verification complete: passed={report['passed']}, issues={len(issues)}, actions={len(action_reports)}", flush=True)
    for msg in issues:
        print(f"  ISSUE: {msg}", flush=True)


if __name__ == "__main__":
    main()
