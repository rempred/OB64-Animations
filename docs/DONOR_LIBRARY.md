# Curated CC0 Donor Motion Library

Starting cyclic walks, runs, and core martial motions from real motion-captured or hand-animated CC0 donor rigs prevents the robotic sliding and awkward weight distribution common to pure math-scripted locomotion.

## 1. Curated Free / CC0 Packs

| Preset Key | Pack | License | Best For | Source |
|---|---|---|---|---|
| `quaternius_knight` | Quaternius LowPoly Animated Knight | CC0 1.0 | Sword runs (used as Advance donor for Ronin r10), heavy swings, shield blocks, hit reactions | https://quaternius.itch.io/lowpoly-animated-knight |
| `quaternius_ual` | Quaternius Universal Animation Library (UAL 1 & 2) | CC0 1.0 | Broad humanoid locomotion, idle breathing, dodges, spell casts, deaths, status recoveries | https://quaternius.com/packs/universalanimationlibrary.html |
| `kaykit` | KayKit Character Animations | CC0 1.0 | Crisp stylized combat readability (spears, staves, bows, two-handed axes) | https://kaylousberg.itch.io/kaykit-character-animations |
| `mixamo` | Mixamo (or CMU / Bandai Namco FBX retargets) | Varies (check source terms) | Realistic swordplay, martial stances, mounted weight shifts | https://www.mixamo.com/ |

## 2. Downloading Donor Packs Locally

Downloaded donor packs live in the gitignored `_donors/` folder so large third-party archives do not bloat the repository. Use `tools/fetch_donors.py` to list curated sources, download a pack, or verify an archive's SHA-256 checksum while preserving its `LICENSE` file:

```bash
python tools/fetch_donors.py --list
python tools/fetch_donors.py quaternius_knight --dest _donors
```

If an upstream host requires browser download (for example itch.io direct downloads), save the ZIP locally and extract it under `_donors/<preset>/` alongside its license text, then pass the `.blend` or `.fbx` to `ob64_anim sample-donor`.

## 3. Sampling Donor Bone Tracks Headlessly

Convert any donor rig action into a portable world-space JSON motion sample using the canonical OB64 humanoid bone map:

```bash
PYTHONPATH=tools python -m ob64_anim sample-donor \
  --donor _donors/quaternius_knight/Knight.blend \
  --armature CharacterArmature \
  --action Run \
  --preset quaternius_knight \
  --out _work/MyClass/donor_run.json
```

`sample-donor` evaluates the donor armature in headless Blender 5.x over its frame range and writes per-frame world positions, rotations, and bone vectors mapped to the canonical OB64 bone names (`Root`, `Chest`, `Head`, `Upper arm.L/R`, `Forearm.L/R`, `Hand.L/R`, `Thigh.L/R`, `Shin.L/R`, `Foot.L/R`).

## 4. Attribution Requirement

Whenever a published class adapts motion from a donor pack (even CC0), credit the pack name, author, and source URL in `<Class>/README.md` and the root `README.md`.
