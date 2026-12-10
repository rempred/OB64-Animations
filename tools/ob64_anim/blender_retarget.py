"""Headless Blender donor motion sampler (runs inside blender -b)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy

TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ob64_anim.retarget import DONOR_BONE_MAPS


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--armature", required=True)
    p.add_argument("--action", required=True)
    p.add_argument("--preset", default="quaternius_knight")
    p.add_argument("--frame-start", type=int, default=None)
    p.add_argument("--frame-end", type=int, default=None)
    p.add_argument("--out", type=Path, required=True)
    return p.parse_args(argv)


def main() -> None:
    args = parse_args()
    bone_map = DONOR_BONE_MAPS[args.preset]
    rig = bpy.data.objects[args.armature]
    if rig.animation_data is None:
        rig.animation_data_create()
    rig.animation_data.use_nla = False
    action = bpy.data.actions[args.action]
    rig.animation_data.action = action

    f0 = args.frame_start if args.frame_start is not None else int(round(action.frame_range[0]))
    f1 = args.frame_end if args.frame_end is not None else int(round(action.frame_range[1]))

    rows = []
    for frame in range(f0, f1 + 1):
        bpy.context.scene.frame_set(frame)
        sample: dict[str, dict] = {"frame": frame, "bones": {}}
        for canonical_name, donor_bone in bone_map.items():
            if donor_bone not in rig.pose.bones:
                continue
            pb = rig.pose.bones[donor_bone]
            delta = pb.matrix @ pb.bone.matrix_local.inverted()
            sample["bones"][canonical_name] = {
                "donor_bone": donor_bone,
                "head": [float(v) for v in (rig.matrix_world @ pb.head)],
                "tail": [float(v) for v in (rig.matrix_world @ pb.tail)],
                "rotation": [float(v) for v in delta.to_quaternion()],
            }
        rows.append(sample)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {
                "source_blend": str(Path(bpy.data.filepath).resolve()),
                "armature": args.armature,
                "action": args.action,
                "preset": args.preset,
                "frame_start": f0,
                "frame_end": f1,
                "samples": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Sampled {len(rows)} donor frames from {args.action} ({args.preset})", flush=True)


if __name__ == "__main__":
    main()
