# New OB64 Class Quickstart

Use this checklist to create a brand-new combat class from scratch using the shared `ob64_anim` pipeline.

## 1. Check Your Target Routes and Canvas

1. Pick a retail donor class and attack action IDs from [../../docs/OB64_COMBAT_SPEC.md](../../docs/OB64_COMBAT_SPEC.md).
2. Inspect its retail dimensions, anchors, and attack routes in [../../reference/OB64_CLASS_ROUTES.csv](../../reference/OB64_CLASS_ROUTES.csv) and pose timings in [../../reference/OB64_POSE_PROGRAMS.csv](../../reference/OB64_POSE_PROGRAMS.csv).
3. Choose one shared canvas (`W x H`) and top-left anchor (`ox, oy`) that fits Idle, Advance, Attacks, and Death with zero clipping.

## 2. Prepare the Character Mesh and Rig (Inside `_work/<Class>/`)

1. Copy [class-config.example.json](class-config.example.json) to `Blender-Sources/<Class>/class-config.json` and edit mesh names, weapon item IDs, canvas, anchor, and cameras.
2. Prepare and skin the character mesh cleanly using `tools/ob64_anim/mesh_prep.py`:
   - Keep the mesh intact and watertight (do **not** delete faces across seams). Merge split UV seam duplicates gently only if needed (`sanitize_meshy_mesh_in_blender`).
   - Build the canonical OB64 humanoid armature (`Root`, `Chest`, `Head`, `Upper arm.L/R`, `Forearm.L/R`, `Hand.L/R`, `Thigh.L/R`, `Shin.L/R`, `Foot.L/R`, plus optional cloth/plume/weapon bones).
   - Compute smooth analytical cubic-Hermite weight fields (`smooth_ramp`, `segment_distance`, `assign_analytical_weights_in_blender`) and lock rigid plates uniformly (`lock_rigid_plate_weights_in_blender` for helmet, cuirass, hip tassets, shields) instead of relying on raw `ARMATURE_AUTO` weights.
   - Install anatomical `LIMIT_ROTATION` constraints on elbows, wrists, knees, and ankles.
3. Paint or remap Player Blue (`Player_Left`) and Enemy Red (`Enemy_Right`) albedo textures using `tools/ob64_anim/faction.py` and wire the camera-driven `Combat side` MixRGB shader so switching `scene.camera` flips faction colors automatically. Pack all textures into the `.blend`.

## 3. Author Motions (Donor-First + 9-20 Pose Density)

1. Download CC0 donor packs if needed:
   ```bash
   python tools/fetch_donors.py --list
   python tools/fetch_donors.py quaternius_knight
   ```
2. Sample a donor run/walk/attack action into JSON:
   ```bash
   PYTHONPATH=tools python -m ob64_anim sample-donor \
     --donor _donors/quaternius_knight/.../Knight.blend \
     --armature CharacterArmature --action Run \
     --preset quaternius_knight --out _work/<Class>/donor_run.json
   ```
3. Author motions using **world-space analytical 2-bone IK** (`tools/ob64_anim/ik.py`) rather than raw FK Euler angle dictionaries:
   - Pin feet in 3D via `solve_pinned_leg()`, place weapons along true 3D cutting planes via `weapon_world_transform()` + `solve_weapon_arm()` + `distribute_arm_twist()`, and retarget `05-Advance` via `solve_donor_run_leg_foot()` with asymmetric OB64 holds.
   - Interpolate anchor poses via `interp_world_transform()` (re-solving IK on every sample), apply quaternion keys via `apply_world_transforms_in_blender()`, and use `tools/ob64_anim/spring.py` for looping secondary motion (plumes, hair, cloaks, tabards).
   - **Core Motion Proof first:** Render and visually approve `00-Idle`, `05-Advance`, and the primary attack (`40-*`) at 1080p before authoring the remaining 25+ sequences.

## 4. Stage 1 Review Gate: 1080p Full-Size and Diagnostic Sheets

Never publish pixel art until Stage 1 passes cleanly:

```bash
PYTHONPATH=tools python -m ob64_anim render \
  --blend _work/<Class>/<Class>-r01.blend \
  --config Blender-Sources/<Class>/class-config.json \
  --out _work/<Class>/render --backend raster

PYTHONPATH=tools python -m ob64_anim verify \
  --blend _work/<Class>/<Class>-r01.blend \
  --config Blender-Sources/<Class>/class-config.json \
  --plates _work/<Class>/render/plates \
  --out _work/<Class>/verify

PYTHONPATH=tools python -m ob64_anim preview \
  --plates _work/<Class>/render/plates \
  --metrics _work/<Class>/render/metrics.json \
  --config Blender-Sources/<Class>/class-config.json \
  --out _work/<Class>/review
```

Inspect:
- `_work/<Class>/verify/verify.json` (`passed: true`, zero unweighted vertices, zero forbidden-zone leaks, zero pole spikes, acceptable wrist angles and grip gaps).
- `_work/<Class>/verify/diagnostic-telemetry.png` (head bob, heel/toe lift, pole stability).
- `_work/<Class>/verify/diagnostic-filmstrip.jpg` (dual-view silhouette arcs).
- `_work/<Class>/verify/diagnostic-grips.jpg` (close-up hand/wrist contact on the weapon hilt).
- `_work/<Class>/review/*-1080p.mp4` (full-size 60 fps playback).

## 5. Stage 2: Package, Verify, and Publish

1. Copy [README.template.md](README.template.md) to `<Class>/README.md` and fill in class details and credits.
2. Pack sprites, `Timed.zip` tracks, `class-animations.json`, lossless 60 fps WebMs, offline `Review.html`, and the class ZIP:
   ```bash
   PYTHONPATH=tools python -m ob64_anim pack \
     --plates _work/<Class>/render/plates \
     --metrics _work/<Class>/render/metrics.json \
     --config Blender-Sources/<Class>/class-config.json \
     --class-dir <Class> \
     --download downloads/<Class>.zip \
     --review-html _work/<Class>/Review.html
   ```
3. Run headless browser verification (if Chrome/Node are installed):
   ```bash
   node tools/ob64_anim/check-playback.mjs _work/<Class>/Review.html _work/<Class>/playback-shots
   ```
4. Copy the finalized single multi-action `.blend` (with packed images and purged orphan data) into `Blender-Sources/<Class>/` (tracked by Git LFS).
5. Run the full validator before committing:
   ```bash
   PYTHONPATH=tools python -m ob64_anim validate --all
   ```
