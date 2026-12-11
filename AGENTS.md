# OB64 Animations Agent Handbook

This repository holds both the published Ogre Battle 64 (OB64) combat sprite packs for the Lordly Caliber editor and the complete headless Blender authoring, verification, preview, and packaging pipeline (`tools/ob64_anim`). Anyone who clones or forks this repository can author new class animations or revise existing classes from start to finish without external logs or machine-specific paths.

## 1. Quickstart for a Fresh Clone or Fork

1. Install prerequisites:
   - Blender 5.x (headless CLI; Blender bundles Python and NumPy)
   - Python 3.10+ with Pillow (`pip install pillow`; optional `pip install -e .` from the repo root to expose `ob64-anim`)
   - FFmpeg and FFprobe with `libvpx-vp9` and `libx264`
   - Git LFS (`git lfs pull` to download the `.blend` files under `Blender-Sources/`)
   - Optional: a C++20 compiler (`cl` via Visual Studio Build Tools on Windows, or `g++`/`clang++` on Linux/macOS) for fast C++ rasterization (otherwise a pure-NumPy fallback runs automatically), plus Node.js and Chrome/Edge for headless `Review.html` playback checks.
2. Run the environment preflight check from the repository root:
   ```bash
   PYTHONPATH=tools python -m ob64_anim doctor
   ```
3. Validate all published class archives:
   ```bash
   PYTHONPATH=tools python -m ob64_anim validate --all
   ```

## 2. Core Authoring Rules

Follow these standards on every new class or revision:

- **Headless Blender CLI only:** Always run Blender in background mode with explicit input and output paths (`blender -b <in.blend> -t 4 --python-exit-code 1 --python <script.py> -- <args>`). Never take over an interactive Blender session. Save each authoring revision to its own working file inside a gitignored `_work/` directory.
- **Single multi-action `.blend` per class:** Store all actions for a class inside one self-contained `.blend` file under `Blender-Sources/<Class>/` with all textures packed (`bpy.ops.file.pack_all()`), unused mesh datablocks and images purged, and a class `class-config.json` alongside it. Do not publish separate per-action `.blend` duplicates.
- **Analytical smooth-ramp skinning (never tear meshes):** Keep the character mesh intact and compute smooth cubic-Hermite weight maps (`ob64_anim.mesh_prep.smooth_ramp`, `segment_distance`, `assign_analytical_weights_in_blender`) with uniform rigid locks (`lock_rigid_plate_weights_in_blender`) on helmets, cuirasses, shields, and plates. Do not delete faces across seams or rely on raw `ARMATURE_AUTO` cage weights when analytical skinning is possible.
- **World-space 2-bone analytical IK (never blind FK Euler poses):** Author poses in world space using `ob64_anim.ik` (`solve_pinned_leg`, `weapon_world_transform`, `solve_weapon_arm`, `distribute_arm_twist`, `interp_world_transform`, `apply_world_transforms_in_blender`) so boots stay pinned to the floor, swords travel along true 3D cutting planes with zero grip gap, and shoulders/pauldrons roll cleanly without collapsing.
- **Core Motion Proof before full 28-action expansion:** Prove `00-Idle`, `05-Advance`, and the primary attack (`40-*`) at 1080p first (inspecting close-up armor deformation, planted foot contact, and full-frame motion arcs) before authoring the remaining 25+ sequences.
- **Two-stage 1080p-first review gate:** Author and visually approve silhouette, stride, foot contact, weapon grip, and combat cadence in auto-framed 1080p 60 fps review MP4s and Agent Motion Diagnostic Sheets **before** generating or publishing downscaled pixel-art sprites and class ZIPs.
- **Donor foot-IK locomotion:** Never hand-synthesize human walk or run cycles from pure math or crude FK scalar angles when a CC0 donor motion exists. Sample a curated CC0 donor with `ob64_anim sample-donor` (see [docs/DONOR_LIBRARY.md](docs/DONOR_LIBRARY.md) and `tools/fetch_donors.py`) and retarget via `ob64_anim.ik.solve_donor_run_leg_foot()` (pinned stance progression, heel/toe contact roll, and rear-ankle extension) with asymmetric OB64 holds.
- **9-20 pose density with authentic OB64 timing:** Author 9 to 20 distinct stepped pose samples per combat sequence (matching the Ronin r10 standard) using real anticipation holds, 1-to-2 tick fast impact frames, and heavy recovery settle rather than uniform smoothstep blends.
- **Camera-driven faction colors:** Give every combat class distinct player (blue) and enemy (red) faction palettes driven automatically by `scene.camera["enemy_palette"]` (`0` for `Player_Left`, `1` for `Enemy_Right`) using `ob64_anim.faction`. Pack both textures inside the `.blend` file so switching cameras updates colors with zero external image paths.
- **No metric theater (inspect the Timelapse Skeleton view):** Run `ob64_anim verify` on every revision, but treat `passed: true` as a minimum floor, never proof of good animation. Inspect **`diagnostic-chronophoto.png`** (3-view time-colored Timelapse Skeleton + 3D motion trails) alongside close-ups and dense frame strips to catch linear robotic spacing, dead statue holds (`frozen_hold_ticks`), stiff upper bodies (`upper_body_travel`), missing kinetic-chain overlap, foot skating, and shoulder/pauldron folding before presenting work.
- **Windows-safe file writes:** Never stage files in a system temp directory and move them across directories with `Path.replace()`, which can transfer restrictive sandbox ACLs on Windows. Always use `ob64_anim.env.safe_copy_file()` or `safe_write_bytes()`.
- **Zero machine-specific paths:** Never commit absolute user home directories (such as `C:\Users\...`), temp paths, or private notes into scripts, manifests, or docs. Resolve all paths relative to the repository root or CLI arguments.

## 3. Standard CLI Workflow (`ob64_anim`)

All pipeline stages share one CLI (`PYTHONPATH=tools python -m ob64_anim <command>`):

| Step | Command | Output |
|---|---|---|
| Preflight | `python -m ob64_anim doctor` | Verifies Blender, Pillow, FFmpeg/FFprobe, C++ rasterizer, Git LFS, and workspace I/O |
| Donor sampling | `python -m ob64_anim sample-donor --donor <donor.blend> --armature <rig> --action <act> --preset <preset> --out <out.json>` | World-space donor bone tracks for retargeting |
| Render plates | `python -m ob64_anim render --blend <class.blend> --config <class-config.json> --out <_work/render> --backend raster` | Dual-layer body + occluded equipment RGBA plates (`plates/`) + `metrics.json` (use `--backend eevee` for native Blender EEVEE Next Holdout VFX) |
| Verify geometry | `python -m ob64_anim verify --blend <class.blend> --config <class-config.json> --plates <_work/render/plates> --out <_work/verify>` | `verification_report.json` + `diagnostic-chronophoto.png` (3-view Timelapse Skeleton), `diagnostic-strain.png` (edge-strain heatmap + anti-waddle/weapon-carry guardrails), `diagnostic-onionskin.png` (rendered armor overlay + worst-strain close-up), `diagnostic-telemetry.png`, `diagnostic-filmstrip.jpg`, and `diagnostic-grips.jpg` |
| 1080p review | `python -m ob64_anim preview --plates <_work/render/plates> --metrics <_work/render/metrics.json> --config <class-config.json> --out <_work/review>` | Auto-framed 1080p 60 fps `Player_Left`, `Enemy_Right`, and side-by-side MP4s |
| Pack class | `python -m ob64_anim pack --plates <_work/render/plates> --metrics <_work/render/metrics.json> --config <class-config.json> --class-dir <Class> --download downloads/<Class>.zip --review-html <_work/Review.html>` | Pixel-art PNGs, `Timed.zip` tracks, `class-animations.json`, lossless 60 fps WebMs, offline `Review.html`, and validated class ZIP |
| Refresh WebMs & ZIP | `python -m ob64_anim refresh-webms --class-dir <Class> --download downloads/<Class>.zip` | Regenerates byte-exact lossless VP9 RGB `Player_Left.webm` / `Enemy_Right.webm` and rebuilds the class ZIP without re-rendering Blender |
| Validate packs | `python -m ob64_anim validate --all` | Runs isolated-extraction importer parity checks, pixel-exact WebM decode checks, and optional C++ Lordly Caliber native importer checks |

## 4. Publishing a Class Animation Pack

Every published class under `<Class>/` and `downloads/<Class>.zip` must satisfy this contract (verified automatically by `ob64_anim validate`):

### Class Index (`class-animations.json`)
- Place `class-animations.json` at `<Class>/class-animations.json` with `format: "lordly-class-animations"`, `version: 1`, and a `sequences` array. Keep the index independent of any destination class ID, descriptor, or installation path.
- Emit one entry per authored action, side, and mode. Set exactly one of `motion` (retail fixed pose selector, decimal) or `attack` (gameplay action ID from [docs/OB64_COMBAT_SPEC.md](docs/OB64_COMBAT_SPEC.md) and [reference/OB64_CLASS_ROUTES.csv](reference/OB64_CLASS_ROUTES.csv)).
- Use `side: "player"` for `Player_Left` and `side: "enemy"` for `Enemy_Right`. On attacks only, set `blocked: true` for a separately authored blocked variant; omit it or set `false` for normal playback. Give entry and recovery actions independent timelines. Set `loop` and `behind` as explicit booleans.
- Set `body` to the weapon-free body `Timed.zip`. List every equipable weapon style in `weapons` with `path` and disjoint numeric retail `items` covering every item in that equipment appearance slot. Use class-relative forward-slash paths.
- When `behind` is `false`, remove equipment pixels occluded by the posed body, hand, or mount while preserving the closed grip in the body track.

### Tracks, Loose PNGs, and Native WebM Previews
- Retain numbered sequence folders (`00-Idle/`, `05-Advance/`, etc.), loose transparent RGBA PNGs (`001.png`, `002.png`, ...), and each track's `Timed.zip` (`format: "lordly-frame-sequence"`, `version: 1`, `framesPerSecond: 60`, explicit integer `origin: {x, y}`, exact 60 Hz `durationTicks`, binary alpha with zero semi-transparent fringe pixels).
- All tracks in an entry (body plus every weapon style) must share identical canvas dimensions, origin, frame count, and holds. Preserve an occurrence when any layer changes, even if the body repeats.
- Place lossless native-resolution 60 fps VP9 RGB previews named `Player_Left.webm` and `Enemy_Right.webm` directly inside every numbered sequence folder (body + default weapon composited on `#26282e`, one video frame per 60 Hz tick). Include them in the downloadable class ZIP.
- Include a class-specific `<Class>/README.md` with canvas dimensions, anchor, sequence coverage, attack/weapon ID mappings, asset credits, and the relative download link.

### Archive and Git Hygiene
- Publish one downloadable ZIP at `downloads/<Class>.zip` with `<Class>/` as its single top-level directory. Every file inside the ZIP must be referenced by `class-animations.json`, a native `.webm` preview, or `README.md` (zero stale or temporary files).
- Track `Blender-Sources/**/*.blend` in Git LFS. Keep `_work/`, `_staging/`, `tools/ob64_anim/_build/`, `tools/native_validator/build/`, and downloaded donor packs out of git (enforced by `.gitignore`).

## 5. Reference Documents

- [docs/BLENDER_WORKFLOW.md](docs/BLENDER_WORKFLOW.md): Step-by-step headless Blender authoring and revision workflow.
- [docs/OB64_COMBAT_SPEC.md](docs/OB64_COMBAT_SPEC.md): Retail OB64 sprite format, fixed motion slots, 158-entry combat action catalog, interchangeable weapon rules, and importer ceilings.
- [docs/HEADLESS_BLENDER_METHODS.md](docs/HEADLESS_BLENDER_METHODS.md): Technical guide to headless rigging, Meshy cleanup, spring secondary motion, hybrid raster/EEVEE rendering, and Agent Motion Diagnostic Sheets.
- [docs/DONOR_LIBRARY.md](docs/DONOR_LIBRARY.md): Curated CC0 motion packs, bone-map presets, and `tools/fetch_donors.py`.
- [docs/CHARACTER_INDEX.md](docs/CHARACTER_INDEX.md): Inventory of published classes (`Dragon Rider`, `Crone`, `Ronin`) and historical WIP notes.
- [templates/new-class/QUICKSTART.md](templates/new-class/QUICKSTART.md): Starter checklist and config template for adding a brand-new class.
