"""Canonical OB64 humanoid rig bone maps and headless donor motion sampling/retargeting."""

from __future__ import annotations

import json
from pathlib import Path

from .env import package_dir, run_blender_script

# Canonical OB64 humanoid bone contract -> donor rig bone names.
DONOR_BONE_MAPS: dict[str, dict[str, str]] = {
    "quaternius_knight": {
        "Root": "Hips",
        "Chest": "Torso",
        "Head": "Head",
        "Upper arm.L": "UpperArm.L",
        "Forearm.L": "LowerArm.L",
        "Hand.L": "Hand.L",
        "Upper arm.R": "UpperArm.R",
        "Forearm.R": "LowerArm.R",
        "Hand.R": "Hand.R",
        "Thigh.L": "UpperLeg.L",
        "Shin.L": "LowerLeg.L",
        "Foot.L": "Foot.L",
        "Thigh.R": "UpperLeg.R",
        "Shin.R": "LowerLeg.R",
        "Foot.R": "Foot.R",
    },
    "quaternius_ual": {
        "Root": "hips",
        "Chest": "spine_02",
        "Head": "head",
        "Upper arm.L": "upperarm_l",
        "Forearm.L": "lowerarm_l",
        "Hand.L": "hand_l",
        "Upper arm.R": "upperarm_r",
        "Forearm.R": "lowerarm_r",
        "Hand.R": "hand_r",
        "Thigh.L": "thigh_l",
        "Shin.L": "calf_l",
        "Foot.L": "foot_l",
        "Thigh.R": "thigh_r",
        "Shin.R": "calf_r",
        "Foot.R": "foot_r",
    },
    "kaykit": {
        "Root": "hips",
        "Chest": "chest",
        "Head": "head",
        "Upper arm.L": "upperarm.l",
        "Forearm.L": "lowerarm.l",
        "Hand.L": "hand.l",
        "Upper arm.R": "upperarm.r",
        "Forearm.R": "lowerarm.r",
        "Hand.R": "hand.r",
        "Thigh.L": "upperleg.l",
        "Shin.L": "lowerleg.l",
        "Foot.L": "foot.l",
        "Thigh.R": "upperleg.r",
        "Shin.R": "lowerleg.r",
        "Foot.R": "foot.r",
    },
    "mixamo": {
        "Root": "mixamorig:Hips",
        "Chest": "mixamorig:Spine2",
        "Head": "mixamorig:Head",
        "Upper arm.L": "mixamorig:LeftArm",
        "Forearm.L": "mixamorig:LeftForeArm",
        "Hand.L": "mixamorig:LeftHand",
        "Upper arm.R": "mixamorig:RightArm",
        "Forearm.R": "mixamorig:RightForeArm",
        "Hand.R": "mixamorig:RightHand",
        "Thigh.L": "mixamorig:LeftUpLeg",
        "Shin.L": "mixamorig:LeftLeg",
        "Foot.L": "mixamorig:LeftFoot",
        "Thigh.R": "mixamorig:RightUpLeg",
        "Shin.R": "mixamorig:RightLeg",
        "Foot.R": "mixamorig:RightFoot",
    },
}


def sample_donor_action(
    donor_blend: Path,
    armature_name: str,
    action_name: str,
    out_json: Path,
    preset: str = "quaternius_knight",
    frame_start: int | None = None,
    frame_end: int | None = None,
) -> Path:
    """Evaluate a donor rig action inside headless Blender and dump world bone samples to JSON."""
    if preset not in DONOR_BONE_MAPS:
        raise ValueError(f"Unknown donor preset '{preset}'. Available: {sorted(DONOR_BONE_MAPS)}")
    args = [
        "--armature",
        armature_name,
        "--action",
        action_name,
        "--preset",
        preset,
        "--out",
        str(out_json.resolve()),
    ]
    if frame_start is not None:
        args.extend(["--frame-start", str(frame_start)])
    if frame_end is not None:
        args.extend(["--frame-end", str(frame_end)])
    run_blender_script(donor_blend, package_dir() / "blender_retarget.py", args)
    return out_json


def list_presets() -> dict[str, dict[str, str]]:
    return dict(DONOR_BONE_MAPS)
