"""Retail OB64 faction palette ramps and camera-driven material helpers."""

from __future__ import annotations

import numpy as np

# Sampled from OB64 US Rev 0 Sword Master (class 022) and Fighter (class 002) combat sprites.
RETAIL_FACTION_SWATCHES: dict[str, list[tuple[int, int, int]]] = {
    "Player_Left": [
        (0, 0, 16),
        (0, 16, 74),
        (0, 33, 99),
        (0, 49, 115),
        (0, 66, 148),
        (0, 82, 165),
        (0, 90, 181),
        (0, 107, 198),
    ],
    "Enemy_Right": [
        (24, 0, 0),
        (66, 0, 0),
        (90, 0, 0),
        (123, 8, 0),
        (156, 16, 0),
        (189, 16, 0),
        (214, 41, 0),
        (239, 57, 0),
    ],
    "Sleeves": [
        (0, 16, 8),
        (0, 33, 8),
        (0, 57, 16),
        (8, 66, 24),
        (8, 82, 33),
        (8, 99, 33),
        (33, 115, 33),
        (57, 140, 33),
    ],
}


def remap_albedo_region(
    albedo_rgb: np.ndarray,
    mask: np.ndarray,
    intensity: np.ndarray,
    levels: list[float],
    ramp: list[tuple[int, int, int]],
) -> np.ndarray:
    """Remap masked pixels of an HxWx3 uint8 RGB texture onto an OB64 color ramp."""
    out = albedo_rgb.copy()
    for ch in range(3):
        values = [c[ch] for c in ramp]
        out[:, :, ch][mask] = np.interp(intensity[mask], levels, values).round().astype(np.uint8)
    return out


def install_camera_faction_shader_in_blender(
    body_obj,
    player_image_path: str,
    enemy_image_path: str,
    player_cam_name: str = "Player_Left",
    enemy_cam_name: str = "Enemy_Right",
) -> None:
    """Wire a camera-driven Player Blue / Enemy Red texture switcher inside Blender.

    Changing scene.camera between Player_Left (enemy_palette=0) and Enemy_Right
    (enemy_palette=1) automatically switches the active faction texture.
    """
    import bpy

    scene = bpy.context.scene
    tree = body_obj.data.materials[0].node_tree
    original = next(n for n in tree.nodes if n.type == "TEX_IMAGE")
    old_links = [link.to_socket for link in original.outputs["Color"].links]

    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.label = "Combat side"
    for idx, (view_name, img_path) in enumerate(((player_cam_name, player_image_path), (enemy_cam_name, enemy_image_path))):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.label = view_name
        node.image = bpy.data.images.load(str(img_path))
        node.image.pack()
        node.interpolation = original.interpolation
        if original.inputs["Vector"].links:
            tree.links.new(original.inputs["Vector"].links[0].from_socket, node.inputs["Vector"])
        tree.links.new(node.outputs["Color"], mix.inputs[1 + idx])
        bpy.data.objects[view_name]["enemy_palette"] = idx

    for port in old_links:
        tree.links.new(mix.outputs[0], port)

    driver = mix.inputs[0].driver_add("default_value").driver
    driver.type = "AVERAGE"
    var = driver.variables.new()
    var.type = "SINGLE_PROP"
    var.targets[0].id_type = "SCENE"
    var.targets[0].id = scene
    var.targets[0].data_path = 'camera["enemy_palette"]'
    scene.camera = bpy.data.objects[player_cam_name]
