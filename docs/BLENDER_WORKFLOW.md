# Headless Blender Animation Workflow

This guide covers authoring, revising, verifying, and rendering Ogre Battle 64 (OB64) combat animations headlessly in Blender 5.x using the shared `ob64_anim` toolkit.

## 1. Establish the Starting Point

For a revision, open the latest published `.blend` under `Blender-Sources/<Class>/` (pulled via Git LFS) and identify the exact action, rig controls, and frame range to change. For a new class, start from the character's rest pose and build a single multi-action `.blend` inside a gitignored `_work/<Class>/` folder.

Always inspect the scene headlessly before modifying it:

```bash
blender -b Blender-Sources/Ronin/Ironclad-Ronin-r10.blend -t 4 --python-exit-code 1 \
  --python-expr "import bpy; s=bpy.context.scene; print(s.name, s.frame_start, s.frame_end, s.render.fps, len(bpy.data.actions))"
```

Key rules for headless scripting:
- Never attach to or overwrite a user's interactive Blender session. Always run background CLI processes with explicit input and output `.blend` paths.
- Save every revision to its own numbered working file (`_work/<Class>/<Class>-r01.blend`, `-r02.blend`, etc.).
- Re-running an authoring script from its stated input file must reproduce the same output deterministically. Avoid cumulative relative offsets inside a script that might be re-run against its own output.
- Keep rigs editable: preserve constraints, drivers, shape keys, and action slots. Only bake to a separate copy if an external exporter requires sampled keys.
- In Blender 5.x, preserve action users (`use_fake_user = True` or slot bindings) for every action that must survive save/reload, and pack all textures (`bpy.ops.file.pack_all()`) before copying a finished `.blend` to `Blender-Sources/<Class>/`.

## 2. Choose the Right Motion Strategy

Never pose humanoid legs or weapon attacks with raw forward-kinematics (FK) Euler angle tables, and never chop faces out of a mesh to fight bad automatic weights. Use `ob64_anim.mesh_prep` (smooth analytical `smooth_ramp` skinning + rigid plate locks) and `ob64_anim.ik` (world-space 2-bone analytical IK):

| Motion Type | Starting Method | What to Inspect |
|---|---|---|
| Reused or re-ordered poses | Reference approved world-space anchor poses with explicit 60 Hz OB64 holds. | Entry and exit seams, cadence, and whether screen translation belongs to the game engine. |
| Short hit, guard, dodge, or attack | Author world-space anchor poses (exact root shift/twist, floor-pinned 3D feet via `solve_pinned_leg`, weapon grip + cutting-plane blade vector via `weapon_world_transform` + `solve_weapon_arm`), then interpolate with `interp_world_transform` and re-solve IK on every sample. Use real OB64 beat spacing (anticipation hold, 1-to-2 tick explosive swing, weighty follow-through). | Line of force, zero foot skating over planted intervals, smooth pauldron/elbow roll, readable silhouette in active combat cameras, and weapon clearance. |
| Cyclic walk, advance, or run | Sample a curated CC0 donor (`ob64_anim sample-donor`, see [DONOR_LIBRARY.md](DONOR_LIBRARY.md)) and retarget via `ob64_anim.ik.solve_donor_run_leg_foot()` (stance-foot ground lock, heel/toe contact roll, and rear-ankle plantarflexed extension) with asymmetric OB64 run holds (such as `[2,2,2,2,2,1,1,1,1,2]`). | Planted stance contact without sliding, trailing rear-ankle extension, kneecap alignment with travel plane, torso lean, head bob, and cycle seam. |
| Weapon or two-handed grip arc | Drive the weapon bone along its 3D arc first, lock the hand rigidly to the hilt, solve shoulder -> elbow -> wrist IK, and distribute forearm roll (`distribute_arm_twist(..., share=0.45)`). | Wrist angle limits (`<= 65 deg`), hand wrap around hilt, grip gap (`<= 0.008`), and zero shoulder/pauldron folding. |
| Sustained status state (Sleep, Paralysis, Petrification) | Author entry transition, held/looping state, and recovery release as distinct sequences. | Readability of the held state at 1x sprite size and clean return into Idle. |

## 3. Authoring and Revision Loop

1. **Prove the Core 3 motions at 1080p before building all 28 sequences:** Author and visually approve `00-Idle`, `05-Advance`, and the primary attack (`40-*`) first, inspecting close-ups of armor deformation and dense frame-by-frame motion strips. Only expand to all 25+ remaining actions once the rig skinning, planted foot IK, run weight, and weapon arc look genuinely grounded.
2. **Pose against active combat cameras:** OB64 shows units from `Player_Left` and `Enemy_Right` orthographic angles. Verify every silhouette from all target cameras.
3. **Establish root weight shift and floor-pinned feet first:** Place pelvis height/tilt and pinned 3D foot positions via `solve_pinned_leg` before layering torso twist, arms, counter-phased secondary head motion, and weapon trajectory.
4. **Add deterministic secondary motion:** For helmet plumes, hair, cloaks, tabards, and tails, compute looping follow-through using `ob64_anim.spring.simulate_spring_chain()` (two full warm-up cycles ensure exact loop closure without viewport physics caches).
5. **Use camera-driven faction shaders:** Wire `Player_Left` (blue) and `Enemy_Right` (red) packed textures through a `Combat side` MixRGB node driven by `scene.camera["enemy_palette"]` using `ob64_anim.faction`. Switching the active camera swaps faction colors automatically with no external file paths.
6. **Separate Blender poses from 60 Hz presentation holds:** Store stepped quaternion poses (`CONSTANT` interpolation via `set_action_constant_interpolation`) at integer frames and record the `(pose_name, hold_ticks)` schedule inside `armature["sequence_recipe"]` (JSON string) and a companion `recipes.json`.

## 4. Stage 1 Review Gate (1080p Full-Size + Geometry Diagnostics)

Before generating downscaled sprites, run all three Stage 1 commands:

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

Review these outputs carefully before moving to sprites:
- `verification_report.json`: confirm `passed: true`, `preserve_volume: true` (Dual-Quaternion skinning), zero unweighted vertices, zero forbidden-zone leaks (including `waist_hip`), clean `waist_core` mesh edge-strain (`p95 <= 1.42x`, `p99 <= 1.60x`, `max <= 3.50x`), zero limb pole-vector flips, and passing locomotion anti-waddle (`sway <= 0.055 m`, `roll <= 3.5 deg`, `opposing_roll <= 3.0 deg`) and weapon-carry bracket (`8 to 36 deg` sweep, `grip <= 0.24 m`) guardrails.
- `diagnostic-chronophoto.png`: inspect the 3-view Timelapse Skeleton (Side Profile, Front View, Combat Camera) for clean 3D arcs, spacing, and zero frozen statue holds.
- `diagnostic-strain.png`: inspect stretched mesh edge hotspots (`> 1.35x` yellow, `> 1.70x` orange, `> 2.20x` crimson) and bone-weight culprits to catch waist taffy stretching or weight bleeds before rendering.
- `diagnostic-onionskin.png`: inspect the 5-pose rendered armor onion-skin overlay (exposes silhouette waddle and blade sweep envelope) paired with a high-res close-up of the worst-strain pose.
- `diagnostic-telemetry.png`: check smooth head-bob rhythm, alternating foot lifts during Advance, and flat pole-jump curve.
- `diagnostic-filmstrip.jpg` and `diagnostic-grips.jpg`: inspect motion strips and hand/hilt close-ups.
- `*-1080p.mp4`: watch full-size 60 fps combat playback for cadence, stride feel, and loop seams.

## 5. Stage 2 Packaging and Delivery

Once Stage 1 is approved:

1. Package the pixel-art PNGs, `Timed.zip` tracks, `class-animations.json`, lossless 60 fps `Player_Left.webm` and `Enemy_Right.webm`, offline `Review.html`, and downloadable ZIP:
   ```bash
   PYTHONPATH=tools python -m ob64_anim pack \
     --plates _work/<Class>/render/plates \
     --metrics _work/<Class>/render/metrics.json \
     --config Blender-Sources/<Class>/class-config.json \
     --class-dir <Class> \
     --download downloads/<Class>.zip \
     --review-html _work/<Class>/Review.html
   ```
2. Verify actual-size 1x playback in a headless browser (when Node and Chrome/Edge are available):
   ```bash
   node tools/ob64_anim/check-playback.mjs _work/<Class>/Review.html _work/<Class>/playback-shots
   ```
3. Run the isolated-extraction class pack validator across the repository:
   ```bash
   PYTHONPATH=tools python -m ob64_anim validate --all
   ```
4. Save a clean, packed, orphan-purged single `.blend` into `Blender-Sources/<Class>/` (tracked by Git LFS) and update `<Class>/README.md`.
