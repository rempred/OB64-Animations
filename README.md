# OB64 Animations

Combat sprite packs and a self-contained headless Blender animation pipeline for Ogre Battle 64 (OB64) and the Lordly Caliber editor. Choose the destination class in the editor; any pack can supply artwork for a new class or replace an existing class.

## Published Class Packs

| Class | Download | Canvas & Anchor | Sequences | Equipment | Blender Source (Git LFS) |
| --- | --- | --- | --- | --- | --- |
| [Dragon Rider](Dragon-Rider/README.md) | [Dragon-Rider.zip](downloads/Dragon-Rider.zip) | 104 x 96, anchor (50, 75) | 17 motions & T2 Breath (34 entries, 136 tracks) | Body + Leaf Spear, Bronze Partisan, Tide Trident (spear items 73-87) | [Dragon-Rider.blend](Blender-Sources/Dragon-Rider/Dragon-Rider.blend) (11 consolidated scenes) |
| [Crone](Crone/README.md) | [Crone.zip](downloads/Crone.zip) | 96 x 88, anchor (48, 74) | 26 motions & Spell Cast (52 entries, 104 tracks) | Body + Gnarled Staff (staff items 113-126) | [Griselda-Crone-r05.blend](Blender-Sources/Crone/Griselda-Crone-r05.blend) |
| [Ronin](Ronin/README.md) | [Ronin.zip](downloads/Ronin.zip) | 112 x 104, anchor (56, 83) | 28 motions, Slash, Blocked Slash & Double X Slash (56 entries, 112 tracks) | Body + Katana (sword items 1-47) | [Ironclad-Ronin-r10.blend](Blender-Sources/Ronin/Ironclad-Ronin-r10.blend) |

## For Players and Modders

### Import a class pack
1. Download a class ZIP from [downloads/](downloads/) and extract it.
2. In Lordly Caliber, select the target class and import `class-animations.json` from the extracted class folder. Keep the numbered sequence folders beside `class-animations.json` so all relative track paths resolve.

### Preview an animation
Every numbered sequence folder in all three packs (`Dragon-Rider`, `Crone`, and `Ronin`) includes native-resolution lossless 60 fps WebM previews named `Player_Left.webm` and `Enemy_Right.webm`. Each video composites the body and default weapon on the exact game canvas with one video frame per 60 Hz game tick. Enable loop/repeat in your media player on `00-Idle` or `05-Advance` to check cyclic playback.

### Import a single track by hand
1. Open the desired numbered sequence folder, pick `Player_Left` or `Enemy_Right`, and pick `Body` or one weapon folder.
2. Import `Timed.zip` to load frames, exact 60 Hz durations, and the anchor in one step. Alternatively, select the numbered PNGs (`001.png`, `002.png`, ...) together and set the anchor listed in the class README.
3. Keep matching anchors and timing across body and weapon tracks. Note that individual-PNG import can round odd holds to 30 Hz preview steps and merge identical adjacent frames; `Timed.zip` preserves exact 60 Hz holds.

## For Contributors and AI Agents

If you clone or fork this repository to revise an existing class or build a new OB64 class from scratch, the full headless Blender pipeline, reference data, and agent instructions are ready in the repository:

1. **Pull Git LFS `.blend` sources:**
   ```bash
   git lfs install
   git lfs pull
   ```
2. **Install Python dependencies and verify your environment:**
   ```bash
   pip install pillow
   PYTHONPATH=tools python -m ob64_anim doctor
   ```
   (Optional: run `pip install -e .` to install the `ob64-anim` console command.)
3. **Validate all published packs:**
   ```bash
   PYTHONPATH=tools python -m ob64_anim validate --all
   ```
4. **Read the agent handbook and guides:**
   - [AGENTS.md](AGENTS.md) (authoring rules, CLI workflow, and publishing contract)
   - [docs/BLENDER_WORKFLOW.md](docs/BLENDER_WORKFLOW.md) (headless Blender 5.x workflow)
   - [docs/OB64_COMBAT_SPEC.md](docs/OB64_COMBAT_SPEC.md) (sprite format, fixed motions, 158 combat actions, and links to [reference/OB64_CLASS_ROUTES.csv](reference/OB64_CLASS_ROUTES.csv) and [reference/OB64_POSE_PROGRAMS.csv](reference/OB64_POSE_PROGRAMS.csv))
   - [docs/HEADLESS_BLENDER_METHODS.md](docs/HEADLESS_BLENDER_METHODS.md) (rigging, Meshy mesh prep, secondary motion springs, fast C++ / EEVEE rendering, and Agent Motion Diagnostic Sheets)
   - [docs/DONOR_LIBRARY.md](docs/DONOR_LIBRARY.md) (CC0 motion packs and `tools/fetch_donors.py`)
   - [templates/new-class/QUICKSTART.md](templates/new-class/QUICKSTART.md) (step-by-step starter template for a new class)
