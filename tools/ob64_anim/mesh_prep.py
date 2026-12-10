"""Headless Meshy AI mesh preparation, zone-clamped skinning, and joint-limit helpers.

Designed to run inside background Blender Python (blender -b) when setting up a
new Meshy or custom character mesh before rigging and retargeting.
"""

from __future__ import annotations

import math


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
