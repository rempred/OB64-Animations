# Headless Blender Animation Methods and Tooling

Animating 3D characters purely from a headless CLI (with no live 3D viewport) fails in predictable ways if you treat Blender like a blind math script: arms invert across pole vectors, Meshy/AI meshes stretch helmet crests into shoulders, rigid props float off hands, cloth loops pop on wrap-around, and slow renders bottleneck iteration. This document describes the concrete headless architecture built into `tools/ob64_anim` and evaluates optional external tools.

## 1. Canonical OB64 Humanoid Rig Contract and Blender 5.1 Action Slots

All reusable donor retargeters, verifiers, and spring solvers target one canonical humanoid bone naming convention:
- Core spine: `Root`, `Chest`, `Head`
- Left arm: `Upper arm.L`, `Forearm.L`, `Hand.L`
- Right arm: `Upper arm.R`, `Forearm.R`, `Hand.R`
- Left leg: `Thigh.L`, `Shin.L`, `Foot.L`
- Right leg: `Thigh.R`, `Shin.R`, `Foot.R`
- Optional extensions: finger chains, `Weapon` / `Staff` / `Spear` prop bones, cloak/plume/tail spring chains.

Using Blender 5.1 Action Slots (plus `use_fake_user = True` on every authored action), all 25 to 30 combat motions for a class live inside **one** `.blend` file with zero duplicated mesh or texture storage. Motion schedules are stored right on the armature (`armature["sequence_recipe"]`) so the `.blend` file itself is the single source of truth.

## 2. Analytical Smooth-Ramp Skinning (`ob64_anim.mesh_prep`)

AI-generated meshes (such as Meshy exports) frequently ship with dense geometry (80k+ triangles) where Blender's `ARMATURE_AUTO` heat-diffuse weights leak across adjacent limbs, fold pauldrons, or fail outright, and where deleting "bridge faces" tears jagged holes across thighs, tabards, and joints. The proven method from `Ronin` and `Crone` keeps the surface intact and computes weights analytically:

1. **Keep the mesh intact and watertight:** Do **not** delete faces along torso/thigh or tabard/leg contact seams. Merge split UV duplicates gently (`sanitize_meshy_mesh_in_blender(mesh, merge_distance=0.0004)`) only if UV islands split open on deformation.
2. **Compute smooth cubic-Hermite weight fields (`smooth_ramp`, `segment_distance`):** Build anatomical blend fields directly from rest-space coordinates and bone-segment distances (`smooth_ramp(a, b, values)` and `segment_distance(points, seg_a, seg_b)`), then write clean quantized, normalized weights (`<= 4` influences per vertex, zero unweighted vertices) via `assign_analytical_weights_in_blender()`.
3. **Lock rigid armor plates uniformly (`lock_rigid_plate_weights_in_blender`):** Apply uniform rigid weights across distinct plates (helmets to `Head 1.0`, cuirass cross to `Chest 1.0`, hardcoded shields to `Forearm.L 1.0`, hip tassets to `Root 0.86 / Thigh 0.14`, pauldrons smoothly following shoulder roll) so engraved trim and crests stay parallel without taffy stretching or jagged hard-cut edges.
4. **Fallback cage transfer (`transfer_weights_from_cage_in_blender`):** Keep decimated bind-cage `DATA_TRANSFER` only as a last-resort fallback for organic multi-limbed creatures where analytical zones are impractical.

## 3. World-Space Analytical 2-Bone IK and Weapon-First Posing (`ob64_anim.ik`)

Posing characters headlessly with raw forward-kinematics (FK) Euler angle tables causes feet to skate across the floor, arms to swing in stiff hinge lines, and shoulders to crimp or invert. Every humanoid combat class should instead author poses in **world space** using `ob64_anim.ik`:

1. **Floor-pinned leg IK (`solve_pinned_leg`):** Define every stance, crouch, lunge, guard, and recoil by placing the root pelvis (`sink`, `shift`, `advance`, `bow`, `turn`, `lean`) and pinning each boot to an exact 3D world floor transform (`z = ground_z`). Solve `Thigh` and `Shin` analytically via `hinge_ik` + `limb_fit` so boots stay planted like concrete while hips drive weight.
2. **Weapon-first arm solving (`weapon_world_transform`, `solve_weapon_arm`, `distribute_arm_twist`):** Place the weapon first along a true 3D combat arc (`target_grip`, `target_blade_dir`, and `cut_plane_deg` locking the cutting edge into the sweep plane). Lock the hand rigidly to the weapon grip (guaranteeing `0.0` grip gap), solve shoulder -> elbow -> wrist via 2-bone IK against a continuous elbow pole vector, and distribute `45%` of axial forearm roll onto the upper arm (`distribute_arm_twist(..., share=0.45)`) so high overhead swings never fold pauldrons or twist elbows.
3. **Quaternion `slerp` + per-sample IK re-solve (`interp_world_transform`, `apply_world_transforms_in_blender`):** Interpolate anchor poses via quaternion `slerp` + pivot `lerp`, then re-solve leg and arm IK on every intermediate sample so planted feet never drift mid-transition and weapon grips never separate. Write Blender pose bones via `pb.matrix_basis = rest.inverted() @ delta @ rest` with `q.make_compatible(prior)` and `CONSTANT` Blender 5.1 channelbag keys (`set_action_constant_interpolation`).

## 4. Donor Foot-IK Locomotion Retargeting (`ob64_anim.retarget` + `ob64_anim.ik`)

Hand-coded sinusoidal walks and naive FK scalar retargets both float and skate. Instead:
- Fetch curated CC0 motion packs via `tools/fetch_donors.py` (see [DONOR_LIBRARY.md](DONOR_LIBRARY.md)).
- Sample donor bone heads, tails, and delta quaternions headlessly with `ob64_anim sample-donor` (`quaternius_knight`, `quaternius_ual`, `kaykit`, `mixamo`).
- Retarget locomotion using **`ob64_anim.ik.solve_donor_run_leg_foot()`** (adapted directly from `Ronin r09/run.py` + `r10/ankles.py`):
  - Lock each stance foot to linear ground progression during weight-bearing phases (`phase 0..5`), rolling the boot around its heel on landing and around its toe contact patch on push-off.
  - Drive authentic plantarflexed rear-ankle extension (`phase 4..10`) during toe-off and swing recovery while keeping the lowest sole vertex above `ground_z + 0.010` and aligning the kneecap with the travel plane.
  - Use asymmetric OB64 run holds (for example `[2, 2, 2, 2, 2, 1, 1, 1, 1, 2]` per half-stride) so weight settles on landing and snaps cleanly through flight.

## 5. Deterministic Looping Secondary Motion (`ob64_anim.spring`)

Viewport cloth and rigid-body caches behave unpredictably in headless batch mode and rarely close smoothly on cyclic loops. `ob64_anim/spring.py` implements a deterministic pure-Python damped spring-chain solver with exact bone-length constraints:
- Accepts root joint trajectories over `F` frames, rest directions, segment lengths, stiffness, damping, and gravity.
- Runs multiple warm-up cycles (`warmup_cycles >= 2`) before recording the final cycle so frame `0` and frame `F` join seamlessly with real follow-through drag.
- Works identically on Windows, Linux, and macOS with zero Blender physics baking overhead.

## 6. Hybrid Rendering: Fast C++ Rasterizer + Native EEVEE Next Holdout

`ob64_anim render` supports two complementary backends from the exact same `.blend` and `class-config.json`:

- **`--backend raster` (default for opaque armor/body/weapon characters):** Compiles `tools/ob64_anim/raster.cpp` (C++20 dual-layer orthographic z-buffer rasterizer with arbitrary texture dimensions `(tw, th)`) into a gitignored `_build/` shared library (or falls back to vectorized NumPy if no C++ compiler is present). Reads packed `Player_Left` and `Enemy_Right` textures directly from `bpy.data.images` through the camera's `Combat side` MixRGB switcher. Renders a dual-layer 1120x1040 body + occluded-equipment pose in roughly `0.23` seconds (~6 seconds per full combat sequence), enabling rapid headless iteration.
- **`--backend eevee` (for VFX, glow, breath fire, alpha cards, or translucent shaders):** Uses Blender 5.1 EEVEE Next with native **Holdout** materials (`ShaderNodeHoldout`) on occluding body/mount meshes during the equipment pass, producing exact pixel-aligned body and occluded-equipment plates with full material lighting and volumetrics.

## 7. Core Motion Proof Gate and Agent Motion Diagnostic Sheets (`ob64_anim.verify`)

Never scale unproven motion across all 28 sequences in one blind pass, and never mistake a green JSON report (`passed: true`) for good animation:
- **Prove the Core 3 first:** Before authoring all 25+ sequences, render and inspect a **1080p Core Motion Proof** covering `00-Idle`, `05-Advance`, and the primary attack (`40-*`) plus close-up frame strips. Confirm planted boots (zero ground skating), clean shoulder/pauldron/thigh deformation at close range, sweeping 3D blade plane alignment, and real anticipation/snap/follow-through timing.
- **Inspect all four diagnostic sheets:** Every `ob64_anim verify` run produces `verification_report.json` plus:
  1. **`diagnostic-chronophoto.png` (Timelapse Skeleton & Motion-Path Overlay):** 3-view (Side Profile, Front, Combat Camera) time-colored stick skeleton overlay (`blue -> cyan -> green -> amber -> red`) with tick-spaced 3D motion-path trails for Weapon Tip, Pelvis, Head, Shield/Hand.L, and Feet, plus `frozen_hold_ticks` and `upper_body_travel` stats. Use this view first to spot linear/robotic spacing, frozen statue holds, flat angular arcs, missing kinetic-chain overlap, and stiff upper bodies that isolated frame tiles hide.
  2. **`diagnostic-telemetry.png`:** Per-action time-series plots of Head Z (bob rhythm), Left/Right Toe Z (alternating foot lifts and plants), and maximum per-frame limb pole-vector angle jump (highlighting knee/elbow pops).
  3. **`diagnostic-filmstrip.jpg`:** Dense horizontal pose strips showing the full silhouette arc of key combat actions at a glance.
  4. **`diagnostic-grips.jpg`:** Auto-cropped close-ups centered on the evaluated 3D weapon grip across key beats so hand wrap and wrist alignment are unmistakable.

## 8. Optional External Tools Evaluated (Not Required for Core Pipeline)

The repository pipeline above is completely self-contained and free. Two optional external tools can accelerate specific workflows if a contributor wants to install them locally:

- **Local Text-to-Motion AI (HY-Motion-1.0 / MotionGPT / MDM):** Useful for blocking unusual creature or martial-arts actions when no CC0 donor exists. Hardware note: an 11 GB Pascal GPU (such as a GTX 1080 Ti, `sm_61`) can run smaller diffusion models (like MDM or MotionDiffuse on FP32) slowly, while newer BF16/FlashAttention models (HY-Motion-1.0) require newer Ampere/Ada GPUs (`sm_80+`) or CPU/cloud offload. For standard OB64 classes, curated CC0 donor libraries (`Quaternius`, `KayKit`, `Bandai Namco Research Motiondataset`, `CMU MoCap`) are faster, cleaner, and have zero licensing ambiguity.
- **Cascadeur (Physics-Assisted Keyframing):** Offers excellent automated ballistic arcs and center-of-mass balance for heavy leaps and falls, but its GUI-centric workflow and paid batch/CLI licensing make it a manual side-tool rather than a headless CI dependency. Export FBX from Cascadeur and feed it into `ob64_anim sample-donor` if you choose to author a hero move there.
