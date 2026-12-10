# Crone

[Download the Crone class ZIP](https://raw.githubusercontent.com/rempred/OB64-Animations/main/downloads/Crone.zip). Extract it to get the `Crone` folder with `class-animations.json` and all 26 numbered sequence folders.

Each sequence provides both combat camera angles (`Player_Left` and `Enemy_Right`) on a `96 x 88` transparent RGBA canvas with an anchor at `(48, 74)` measured from the top left. The index has 52 entries across 25 fixed combat motions plus 1 authored spell attack with exact 60 Hz frame holds:

- **Action 47 (Elemental Magic / Spell Cast):** `40-Spell-cast`

Every numbered sequence folder includes native-resolution lossless 60 fps `Player_Left.webm` and `Enemy_Right.webm` previews (body and staff composited at `96 x 88`, one video frame per 60 Hz game tick), alongside the separate `Body` and `Gnarled_Staff` loose PNGs and `Timed.zip` tracks.

| Weapon drawing | Retail item IDs |
| --- | --- |
| Gnarled Staff | 113-126 (all staves sharing the staff appearance family) |

## Blender Source

The editable multi-action source file is [Griselda-Crone-r05.blend](../Blender-Sources/Crone/Griselda-Crone-r05.blend) (stored in Git LFS), including the silver hair and revised shoulder cloak.

## Credits

The Crone character and gnarled staff were authored from custom Meshy models.
