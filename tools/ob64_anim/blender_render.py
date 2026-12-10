"""Headless Blender plate renderer and metrics extractor (runs inside blender -b).

Supports two backends:
  - raster: Evaluates Blender's depsgraph once per pose and rasterizes body +
    body-occluded equipment layers in a single z-buffered pass via ob64_anim.raster,
    reading packed textures directly from bpy.data.images (no external .npz needed).
  - eevee: Uses Blender's native EEVEE renderer with Holdout collections for
    translucent/volumetric VFX and full shader parity.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zlib
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

# Allow importing ob64_anim when launched inside Blender's bundled Python.
TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ob64_anim.raster import raster_plates


def write_png_rgba(path: Path, img: np.ndarray) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    h, w, _ = img.shape
    buf = np.zeros((h, 1 + 4 * w), dtype=np.uint8)
    buf[:, 1:] = img.reshape(h, -1)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(buf.tobytes(), 3))
        + chunk(b"IEND", b"")
    )


def _linear_to_srgb_byte(val: float) -> int:
    c = max(0.0, min(1.0, float(val)))
    s = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055
    return max(0, min(255, int(round(s * 255.0))))


def _image_to_rgb_array(image: bpy.types.Image) -> np.ndarray:
    w, h = int(image.size[0]), int(image.size[1])
    if w <= 0 or h <= 0:
        raise RuntimeError(f"Blender image '{image.name}' has invalid dimensions ({w}x{h})")
    px = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    arr = px.reshape(h, w, 4)[::-1, :, :3]
    return np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)


def _resolve_view_texture(body_obj: bpy.types.Object, view_name: str, cam_obj: bpy.types.Object) -> np.ndarray:
    """Resolve the packed sRGB texture for a combat camera directly from the .blend."""
    mat = body_obj.data.materials[0] if body_obj.data.materials else None
    if not mat or not mat.node_tree:
        return np.full((64, 64, 3), 180, dtype=np.uint8)

    nodes = mat.node_tree.nodes
    # 1. Prefer explicit Combat side MixRGB node driven by camera["enemy_palette"].
    palette_idx = cam_obj.get("enemy_palette")
    for node in nodes:
        if node.type in ("MIX_RGB", "MIX") and "combat" in (node.label or node.name).lower():
            inp_idx = 2 if palette_idx else 1
            if node.type == "MIX":
                inp_idx = 7 if palette_idx else 6
            if inp_idx < len(node.inputs) and node.inputs[inp_idx].is_linked:
                src_node = node.inputs[inp_idx].links[0].from_node
                if src_node.type == "TEX_IMAGE" and src_node.image:
                    return _image_to_rgb_array(src_node.image)

    # 2. Match a TEX_IMAGE node whose label or image name matches the view name.
    for node in nodes:
        if node.type == "TEX_IMAGE" and node.image:
            if view_name.lower() in (node.label or "").lower() or view_name.lower() in node.image.name.lower():
                return _image_to_rgb_array(node.image)

    # 3. Fall back to the first packed TEX_IMAGE node in the body material.
    for node in nodes:
        if node.type == "TEX_IMAGE" and node.image:
            return _image_to_rgb_array(node.image)

    # 4. Solid fallback from Principled BSDF Base Color.
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf:
        col = bsdf.inputs["Base Color"].default_value
        rgb = [_linear_to_srgb_byte(col[i]) for i in range(3)]
        return np.full((64, 64, 3), rgb, dtype=np.uint8)
    return np.full((64, 64, 3), 180, dtype=np.uint8)


def _weapon_material_swatches(weapon_obj: bpy.types.Object) -> list[tuple[int, int, int]]:
    swatches: list[tuple[int, int, int]] = []
    for mat in weapon_obj.data.materials:
        if mat and mat.node_tree:
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf:
                col = bsdf.inputs["Base Color"].default_value
                swatches.append(tuple(_linear_to_srgb_byte(col[i]) for i in range(3)))
                continue
        if mat:
            col = mat.diffuse_color
            swatches.append(tuple(_linear_to_srgb_byte(col[i]) for i in range(3)))
        else:
            swatches.append((200, 200, 200))
    return swatches or [(200, 200, 200)]


def _eevee_engine_id() -> str:
    items = [item.identifier for item in bpy.context.scene.render.bl_rna.properties["engine"].enum_items]
    for cand in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        if cand in items:
            return cand
    return items[0]


def _render_eevee_pair(
    scene: bpy.types.Scene,
    cam_obj: bpy.types.Object,
    body_objs: list[bpy.types.Object],
    equip_objs: list[bpy.types.Object],
    size: tuple[int, int],
    body_path: Path,
    equip_path: Path,
) -> None:
    scene.render.engine = _eevee_engine_id()
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 8
    scene.camera = cam_obj
    scene.render.resolution_x = size[0]
    scene.render.resolution_y = size[1]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True

    body_path.parent.mkdir(parents=True, exist_ok=True)
    equip_path.parent.mkdir(parents=True, exist_ok=True)

    # Pass 1: Body only (hide equipment)
    for o in body_objs:
        o.hide_render = False
        o.is_holdout = False
    for o in equip_objs:
        o.hide_render = True
        o.is_holdout = False
    scene.render.filepath = str(body_path)
    bpy.ops.render.render(write_still=True)

    # Pass 2: Equipment with body as native Holdout occluder
    for o in body_objs:
        o.hide_render = False
        o.is_holdout = True
    for o in equip_objs:
        o.hide_render = False
        o.is_holdout = False
    scene.render.filepath = str(equip_path)
    bpy.ops.render.render(write_still=True)

    # Restore clean state
    for o in body_objs:
        o.is_holdout = False
    for o in equip_objs:
        o.hide_render = False


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description="Render OB64 sprite/HD plates inside headless Blender.")
    p.add_argument("--config", type=Path, required=True, help="Path to class-config.json")
    p.add_argument("--out", type=Path, required=True, help="Output directory for plates/ and metrics.json")
    p.add_argument("--hd", action="store_true", help="Render 2x high-resolution plates for 1080p review")
    p.add_argument("--backend", choices=("raster", "eevee"), default="raster")
    p.add_argument("--actions", nargs="*", default=None, help="Optional list of action names or selectors to render")
    p.add_argument("--force-numpy", action="store_true", help="Force pure-NumPy rasterizer backend")
    return p.parse_args(argv)


def main() -> None:
    args = parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
    scene = bpy.context.scene

    rig_name = cfg["scene"]["rig"]
    body_names = cfg["scene"]["body_objects"]
    equip_map = cfg["scene"].get("equipment_objects", {})
    if isinstance(body_names, str):
        body_names = [body_names]

    rig = bpy.data.objects[rig_name]
    body_objs = [bpy.data.objects[n] for n in body_names]
    equip_entries = [(layer_name, bpy.data.objects[obj_name]) for layer_name, obj_name in equip_map.items()]
    all_equip_objs = [obj for _, obj in equip_entries]

    # Load sequence recipes from either the rig custom property or config.
    if "recipes_file" in cfg:
        recipes_path = (args.config.parent / cfg["recipes_file"]).resolve()
        jobs = json.loads(recipes_path.read_text(encoding="utf-8-sig"))
    elif "sequence_recipe" in rig:
        jobs = json.loads(rig["sequence_recipe"])
    else:
        jobs = cfg["actions"]

    selected_filter = set(args.actions) if args.actions else None
    samples: dict[str, tuple[str, int]] = {}
    for action_name, job in jobs.items():
        if selected_filter is not None:
            sel_str = str(job.get("selector", ""))
            if action_name not in selected_filter and sel_str not in selected_filter:
                continue
        keys = job.get("keys") or list(range(1, len(job["schedule"]) + 1))
        for frame_num, (pose_name, _ticks) in zip(keys, job["schedule"]):
            samples.setdefault(pose_name, (action_name, int(frame_num)))

    if not samples:
        raise RuntimeError(f"No pose samples matched filter {args.actions}")

    # Verify packed textures are present for all FILE images.
    unpacked = [im.name for im in bpy.data.images if im.source == "FILE" and not im.packed_file]
    if unpacked:
        raise RuntimeError(f"Unpacked external images found in .blend: {unpacked}")

    views_cfg = cfg["cameras"]
    plate_w, plate_h = cfg["render"]["plate_size"]
    plate_scale = float(cfg["render"]["plate_scale"])
    plate_center = tuple(float(v) for v in cfg["render"]["plate_center"])
    if args.hd:
        plate_w *= 2
        plate_h *= 2
        plate_scale *= 2.0

    # Precompute static triangle topology and UVs for the fast raster backend.
    primary_body = body_objs[0]
    body_mesh = primary_body.data
    body_mesh.calc_loop_triangles()
    bt = np.empty(len(body_mesh.loop_triangles) * 3, dtype=np.int32)
    body_mesh.loop_triangles.foreach_get("vertices", bt)
    li = np.empty_like(bt)
    body_mesh.loop_triangles.foreach_get("loops", li)
    uv_flat = np.empty(len(body_mesh.loops) * 2, dtype=np.float32)
    if body_mesh.uv_layers.active:
        body_mesh.uv_layers.active.data.foreach_get("uv", uv_flat)
    else:
        uv_flat.fill(0.0)
    body_tris = bt.reshape(-1, 3)
    body_uv = uv_flat.reshape(-1, 2)[li.reshape(-1, 3)]

    # Build per-view packed textures directly from the .blend (plus weapon swatch row if needed).
    view_textures: dict[str, np.ndarray] = {}
    primary_equip = equip_entries[0][1] if equip_entries else None
    equip_swatches = _weapon_material_swatches(primary_equip) if primary_equip else []
    for view_name in views_cfg:
        cam_obj = bpy.data.objects[view_name]
        tex = _resolve_view_texture(primary_body, view_name, cam_obj).copy()
        if equip_swatches and len(equip_swatches) <= tex.shape[1]:
            tex[0, : len(equip_swatches)] = np.asarray(equip_swatches, dtype=np.uint8)
        view_textures[view_name] = tex

    # Equipment mesh topology (supports both UV-mapped and flat-swatch weapons).
    equip_tris = np.zeros((0, 3), dtype=np.int32)
    equip_uv = np.zeros((0, 3, 2), dtype=np.float32)
    if primary_equip is not None:
        sm = primary_equip.data
        sm.calc_loop_triangles()
        st = np.empty(len(sm.loop_triangles) * 3, dtype=np.int32)
        sm.loop_triangles.foreach_get("vertices", st)
        equip_tris = st.reshape(-1, 3) + len(body_mesh.vertices)
        tw = float(next(iter(view_textures.values())).shape[1])
        th = float(next(iter(view_textures.values())).shape[0])
        if sm.uv_layers.active and cfg["render"].get("weapon_uses_uv", False):
            sli = np.empty_like(st)
            sm.loop_triangles.foreach_get("loops", sli)
            suv_flat = np.empty(len(sm.loops) * 2, dtype=np.float32)
            sm.uv_layers.active.data.foreach_get("uv", suv_flat)
            equip_uv = suv_flat.reshape(-1, 2)[sli.reshape(-1, 3)]
        else:
            mids = np.empty(len(sm.loop_triangles), dtype=np.int32)
            sm.loop_triangles.foreach_get("material_index", mids)
            equip_uv = np.array(
                [[((int(m) + 0.5) / tw, 1.0 - 0.5 / th)] * 3 for m in mids],
                dtype=np.float32,
            )

    all_faces = np.ascontiguousarray(np.concatenate([body_tris, equip_tris], axis=0), dtype=np.int32)
    all_uv = np.ascontiguousarray(np.concatenate([body_uv, equip_uv], axis=0), dtype=np.float32)
    all_parts = np.concatenate(
        [np.zeros(len(body_tris), dtype=np.uint8), np.ones(len(equip_tris), dtype=np.uint8)]
    )

    # Rest-space boot sole masks for evaluated foot contact telemetry.
    rest_co = np.empty(len(body_mesh.vertices) * 3, dtype=np.float32)
    if body_mesh.shape_keys and body_mesh.shape_keys.key_blocks:
        body_mesh.shape_keys.key_blocks[0].data.foreach_get("co", rest_co)
    else:
        body_mesh.vertices.foreach_get("co", rest_co)
    rest_xyz = rest_co.reshape(-1, 3)
    metrics_cfg = cfg.get("metrics", {})
    boot_zones: dict[str, np.ndarray] = {}
    if "sole_z_max" in metrics_cfg:
        z_max = float(metrics_cfg["sole_z_max"])
        toe_y = float(metrics_cfg.get("toe_y_max", -0.265))
        heel_y = float(metrics_cfg.get("heel_y_min", 0.010))
        for side, sign in (("L", 1.0), ("R", -1.0)):
            sole = (rest_xyz[:, 0] * sign > 0.0) & (rest_xyz[:, 2] < z_max)
            boot_zones[f"{side}_toe"] = sole & (rest_xyz[:, 1] < toe_y)
            boot_zones[f"{side}_heel"] = sole & (rest_xyz[:, 1] > heel_y)

    dg = bpy.context.evaluated_depsgraph_get()
    out_dir = args.out.resolve()
    plates_dir = out_dir / "plates"
    plates_dir.mkdir(parents=True, exist_ok=True)
    metrics: dict[str, dict] = {}
    equip_suffix = cfg["render"].get("equip_plate_suffix", "equip")

    ordered_names = sorted(samples.keys())
    for idx, pose_name in enumerate(ordered_names, 1):
        action_name, frame_num = samples[pose_name]
        rig.animation_data.action = bpy.data.actions[action_name]
        scene.frame_set(frame_num)

        ev_body = primary_body.evaluated_get(dg)
        m_body = ev_body.data
        co_b = np.empty(len(m_body.vertices) * 3, dtype=np.float32)
        nm_b = np.empty_like(co_b)
        m_body.vertices.foreach_get("co", co_b)
        m_body.vertices.foreach_get("normal", nm_b)
        co_b = co_b.reshape(-1, 3)
        nm_b = nm_b.reshape(-1, 3)
        mat_b = np.asarray(ev_body.matrix_world, dtype=np.float32)
        co_b_w = co_b @ mat_b[:3, :3].T + mat_b[:3, 3]
        nm_b_w = nm_b @ mat_b[:3, :3].T

        co_list = [co_b_w]
        nm_list = [nm_b_w]
        sword_floor = float(co_b_w[:, 2].min())
        if primary_equip is not None:
            ev_eq = primary_equip.evaluated_get(dg)
            m_eq = ev_eq.data
            co_e = np.empty(len(m_eq.vertices) * 3, dtype=np.float32)
            nm_e = np.empty_like(co_e)
            m_eq.vertices.foreach_get("co", co_e)
            m_eq.vertices.foreach_get("normal", nm_e)
            co_e = co_e.reshape(-1, 3)
            nm_e = nm_e.reshape(-1, 3)
            mat_e = np.asarray(ev_eq.matrix_world, dtype=np.float32)
            co_e_w = co_e @ mat_e[:3, :3].T + mat_e[:3, 3]
            nm_e_w = nm_e @ mat_e[:3, :3].T
            co_list.append(co_e_w)
            nm_list.append(nm_e_w)
            sword_floor = float(co_e_w[:, 2].min())

        xyz_all = np.concatenate(co_list, axis=0)
        nrm_all = np.concatenate(nm_list, axis=0)

        entry: dict = {
            "action": action_name,
            "frame": frame_num,
            "body_floor": float(co_b_w[:, 2].min()),
            "sword_floor": sword_floor,
        }

        # Weapon grip & tip telemetry when configured
        weapon_bone_name = metrics_cfg.get("weapon_bone")
        if weapon_bone_name and weapon_bone_name in rig.pose.bones:
            wb = rig.pose.bones[weapon_bone_name]
            wmat = np.asarray(rig.matrix_world @ wb.matrix @ wb.bone.matrix_local.inverted(), dtype=np.float64)
            tip_local = metrics_cfg.get("weapon_tip_local", [0.0, 0.0, 1.0])
            grip_local = metrics_cfg.get("weapon_grip_local", [0.0, 0.0, 0.0])
            entry["grip"] = (wmat @ np.r_[grip_local, 1.0])[:3].tolist()
            entry["tip"] = (wmat @ np.r_[tip_local, 1.0])[:3].tolist()
            stations = metrics_cfg.get("hand_stations", {})
            if stations:
                gaps = []
                for bone_name, station_z in stations.items():
                    if bone_name in rig.pose.bones:
                        hb = rig.pose.bones[bone_name]
                        htail = np.asarray(rig.matrix_world @ hb.tail, dtype=np.float64)
                        target = (wmat @ np.array([0.0, 0.0, float(station_z), 1.0]))[:3]
                        gaps.append(float(np.linalg.norm(htail - target)))
                entry["grip_errors"] = gaps

        for bone_key, bone_name in metrics_cfg.get("track_bones", {}).items():
            if bone_name in rig.pose.bones:
                entry[bone_key] = list(rig.matrix_world @ rig.pose.bones[bone_name].head)

        if boot_zones:
            entry["sole"] = {}
            for zone_name, mask in boot_zones.items():
                if np.any(mask):
                    pts = co_b_w[mask]
                    entry["sole"][zone_name] = [
                        float(pts[:, 0].mean()),
                        float(pts[:, 1].mean()),
                        float(pts[:, 2].min()),
                    ]

        root_bone_name = metrics_cfg.get("root_bone", "Root")
        if root_bone_name in rig.pose.bones and "stone_mix" in rig.pose.bones[root_bone_name]:
            entry["stone_mix"] = float(rig.pose.bones[root_bone_name]["stone_mix"])
        else:
            entry["stone_mix"] = 0.0

        metrics[pose_name] = entry

        for view_name, view_vec in views_cfg.items():
            vdir = tuple(float(x) for x in view_vec)
            dr = plates_dir / view_name
            dr.mkdir(parents=True, exist_ok=True)
            body_out = dr / f"{pose_name}.body.png"
            equip_out = dr / f"{pose_name}.{equip_suffix}.png"
            if args.backend == "eevee":
                _render_eevee_pair(scene, bpy.data.objects[view_name], body_objs, all_equip_objs, (plate_w, plate_h), body_out, equip_out)
            else:
                body_img, equip_img = raster_plates(
                    xyz_all,
                    all_faces,
                    all_uv,
                    all_parts,
                    vdir,
                    (plate_w, plate_h),
                    plate_scale,
                    plate_center,
                    view_textures[view_name],
                    normals=nrm_all,
                    force_numpy=args.force_numpy,
                )
                write_png_rgba(body_out, body_img)
                if primary_equip is not None:
                    write_png_rgba(equip_out, equip_img)

        if idx % 40 == 0 or idx == len(ordered_names):
            print(f"Rendered {idx}/{len(ordered_names)} poses ({args.backend}, {'HD' if args.hd else 'sprite'})", flush=True)

    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
