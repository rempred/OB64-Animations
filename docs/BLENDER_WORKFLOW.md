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

| Motion Type | Starting Method | What to Inspect |
|---|---|---|
| Reused or re-ordered poses | Reference approved poses in the target sequence with explicit 60 Hz holds. | Entry and exit seams, cadence, and whether screen translation belongs to the game engine. |
| Short hit, guard, dodge, or attack | Block the starting pose, peak silhouette, impact frame, and recovery exit with stepped keys, then flesh out 9 to 20 poses defining the arc. | Line of force, balance over planted feet, readable silhouette in BOTH combat cameras, and weapon clearance. |
| Cyclic walk, advance, or run | Start from a curated CC0 donor action (`ob64_anim sample-donor`, see [DONOR_LIBRARY.md](DONOR_LIBRARY.md)), retarget onto the class rig, then adjust poise, stride, and grip. | Foot plants, zero sliding, trailing rear-ankle extension (avoid flexed toes hovering mid-air), torso lean, head bob, and cycle seam. |
| Weapon or two-handed grip arc | Constrain or drive the weapon bone smoothly through the arc and solve hand stations / wrist alignment along the shaft. | Wrist angle limits (`<= 65 deg`), finger curl wrapping the hilt, grip gap (`<= 0.008`), and zero shoulder/pauldron tearing. |
| Sustained status state (Sleep, Paralysis, Petrification) | Author entry transition, held/looping state, and recovery release as distinct sequences. | Readability of the held state at 1x sprite size and clean return into Idle. |

## 3. Authoring and Revision Loop

1. **Pose against both combat cameras:** OB64 shows units from `Player_Left` and `Enemy_Right` orthographic angles. A sword swing or shield block that looks clean from `Player_Left` can hide behind the torso or clip a shoulder pad from `Enemy_Right`. Check both cameras every revision.
2. **Establish root weight shift first:** Set pelvis height, tilt, and planted foot contacts before layering upper torso twist, arms, head counter-rotation, and weapon trajectory.
3. **Add deterministic secondary motion:** For helmet plumes, hair, cloaks, and tails, compute looping follow-through using `ob64_anim.spring.simulate_spring_chain()` (two full warm-up cycles ensure exact loop closure without viewport physics caches).
4. **Use camera-driven faction shaders:** Wire `Player_Left` (blue) and `Enemy_Right` (red) packed textures through a `Combat side` MixRGB node driven by `scene.camera["enemy_palette"]` using `ob64_anim.faction`. Switching the active camera swaps faction colors automatically with no external file paths.
5. **Separate Blender poses from 60 Hz presentation holds:** Store stepped poses at integer frames (for example frames `1..N`) and record the `(pose_name, hold_ticks)` schedule inside `armature["sequence_recipe"]` (JSON string) or a companion `recipes.json`.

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
- `verify.json`: confirm `passed: true`, zero unweighted vertices, zero forbidden-zone weight leaks, zero limb pole-vector flips, and clean grip/wrist bounds.
- `diagnostic-telemetry.png`: check smooth head-bob rhythm, alternating foot lifts during Advance, and flat pole-jump curve.
- `diagnostic-filmstrip.jpg`: inspect full dual-camera motion arcs and silhouettes side by side.
- `diagnostic-grips.jpg`: inspect close-ups of hand wrap and wrist alignment on the weapon hilt.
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
