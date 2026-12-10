# <Class Name>

Custom combat sprite pack for the Lordly Caliber editor. Choose the destination class in the editor.

- **Download:** [<Class-Folder>.zip](../downloads/<Class-Folder>.zip)
- **Canvas:** `<W> x <H>` transparent RGBA PNGs (binary alpha)
- **Anchor:** `(<ox>, <oy>)` measured from the top-left corner
- **Timing:** Exact 60 Hz frame holds in every `Timed.zip` and lossless 60 fps `Player_Left.webm` / `Enemy_Right.webm` previews in every numbered sequence folder
- **Blender Source:** [<Class-Source>.blend](../Blender-Sources/<Class-Folder>/<Class-Source>.blend) (Git LFS)

## Included Sequences

- **Fixed combat motions:** Idle (`00`), Idle variations (`01`-`04`), Advance (`05`), Battle-end stances (`08`, `36`), Return to formation (`11`, `12`), Hit / Special hit & recoveries (`17`, `18`, `25`, `26`), Guard & recovery (`21`, `22`), Dodge & recovery (`23`, `24`), Death (`29`), Status states & recoveries (`32`-`35`, `38`, `39`).
- **Authored attacks:**
  - Action `<ID>` (`<Action Name>`): folder `<selector>-<Label>` (normal and optional blocked variant).

## Equipment Tracks

- **Body:** weapon-free character track with preserved hand grips.
- **<Weapon Style>:** mapped to retail item IDs `<start>-<end>` (all appearances sharing this weapon family slot).

## Credits and Attribution

- Base character and equipment model: `<author / generator and license>`
- Locomotion donor motion (if adapted): `<pack name, author, and CC0/license URL>`
