"""Download curated CC0 donor animation packs into gitignored donors/ for retargeting."""

from __future__ import annotations

import argparse
import hashlib
import urllib.request
import zipfile
from pathlib import Path

DONORS: dict[str, dict[str, str]] = {
    "quaternius_knight": {
        "title": "Quaternius LowPoly Animated Knight (CC0)",
        "url": "https://opengameart.org/sites/default/files/Knight.zip",
        "filename": "Quaternius-Knight.zip",
        "sha256": "36aed14d0e27282bd006982e00206a852b1d8c00fc72f95c2437d9b4b5dccdb9",
        "license": "CC0 1.0 (https://opengameart.org/content/lowpoly-animated-knight)",
    },
    "kaykit_adventurers": {
        "title": "KayKit Character Pack Adventures 1.0 (CC0)",
        "url": "https://github.com/KayKit-Game-Assets/KayKit-Character-Pack-Adventures-1.0/archive/refs/heads/main.zip",
        "filename": "KayKit-Adventurers.zip",
        "sha256": "",
        "license": "CC0 1.0 (https://github.com/KayKit-Game-Assets/KayKit-Character-Pack-Adventures-1.0)",
    },
    "cmu_bvh": {
        "title": "CMU Motion Capture BVH mirror (Public / Research)",
        "url": "https://github.com/Shriinivas/cmubvh/archive/refs/heads/master.zip",
        "filename": "CMU-BVH.zip",
        "sha256": "",
        "license": "CMU Graphics Lab Mocap Database (free for all uses including commercial with credit)",
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_pack(key: str, donors_dir: Path, force: bool = False) -> Path:
    info = DONORS[key]
    target_dir = donors_dir / key
    archive = target_dir / info["filename"]
    target_dir.mkdir(parents=True, exist_ok=True)

    if force or not archive.is_file():
        print(f"Downloading {info['title']} -> {archive}", flush=True)
        req = urllib.request.Request(info["url"], headers={"User-Agent": "OB64-Animations-DonorFetcher/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            archive.write_bytes(resp.read())

    digest = sha256_file(archive)
    if info["sha256"] and digest != info["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {key}: got {digest}, expected {info['sha256']}")

    extract_dir = target_dir / "extracted"
    if force or not extract_dir.exists():
        extract_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(extract_dir)

    (target_dir / "LICENSE_SOURCE.txt").write_text(
        f"{info['title']}\nURL: {info['url']}\nLicense: {info['license']}\nSHA-256: {digest}\n",
        encoding="utf-8",
    )
    print(f"Ready: {extract_dir} (SHA-256 {digest[:12]}...)", flush=True)
    return extract_dir


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("packs", nargs="*", help=f"Donor keys to download ({', '.join(DONORS)}) or 'all'")
    p.add_argument("--list", action="store_true", help="List available donor packs")
    p.add_argument("--donors-dir", type=Path, default=Path(__file__).resolve().parents[1] / "donors")
    p.add_argument("--force", action="store_true")
    args = p.parse_args()

    if args.list or not args.packs:
        for k, v in DONORS.items():
            print(f"  {k:20s} {v['title']}")
        return 0

    selected = list(DONORS) if "all" in args.packs else args.packs
    for key in selected:
        if key not in DONORS:
            raise SystemExit(f"Unknown donor pack '{key}'. Choose from: {', '.join(DONORS)}")
        fetch_pack(key, args.donors_dir.resolve(), force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
