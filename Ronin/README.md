# Ronin

[Download the Ronin class ZIP](https://raw.githubusercontent.com/rempred/OB64-Animations/main/downloads/Ronin.zip). Extract it to get the `Ronin` folder with `class-animations.json` and all 28 numbered sequence folders.

Each sequence provides both combat camera angles (`Player_Left` and `Enemy_Right`) on a `112 x 104` transparent RGBA canvas with an anchor at `(56, 83)` measured from the top left. The index has 56 entries across 25 fixed combat motions and 3 authored katana attacks, rendered at 9 to 20 poses per sequence with exact 60 Hz frame holds:

- **Action 4 (Slash, normal):** `40-Katana-chop-slash`
- **Action 4 (Slash, blocked):** `41-Katana-chop-blocked` (`blocked: true`)
- **Action 17 (Sonic Boom / Rear-row Double X Slash):** `42-Double-X-slash`

Every numbered sequence folder includes native-resolution lossless 60 fps `Player_Left.webm` and `Enemy_Right.webm` previews (body and katana composited at `112 x 104`, one video frame per 60 Hz game tick), alongside the separate `Body` and `Katana` loose PNGs and `Timed.zip` tracks.

| Weapon drawing | Retail item IDs |
| --- | --- |
| Katana | 1-47 (all swords sharing the sword appearance family) |

## Blender Source

The editable multi-action source file is [Ironclad-Ronin-r10.blend](../Blender-Sources/Ronin/Ironclad-Ronin-r10.blend) (stored in Git LFS), paired with [class-config.json](../Blender-Sources/Ronin/class-config.json). It includes the camera-driven Player Blue / Enemy Red faction shader, two-handed katana charge, and revised trailing-foot extension.

## Credits

The armored Ronin and katana were authored from custom Meshy models. The `05-Advance` charge adapts the sword run from Quaternius's CC0 asset pack, [LowPoly Animated Knight](https://quaternius.itch.io/lowpoly-animated-knight).
