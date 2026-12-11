"""Headless Meshy AI mesh preparation, analytical smooth-ramp skinning, and joint-limit helpers.

Preferred skinning path (proven on Ronin and Crone):
  1. Keep the mesh watertight and intact (never delete faces across seams).
  2. Compute smooth analytical cubic-Hermite weight fields (`smooth_ramp`, `segment_distance`)
     and assign them directly with `assign_analytical_weights_in_blender`.
  3. Apply uniform rigid plate locks (`lock_rigid_plate_weights_in_blender`) on helmets,
     cuirasses, hip plates, and shields so engraved details stay parallel without distortion.

Legacy cage transfer (`sanitize_meshy_mesh_in_blender` + `transfer_weights_from_cage_in_blender`)
remains available only as a fallback when analytical segmentation is impractical.
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np


def smooth_ramp(a: float, b: float, values: np.ndarray) -> np.ndarray:
    """Cubic Hermite smoothstep mapping `a -> 0` and `b -> 1` (works for a < b or a > b)."""
    arr = np.asarray(values, dtype=np.float64)
    denom = float(b - a)
    if abs(denom) < 1e-12:
        return (arr >= b).astype(np.float64)
    t = np.clip((arr - float(a)) / denom, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def segment_distance(points: np.ndarray, seg_a: Iterable[float], seg_b: Iterable[float]) -> np.ndarray:
    """Vectorized Euclidean distance from `(N, 3)` points to 3D line segment `[seg_a, seg_b]`."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    a = np.asarray(seg_a, dtype=np.float64).reshape(3)
    d = np.asarray(seg_b, dtype=np.float64).reshape(3) - a
    dd = float(np.dot(d, d))
    if dd < 1e-12:
        return np.linalg.norm(pts - a, axis=1)
    t = np.clip(((pts - a) @ d) / dd, 0.0, 1.0)
    return np.linalg.norm(pts - a - t[:, None] * d[None, :], axis=1)


def normalize_weight_map(
    weights: dict[str, np.ndarray],
    max_influences: int = 4,
    fallback_bone: str = "Root",
) -> dict[str, np.ndarray]:
    """Normalize a dictionary of per-bone weight arrays to sum=1.0 with <= `max_influences`."""
    names = list(weights.keys())
    if not names:
        return {}
    n_verts = len(weights[names[0]])
    mat = np.stack([np.clip(np.asarray(weights[n], dtype=np.float64), 0.0, 1.0) for n in names], axis=1)

    if max_influences < len(names):
        order = np.argsort(mat, axis=1)
        drop_cols = order[:, : len(names) - max_influences]
        rows = np.arange(n_verts)[:, None]
        mat[rows, drop_cols] = 0.0

    totals = mat.sum(axis=1)
    zero_mask = totals < 1e-6
    if np.any(zero_mask):
        fb_idx = names.index(fallback_bone) if fallback_bone in names else 0
        mat[zero_mask, fb_idx] = 1.0
        totals = mat.sum(axis=1)

    mat /= totals[:, None]
    return {name: mat[:, i] for i, name in enumerate(names)}


def assign_analytical_weights_in_blender(
    mesh_obj,
    weights: dict[str, np.ndarray],
    quant_steps: int = 100,
    max_influences: int = 4,
    fallback_bone: str = "Root",
) -> None:
    """Assign clean quantized analytical weight fields directly onto a Blender mesh object."""
    normed = normalize_weight_map(weights, max_influences=max_influences, fallback_bone=fallback_bone)
    mesh_obj.vertex_groups.clear()
    for name, arr in normed.items():
        group = mesh_obj.vertex_groups.new(name=name)
        q = np.rint(arr * float(quant_steps)).astype(np.int32)
        for val in np.unique(q):
            if int(val) > 0:
                group.add(np.flatnonzero(q == val).tolist(), float(val) / float(quant_steps), "REPLACE")


def lock_rigid_plate_weights_in_blender(
    mesh_obj,
    vertex_indices: Iterable[int],
    bone_weights: dict[str, float],
) -> None:
    """Assign uniform rigid weights across a plate (helmet, cuirass, hip tasset, shield)."""
    ids = [int(i) for i in vertex_indices]
    if not ids:
        return
    for vg in mesh_obj.vertex_groups:
        vg.remove(ids)
    total = sum(max(0.0, float(w)) for w in bone_weights.values())
    if total <= 1e-8:
        return
    for bname, w in bone_weights.items():
        if float(w) <= 0.0:
            continue
        vg = mesh_obj.vertex_groups.get(bname) or mesh_obj.vertex_groups.new(name=bname)
        vg.add(ids, float(w) / total, "REPLACE")


def sanitize_meshy_mesh_in_blender(
    mesh_obj,
    merge_distance: float = 0.0005,
    decimate_cage_ratio: float | None = None,
):
    """Merge duplicate vertices on a Meshy mesh and optionally build a clean binding cage."""
    import bmesh
    import bpy

    bpy.context.view_layer.objects.active = mesh_obj
    bm = bmesh.new()
    bm.from_mesh(mesh_obj.data)
    before = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge_distance)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh_obj.data)
    bm.free()
    mesh_obj.data.update()
    after = len(mesh_obj.data.vertices)
    print(f"Sanitized '{mesh_obj.name}': {before} -> {after} vertices", flush=True)

    if decimate_cage_ratio is None:
        return None

    cage = mesh_obj.copy()
    cage.data = mesh_obj.data.copy()
    cage.name = f"{mesh_obj.name}_BindCage"
    bpy.context.scene.collection.objects.link(cage)
    mod = cage.modifiers.new("Decimate", "DECIMATE")
    mod.ratio = float(decimate_cage_ratio)
    bpy.context.view_layer.objects.active = cage
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return cage


def transfer_weights_from_cage_in_blender(cage_obj, target_obj) -> None:
    """Transfer clean skin weights from a decimated bind cage back to the full mesh."""
    import bpy

    mod = target_obj.modifiers.new("TransferWeights", "DATA_TRANSFER")
    mod.object = cage_obj
    mod.use_vert_data = True
    mod.data_types_verts = {"VGROUP_WEIGHTS"}
    mod.vert_mapping = "POLYINTERP_NEAREST"
    bpy.context.view_layer.objects.active = target_obj
    bpy.ops.object.datalayout_transfer(modifier=mod.name)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)


def zero_forbidden_zone_weights_in_blender(
    mesh_obj,
    bbox_min: tuple[float, float, float],
    bbox_max: tuple[float, float, float],
    forbidden_bones: list[str],
    fallback_bone: str = "Root",
) -> int:
    """Clamp away unintended bone leakage (such as arm weights on hip tassets or helmets)."""
    import bpy

    vgroups = {vg.name: vg for vg in mesh_obj.vertex_groups}
    bad_groups = [vgroups[n] for n in forbidden_bones if n in vgroups]
    fallback = vgroups.get(fallback_bone)
    if not bad_groups:
        return 0

    cleaned = 0
    for vert in mesh_obj.data.vertices:
        co = vert.co
        if (
            bbox_min[0] <= co.x <= bbox_max[0]
            and bbox_min[1] <= co.y <= bbox_max[1]
            and bbox_min[2] <= co.z <= bbox_max[2]
        ):
            removed = 0.0
            for g in bad_groups:
                try:
                    w = g.weight(vert.index)
                except RuntimeError:
                    continue
                if w > 0.0:
                    g.remove([vert.index])
                    removed += w
            if removed > 0.0:
                if fallback is not None:
                    fallback.add([vert.index], removed, "ADD")
                cleaned += 1

    if cleaned:
        bpy.context.view_layer.objects.active = mesh_obj
        bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
    return cleaned


def apply_anatomical_rotation_limits_in_blender(rig_obj, limits: dict[str, dict[str, tuple[float, float]]] | None = None) -> None:
    """Add Blender LIMIT_ROTATION constraints so elbows, wrists, knees, and ankles stay anatomical."""
    default_limits = {
        "Forearm.L": {"x": (-5.0, 140.0), "y": (-20.0, 20.0), "z": (-15.0, 15.0)},
        "Forearm.R": {"x": (-5.0, 140.0), "y": (-20.0, 20.0), "z": (-15.0, 15.0)},
        "Hand.L": {"x": (-45.0, 45.0), "y": (-25.0, 25.0), "z": (-30.0, 30.0)},
        "Hand.R": {"x": (-45.0, 45.0), "y": (-25.0, 25.0), "z": (-30.0, 30.0)},
        "Shin.L": {"x": (0.0, 145.0), "y": (-10.0, 10.0), "z": (-10.0, 10.0)},
        "Shin.R": {"x": (0.0, 145.0), "y": (-10.0, 10.0), "z": (-10.0, 10.0)},
        "Foot.L": {"x": (-35.0, 65.0), "y": (-20.0, 20.0), "z": (-25.0, 25.0)},
        "Foot.R": {"x": (-35.0, 65.0), "y": (-20.0, 20.0), "z": (-25.0, 25.0)},
    }
    spec = limits or default_limits
    for bname, axes in spec.items():
        if bname not in rig_obj.pose.bones:
            continue
        pb = rig_obj.pose.bones[bname]
        con = next((c for c in pb.constraints if c.type == "LIMIT_ROTATION" and c.name == "OB64_AnatomicalLimit"), None)
        if con is None:
            con = pb.constraints.new("LIMIT_ROTATION")
            con.name = "OB64_AnatomicalLimit"
        con.owner_space = "LOCAL"
        con.use_transform_limit = True
        for axis in ("x", "y", "z"):
            if axis in axes:
                lo, hi = axes[axis]
                setattr(con, f"use_limit_{axis}", True)
                setattr(con, f"min_{axis}", math.radians(lo))
                setattr(con, f"max_{axis}", math.radians(hi))
