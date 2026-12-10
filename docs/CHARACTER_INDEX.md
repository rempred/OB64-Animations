# OB64 Animations Character Index

This index tracks every published combat class pack in the repository and summarizes design notes from historical experiments.

## Published Classes

### 1. Dragon Rider (`Dragon-Rider/`)
- **Status:** Published and verified (v1 reference pack, upgraded with native 60 fps WebMs and consolidated single multi-scene `.blend`)
- **Canvas and Anchor:** `104 x 96`, anchor `(50, 75)`
- **Coverage:** 17 sequences (34 player/enemy entries, 136 tracks, 34 native WebMs) covering core fixed combat motions plus Action `40` (`Crimson Note` / `T2 Breath`, donor pose `42`).
- **Equipment Tracks:** Body + `Leaf_Spear` (retail spear items `73, 74, 77-87`), `Bronze_Partisan` (`75`), `Tide_Trident` (`76`).
- **Blender Source:** `Blender-Sources/Dragon-Rider/Dragon-Rider.blend` (11 consolidated scenes `01_Idle` through `11_Breath_Attack`, with packed textures, jaw repair, breath VFX, grip-slide shape-key drivers, and petrification materials intact, and 790k unused original/mannequin vertices purged).
- **Special Notes:** First interchangeable-weapon pack in OB64-Animations; includes dragon jaw repair in `11_Breath_Attack` and rider grip-slide shape keys in `05_Guard`.

### 2. Crone (`Crone/`)
- **Status:** Published and verified (upgraded with native 60 fps WebMs and class `README.md`)
- **Canvas and Anchor:** `96 x 88`, anchor `(48, 74)`
- **Coverage:** 26 sequences (52 player/enemy entries, 104 tracks, 52 native WebMs) covering full fixed combat motions plus Action `47` (`[Elemental Magic]` / `Spell Cast`, folder `40-Spell-cast`).
- **Equipment Tracks:** Body + `Gnarled_Staff` (retail staff items `113-126`).
- **Blender Source:** `Blender-Sources/Crone/Griselda-Crone-r05.blend` (single multi-action `.blend` with silver hair and revised shoulder cloak).
- **Special Notes:** First class built around the single multi-action `.blend` + fast C++ software rasterizer workflow.

### 3. Ronin (`Ronin/`)
- **Status:** Published and verified (reference architecture for `ob64_anim`)
- **Canvas and Anchor:** `112 x 104`, anchor `(56, 83)`
- **Coverage:** 28 sequences (56 player/enemy entries, 112 tracks, 56 native WebMs) at 9-20 pose density, covering full fixed combat motions plus Action `4` (`Slash` normal and blocked variants, donor poses `40`/`41`) and Action `17` (`Sonic Boom` / rear-row `Double X Slash`, donor pose `42`).
- **Equipment Tracks:** Body + `Katana` (retail sword items `1-47`).
- **Blender Source:** `Blender-Sources/Ronin/Ironclad-Ronin-r10.blend` + `Blender-Sources/Ronin/class-config.json` (single multi-action `.blend` with camera-driven Player Blue / Enemy Red textures, Quaternius CC0 *LowPoly Animated Knight* donor-adapted two-handed katana Advance, revised trailing-foot extension, and embedded `sequence_recipe`).
- **Special Notes:** Sets the quality baseline for all future classes: 9-20 pose density, donor-adapted locomotion, evaluated finger-wrap grip checks, camera-driven faction colors, and native lossless 60 fps WebMs.

## Historical Local WIP Concepts (Not Yet Published)

Early prototyping threads explored three additional custom classes before the shared `ob64_anim` pipeline was standardized. They are not published in this repository yet, and their lessons directly shaped `tools/ob64_anim`:
- **Giant (`Giant`):** Tested oversized canvas framing and heavy two-handed club swings; motivated auto-framed 1080p previews so tall/wide silhouettes never clip fixed margins.
- **Death Knight (`Death Knight`):** Tested heavy armored cape and dark-knight poise; motivated forbidden-zone weight zeroing on rigid pauldrons/helmets and deterministic spring cloaks (`ob64_anim.spring`).
- **Warlord (`Warlord`):** Tested dual-weapon / polearm switching and command stances; motivated the generalized `class-config.json` schema and canonical humanoid rig contract.
