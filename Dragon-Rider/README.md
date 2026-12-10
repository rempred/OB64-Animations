# Dragon Rider

[Download the Dragon Rider class ZIP](https://raw.githubusercontent.com/rempred/OB64-Animations/main/downloads/Dragon-Rider.zip). Extract it to get the `Dragon-Rider` folder with `class-animations.json` and all 17 numbered sequence folders.

Each sequence has a player rear-quarter view (`Player_Left`) and an enemy front-quarter view (`Enemy_Right`). Both use a `104 x 96` canvas with an anchor at `(50, 75)` from the top left. The index has 34 entries. Idle and Advance loop. Each reaction and recovery plays separately. T2 Breath uses gameplay attack 40 and folder `42-T2-Breath` (donor pose 42).

Every numbered sequence folder includes native-resolution lossless 60 fps `Player_Left.webm` and `Enemy_Right.webm` previews (body and Leaf Spear composited at `104 x 96`, one video frame per 60 Hz game tick). The `Body` track contains the mounted rider and dragon; draw one matching spear track over it. All four tracks are available as numbered PNGs and individual `Timed.zip` files.

| Weapon drawing | Retail item IDs |
| --- | --- |
| Leaf Spear | 73, 74, 77-87 |
| Bronze Partisan | 75 |
| Tide Trident | 76 |

## Blender Source

All 11 action scenes (`01_Idle` through `11_Breath_Attack`) are consolidated in [Dragon-Rider.blend](../Blender-Sources/Dragon-Rider/Dragon-Rider.blend) (stored in Git LFS) with packed textures, jaw repair, breath VFX, grip-slide shape-key drivers, and petrification materials preserved.

## Credits

The rider and dragon were rendered from the Dragonwing Adventurer and Fiery Dragon King models created with Meshy. The mounted gait adapts the T-Rex run from Quaternius's CC0 asset pack, [Animated LowPoly Dinosaurs](https://quaternius.itch.io/animated-lowpoly-dinosaurs).
