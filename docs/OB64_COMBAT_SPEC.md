# OB64 Combat Sprite Specifications and Sequence Catalog

**Target:** Ogre Battle 64 (US Rev 0) combat-unit body and equipment animations for the Lordly Caliber editor. Use this reference to pick a donor class, size the sprite canvas, set anchor registration, map weapon appearance slots, and look up fixed motion slots and combat action IDs.

## 1. Interchangeable Weapons and Dual-Layer Tracks

For an equipable weapon:
- Animate the character with the weapon attached to the grip control so hands, wrists, arms, and body respond naturally to its weight.
- Render the **body track** with every weapon mesh hidden, preserving the closed hand, wrist rotation, grip slide, and arm posture.
- Render each **weapon style** as its own aligned transparent track for **every sequence and both combat camera views** (`Player_Left` and `Enemy_Right`), including Idle, Return, Death, and status reactions.
- Every layer for a given entry must share identical frame order, exact 60 Hz holds, canvas size, pixel scale, and top-left anchor.
- When `behind` is `false` (weapon draws over the body), remove every weapon pixel occluded by the posed body, hand, sleeve, or mount using either the C++ dual-layer z-buffer rasterizer (`--backend raster`) or Blender EEVEE Next Holdout occluders (`--backend eevee`). Leave transparent space when a weapon is completely hidden behind the body.
- In retail native descriptors, the body uses selection policy `0` and equipment uses selection policy `1`, indexed by the weapon family's equipment-art ordinal (not the raw inventory item ID or pose selector). In `class-animations.json`, list all numeric retail `items` belonging to each artwork style so Lordly Caliber maps every item in that slot automatically.

## 2. Format, Dimensions, Colors, Registration, and Timing

| Parameter | Retail Behavior and Editor Rules | Published Pack Standard |
|---|---|---|
| Image format | Native pose programs combine ordered sprite layers with signed offsets, flags, and scale. | Transparent RGBA sRGB PNGs with binary alpha (alpha values strictly `0` or `255`, zero semi-transparent fringe) on one shared canvas per class. |
| Width and height | Observed retail corpus pieces span 1 to 360 px wide and 1 to 296 px tall across unit classes and effects. | Pick one shared canvas per class that fits Idle, Advance, Attacks, and Death with zero clipping: Dragon Rider `104 x 96`, Crone `96 x 88`, Ronin `112 x 104`. |
| Pose density | Classic sprite programs vary widely by motion. | Author **9 to 20 distinct pose samples** per combat sequence (matching Ronin r10) so motion reads smoothly at 60 Hz without robotic 3-frame snapping. |
| Faction colors | Retail sprites swap blue (player) and red (enemy) palettes across combat sides. | Author distinct `Player_Left` (blue) and `Enemy_Right` (red) textures using retail OB64 color ramps (`tools/ob64_anim/faction.py`), wired to a camera-driven shader inside the `.blend`. |
| Color precision | Retail uses CI8 (256-entry RGBA5551 palettes) and whole-animation replacement encodes 5-bit-per-channel color plus alpha. | Keep crisp, saturated, readable contrast on thin features (blade edges, spear hafts, eyes) and inspect at 1x native size without anti-aliased alpha halos. |
| Registration (anchor) | Native layers carry signed top-left offsets; loose PNG imports default to bottom-center. | Use one constant top-left pixel anchor `(ox, oy)` across every track and camera view in a class: Dragon Rider `(50, 75)`, Crone `(48, 74)`, Ronin `(56, 83)`. Never trim individual frames differently. |
| Timing | Pack clock is 60 ticks/sec. Loose PNG import rounds cumulative time to 30 Hz steps and can merge identical adjacent frames. | Ship `Timed.zip` (`lordly-frame-sequence` v1) with exact 60 Hz integer `durationTicks` and contiguous `startTick`, alongside loose PNGs `001.png`, `002.png`, ... |

### Editor Import Limits and Handoff Contract

Lordly Caliber enforces these hard ceilings (mirrored in `tools/ob64_anim/validate_importer.py`):
- Maximum canvas dimension: `4096 x 4096`
- Maximum individual frame pixels: `4,194,304`
- Maximum loose PNG count per import: `1,024`
- Maximum cumulative pixel budget per track: `64 Mi-pixels` (`67,108,864`)

Every `Timed.zip` must contain `animation.json` at its root (`format: "lordly-frame-sequence"`, `version: 1`, `framesPerSecond: 60`, `totalTicks`, `width`, `height`, `origin: {"x": ox, "y": oy}`, and ordered `frames` with `file`, contiguous `startTick`, and positive integer `durationTicks`) plus the exact PNG files matching the loose siblings on disk.

Every numbered sequence folder in a public pack must also contain lossless native-resolution 60 fps VP9 RGB previews named `Player_Left.webm` and `Enemy_Right.webm` (compositing body + default weapon on `#26282e`, one video frame per 60 Hz tick).

## 3. Looking Up Donor Sequences

1. **Fixed combat motions:** Use the decimal fixed-selector table in Section 4 below.
2. **Class attacks:** Find the gameplay **action ID** in Section 5, then inspect [../reference/OB64_CLASS_ROUTES.csv](../reference/OB64_CLASS_ROUTES.csv) for your donor class and variant. Each row reports the pose selector, program ID, front/middle/rear assignment, raw mode (`0`/`1` = Normal lane, `2` = Blocked lane), resolution status, and known composite dimensions and origin. Note that an attacker's Blocked lane and a defender's Guard reaction are separate targets.
3. **Retail pose timelines:** Look up the program ID (or descriptor plus selector) in [../reference/OB64_POSE_PROGRAMS.csv](../reference/OB64_POSE_PROGRAMS.csv) to read the exact retail frame tokens and tick holds.

The US Rev 0 reference CSVs index all 6,515 decoded body pose programs across 166 descriptor slots and 2,808 default class/action/variant/mode routes (2,712 resolved logical sequences and 96 unresolved route records).

## 4. Fixed Combat Motions (Decimal Selectors)

| Slot | Motion | Slot | Motion |
|---:|---|---:|---|
| 0 | Idle | 20 | Unidentified |
| 1 | Idle variation 1 | 21 | Guard |
| 2 | Idle variation 2 | 22 | Recover from guard |
| 3 | Idle variation 3 | 23 | Dodge |
| 4 | Idle variation 4 | 24 | Recover from dodge |
| 5 | Advance | 25 | Special hit / recoil |
| 6 | Unidentified | 26 | Recover from special hit |
| 7 | Unidentified | 27 | Unidentified |
| 8 | Battle-end stance | 28 | Unidentified |
| 9 | Unidentified | 29 | Death |
| 10 | Unidentified | 30 | Unidentified |
| 11 | Return to formation | 31 | Unidentified |
| 12 | Finish returning | 32 | Paralysis |
| 13 | Unidentified | 33 | Recover from paralysis |
| 14 | Unidentified | 34 | Sleep |
| 15 | Unidentified | 35 | Wake up |
| 16 | Unidentified | 36 | Alternate battle-end stance |
| 17 | Hit / recoil | 37 | Unidentified |
| 18 | Recover from hit | 38 | Petrification |
| 19 | Unidentified | 39 | Recover from petrification |

## 5. Combat Action Catalog (Gameplay Action IDs)

Action IDs below are gameplay action IDs used in `class-animations.json` (`"attack": <ID>`). Entries marked `(mapped)` appear in the US Rev 0 corpus default-route table; repeated names occur because multiple distinct game IDs share a label.

| ID | Action | ID | Action | ID | Action |
|---:|---|---:|---|---:|---|
| 1 | Thrust (mapped) | 54 | [Elemental Magic] (mapped) | 107 | Deep Sleep |
| 2 | Peck (mapped) | 55 | Lightning | 108 | Deep Sleep |
| 3 | Pierce (mapped) | 56 | Lightning | 109 | Deep Sleep |
| 4 | Slash (mapped) | 57 | Thunder Flare | 110 | Plasma Ball |
| 5 | Cleave (mapped) | 58 | Thunder Flare | 111 | Plasma Ball |
| 6 | Rend (mapped) | 59 | Shock Bolt | 112 | Plasma Storm |
| 7 | Claw (mapped) | 60 | Thunderbird | 113 | Plasma Storm |
| 8 | Bite (mapped) | 61 | Thunderbird | 114 | Bind Flare |
| 9 | Strike (mapped) | 62 | Thunderbird | 115 | Bind Flare |
| 10 | Crush (mapped) | 63 | Fireball | 116 | Bind Flare |
| 11 | Smash (mapped) | 64 | Fireball | 117 | Lava Shot (mapped) |
| 12 | Lash (mapped) | 65 | Fire Storm | 118 | Lava Shot |
| 13 | Pull Strings (mapped) | 66 | Fire Storm | 119 | Lava Flow (mapped) |
| 14 | Shoot (mapped) | 67 | Ray of Paralysis | 120 | Lava Flow (mapped) |
| 15 | Take a Peek (mapped) | 68 | Salamander | 121 | Poison Plant |
| 16 | Flip Over (mapped) | 69 | Salamander | 122 | Poison Plant |
| 17 | Sonic Boom (mapped) | 70 | Salamander | 123 | Poison Plant |
| 18 | Wind Shot (mapped) | 71 | Acid Vapor | 124 | Clay Assault |
| 19 | Thunder Arrow (mapped) | 72 | Acid Vapor | 125 | Clay Assault (mapped) |
| 20 | Wind Storm (mapped) | 73 | Crag Press | 126 | Blue Spiral |
| 21 | Mesmerize (mapped) | 74 | Crag Press | 127 | Blue Spiral (mapped) |
| 22 | Life Drain (mapped) | 75 | Poison Cloud | 128 | Poison Lime |
| 23 | Throw a Kiss (mapped) | 76 | Gnome | 129 | Poison Lime |
| 24 | Throw a Kiss (mapped) | 77 | Gnome | 130 | Poison Lime |
| 25 | Gaze of Terror (mapped) | 78 | Gnome | 131 | Infest (mapped) |
| 26 | Pumpkin Smash (mapped) | 79 | Ice Blast | 132 | Infest (mapped) |
| 27 | Pumpkin Shower (mapped) | 80 | Ice Blast | 133 | Inferno |
| 28 | Banish (mapped) | 81 | Ice Field | 134 | Inferno |
| 29 | Jihad (mapped) | 82 | Ice Field | 135 | Black Breeze |
| 30 | Magic Missile (mapped) | 83 | Slumber Mist | 136 | Black Breeze |
| 31 | Abyss (mapped) | 84 | Fenrir | 137 | Black Breeze |
| 32 | Lightning Breath (mapped) | 85 | Fenrir | 138 | Dark Blaze (mapped) |
| 33 | Fire Breath (mapped) | 86 | Fenrir | 139 | Dark Blaze |
| 34 | Acid Breath (mapped) | 87 | Healing | 140 | Dark Flame |
| 35 | Breath of Cold (mapped) | 88 | Healing | 141 | Dark Flame |
| 36 | Sacred Breath (mapped) | 89 | Healing Plus | 142 | Doom |
| 37 | Rotten Breath (mapped) | 90 | Healing Plus | 143 | Doom |
| 38 | Petrify (mapped) | 91 | Word of Pain | 144 | Doom |
| 39 | Radiant Gale (mapped) | 92 | Word of Pain | 145 | [Elemental Magic] (mapped) |
| 40 | Crimson Note (mapped) | 93 | Dark Quest | 146 | Sonic Blast |
| 41 | Earthquake (mapped) | 94 | Dark Quest | 147 | Wind Blast |
| 42 | Clear Disaster (mapped) | 95 | Nightmare | 148 | Fire Blast |
| 43 | Divine Ray (mapped) | 96 | Dark Lore | 149 | Earth Blast |
| 44 | Evil Dead (mapped) | 97 | Dark Lore (mapped) | 150 | Aqua Blast |
| 45 | [Elemental Magic] (mapped) | 98 | Dark Lore | 151 | Holy Blast |
| 46 | [Elemental Magic] (mapped) | 99 | Tempest | 152 | Dark Blast |
| 47 | [Elemental Magic] (mapped) | 100 | Annihilation | 153 | Sonic Blade (mapped) |
| 48 | [Elemental Magic] | 101 | Meteor Strike | 154 | Ignis Fatuus |
| 49 | Evocation (mapped) | 102 | White Mute | 155 | Ignis Fatuus |
| 50 | Ninja Art (mapped) | 103 | Ionosphere | 156 | Ignis Fatuus |
| 51 | [Elemental Magic] (mapped) | 104 | Ionosphere | 157 | Mirage Slash (mapped) |
| 52 | [Elemental Magic] (mapped) | 105 | Atmosphere | 158 | Fatal Dance (mapped) |
| 53 | [Elemental Magic] (mapped) | 106 | Atmosphere |  |  |

For public class-pack structure, indexing, and validation rules, see [../AGENTS.md](../AGENTS.md).
