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

## 2. Automated AI-Mesh Rig Preparation (`ob64_anim.mesh_prep`)

AI-generated meshes (such as Meshy exports) frequently ship with split UV islands, dense non-manifold geometry (80k+ triangles), and uncleaned automatic weights that tear helmets, shoulder armor, and breastplates when limbs lift. `tools/ob64_anim/mesh_prep.py` automates four headless steps:
1. **Weld duplicate seam vertices (`merge_vertices_by_distance`):** Closes split cloth and armor seams before binding so surfaces do not tear open during extreme swings.
2. **Decimated bind cage + `DATA_TRANSFER` (`bind_via_decimated_cage`):** Decimates a proxy copy to ~6,000 faces, computes clean automatic bone weights on the proxy (fast and free of dense-mesh heat failure), transfers weights back onto the full-resolution mesh via `NEAREST_FACE_INTERP`, and deletes the proxy.
3. **Forbidden-zone weight zeroing (`zero_forbidden_zone_weights`):** Geometrically masks rigid regions (such as `helmet_and_head` above a Z threshold, or rigid pauldrons) and zeros any leaked weight from arm/hand/leg bones, then renormalizes vertex weights.
4. **Anatomical `LIMIT_ROTATION` constraints (`install_anatomical_limits`):** Clamps knee, elbow, wrist, and ankle local rotation axes so neither retargeted donors nor IK solvers can break joints backward.

## 3. Donor-First Locomotion Retargeting (`ob64_anim.retarget`)

Hand-coded sinusoidal walks and runs almost always feel stiff or skate across the floor. Instead:
- Fetch curated CC0 motion packs via `tools/fetch_donors.py` (see [DONOR_LIBRARY.md](DONOR_LIBRARY.md)).
- Sample donor bone matrices headlessly with `ob64_anim sample-donor` using one of the built-in presets (`quaternius_knight`, `quaternius_ual`, `kaykit`, `mixamo`).
- Map donor stride, pelvic bob, counter-twist, and foot lift onto the OB64 rig, then layer class-specific upper-body weapon grip and camera-readable silhouettes on top.

## 4. Deterministic Looping Secondary Motion (`ob64_anim.spring`)

Viewport cloth and rigid-body caches behave unpredictably in headless batch mode and rarely close smoothly on cyclic loops. `ob64_anim/spring.py` implements a deterministic pure-Python damped spring-chain solver with exact bone-length constraints:
- Accepts root joint trajectories over `F` frames, rest directions, segment lengths, stiffness, damping, and gravity.
- Runs multiple warm-up cycles (`warmup_cycles >= 2`) before recording the final cycle so frame `0` and frame `F` join seamlessly with real follow-through drag.
- Works identically on Windows, Linux, and macOS with zero Blender physics baking overhead.

## 5. Hybrid Rendering: Fast C++ Rasterizer + Native EEVEE Next Holdout

`ob64_anim render` supports two complementary backends from the exact same `.blend` and `class-config.json`:

- **`--backend raster` (default for opaque armor/body/weapon characters):** Compiles `tools/ob64_anim/raster.cpp` (23-line C++20 dual-layer orthographic z-buffer rasterizer with arbitrary texture dimensions `(tw, th)`) into a gitignored `_build/` shared library (or falls back to vectorized NumPy if no C++ compiler is present). Reads packed `Player_Left` and `Enemy_Right` textures directly from `bpy.data.images` through the camera's `Combat side` MixRGB switcher. Renders a dual-layer 1120x1040 body + occluded-equipment pose in roughly `0.23` seconds (~6 seconds per full combat sequence), enabling rapid headless iteration.
- **`--backend eevee` (for VFX, glow, breath fire, alpha cards, or translucent shaders):** Uses Blender 5.1 EEVEE Next with native **Holdout** materials (`ShaderNodeHoldout`) on occluding body/mount meshes during the equipment pass, producing exact pixel-aligned body and occluded-equipment plates with full material lighting and volumetrics.

## 6. Agent Motion Diagnostic Sheets (`ob64_anim.verify`)

Because a headless AI agent cannot orbit a live viewport, inspecting one or two stills often misses mid-swing wrist breaks, knee flips, or hovering rear ankles. Every `ob64_anim verify` run produces machine-readable `verify.json` plus three visual diagnostic sheets:
1. **`diagnostic-telemetry.png`:** Per-action time-series plots of Head Z (bob rhythm), Left/Right Toe Z (alternating foot lifts and plants), and maximum per-frame limb pole-vector angle jump (immediately highlighting sudden knee/elbow pops).
2. **`diagnostic-filmstrip.jpg`:** Dense dual-camera (`Player_Left` and `Enemy_Right`) horizontal pose strips showing the full silhouette arc of key combat actions at a glance.
3. **`diagnostic-grips.jpg`:** Auto-cropped close-ups centered on the evaluated 3D weapon grip across four key beats so hand wrap, finger curl, and wrist angle are unmistakable.

## 7. Optional External Tools Evaluated (Not Required for Core Pipeline)

The repository pipeline above is completely self-contained and free. Two optional external tools can accelerate specific workflows if a contributor wants to install them locally:

- **Local Text-to-Motion AI (HY-Motion-1.0 / MotionGPT / MDM):** Useful for blocking unusual creature or martial-arts actions when no CC0 donor exists. Hardware note: an 11 GB Pascal GPU (such as a GTX 1080 Ti, `sm_61`) can run smaller diffusion models (like MDM or MotionDiffuse on FP32) slowly, while newer BF16/FlashAttention models (HY-Motion-1.0) require newer Ampere/Ada GPUs (`sm_80+`) or CPU/cloud offload. For standard OB64 classes, curated CC0 donor libraries (`Quaternius`, `KayKit`, `Bandai Namco Research Motiondataset`, `CMU MoCap`) are faster, cleaner, and have zero licensing ambiguity.
- **Cascadeur (Physics-Assisted Keyframing):** Offers excellent automated ballistic arcs and center-of-mass balance for heavy leaps and falls, but its GUI-centric workflow and paid batch/CLI licensing make it a manual side-tool rather than a headless CI dependency. Export FBX from Cascadeur and feed it into `ob64_anim sample-donor` if you choose to author a hero move there.
