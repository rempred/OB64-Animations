"""Unit tests for the shared ob64_anim headless Blender animation toolkit."""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

try:
    from PIL import Image

    HAS_PIL = True
except ImportError:
    Image = None  # type: ignore[assignment]
    HAS_PIL = False

TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from ob64_anim.env import safe_copy_file, safe_write_bytes, safe_write_text
from ob64_anim.retarget import DONOR_BONE_MAPS
if HAS_PIL:
    from ob64_anim.preview import build_review_html, render_hd_sequence_movies
    from ob64_anim.validate_importer import (
        compose_video_rgb_stream,
        encode_lossless_webm,
        validate_class_archive,
        validate_timed_track_zip,
        verify_lossless_webm,
    )
    from ob64_anim.verify import (
        generate_chronophoto_sheet,
        generate_donor_chronophoto,
        generate_filmstrip_sheet,
        generate_onionskin_sheet,
        generate_strain_heatmap_sheet,
        generate_telemetry_chart,
    )

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


class SafeIOTests(unittest.TestCase):
    def test_safe_write_and_copy_preserve_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "sub" / "source.bin"
            dst = root / "nested" / "dest.bin"
            payload = b"OB64-safe-io-test-payload\x00\xff"
            safe_write_bytes(src, payload)
            safe_copy_file(src, dst)
            self.assertEqual(dst.read_bytes(), payload)

            txt = root / "nested" / "note.txt"
            safe_write_text(txt, "hello ob64\n")
            self.assertEqual(txt.read_text(encoding="utf-8"), "hello ob64\n")


class RetargetPresetTests(unittest.TestCase):
    def test_all_presets_define_canonical_humanoid_bones(self) -> None:
        required = {
            "Root",
            "Chest",
            "Head",
            "Upper arm.L",
            "Forearm.L",
            "Hand.L",
            "Upper arm.R",
            "Forearm.R",
            "Hand.R",
            "Thigh.L",
            "Shin.L",
            "Foot.L",
            "Thigh.R",
            "Shin.R",
            "Foot.R",
        }
        for name, mapping in DONOR_BONE_MAPS.items():
            self.assertEqual(set(mapping.keys()), required, f"Preset {name} bone contract mismatch")


@unittest.skipUnless(HAS_NUMPY, "NumPy not installed in host Python")
class RasterizerParityTests(unittest.TestCase):
    def test_cpp_and_numpy_backends_match_dual_layer_occlusion(self) -> None:
        from ob64_anim.raster import backend_name, raster_plates

        # Two overlapping quads: a front body quad and a partially-occluded weapon quad behind/beside it.
        world_xyz = np.array(
            [
                # Body quad (z = 0.0, front at x in [-0.3, 0.3], y in [-0.3, 0.3] in view space)
                [-0.25, 0.0, -0.25],
                [0.25, 0.0, -0.25],
                [0.25, 0.0, 0.25],
                [-0.25, 0.0, 0.25],
                # Equipment quad partially behind body (y = +0.2 away from camera at -Y) and partially sticking out
                [0.05, 0.2, -0.15],
                [0.55, 0.2, -0.15],
                [0.55, 0.2, 0.15],
                [0.05, 0.2, 0.15],
                # Equipment quad in front of body (y = -0.2 closer to camera at -Y)
                [-0.45, -0.2, -0.10],
                [0.10, -0.2, -0.10],
                [0.10, -0.2, 0.10],
                [-0.45, -0.2, 0.10],
            ],
            dtype=np.float32,
        )
        faces = np.array(
            [
                [0, 1, 2],
                [0, 2, 3],
                [4, 5, 6],
                [4, 6, 7],
                [8, 9, 10],
                [8, 10, 11],
            ],
            dtype=np.int32,
        )
        uv = np.array(
            [
                [[0.1, 0.1], [0.4, 0.1], [0.4, 0.4]],
                [[0.1, 0.1], [0.4, 0.4], [0.1, 0.4]],
                [[0.6, 0.1], [0.9, 0.1], [0.9, 0.4]],
                [[0.6, 0.1], [0.9, 0.4], [0.6, 0.4]],
                [[0.6, 0.6], [0.9, 0.6], [0.9, 0.9]],
                [[0.6, 0.6], [0.9, 0.9], [0.6, 0.9]],
            ],
            dtype=np.float32,
        )
        part = np.array([0, 0, 1, 1, 1, 1], dtype=np.uint8)
        normals = np.tile(np.array([[0.0, -1.0, 0.0]], dtype=np.float32), (len(world_xyz), 1))

        # Non-square texture to verify arbitrary (tw, th) handling (not hardcoded 2048x2048).
        tw, th = 64, 48
        tex = np.zeros((th, tw, 3), dtype=np.uint8)
        tex[:, :32] = [30, 90, 180]
        tex[:24, 32:] = [210, 160, 40]
        tex[24:, 32:] = [180, 40, 60]

        body_cpp, equip_cpp = raster_plates(
            world_xyz,
            faces,
            uv,
            part,
            view_dir=(0.0, -1.0, 0.0),
            size=(96, 80),
            scale=60.0,
            center=(0.0, 0.0, 0.0),
            tex_rgb=tex,
            normals=normals,
            force_numpy=False,
        )
        body_np, equip_np = raster_plates(
            world_xyz,
            faces,
            uv,
            part,
            view_dir=(0.0, -1.0, 0.0),
            size=(96, 80),
            scale=60.0,
            center=(0.0, 0.0, 0.0),
            tex_rgb=tex,
            normals=normals,
            force_numpy=True,
        )

        self.assertGreater(int((body_cpp[:, :, 3] == 255).sum()), 100)
        self.assertGreater(int((equip_cpp[:, :, 3] == 255).sum()), 100)
        # Ensure equipment behind body is culled while equipment in front overlaps body.
        overlap_front = (body_cpp[:, :, 3] == 255) & (equip_cpp[:, :, 3] == 255)
        self.assertGreater(int(overlap_front.sum()), 20)

        if backend_name() == "cpp":
            np.testing.assert_array_equal(body_cpp, body_np)
            np.testing.assert_array_equal(equip_cpp, equip_np)


@unittest.skipUnless(HAS_NUMPY, "NumPy not installed in host Python")
class SpringSolverTests(unittest.TestCase):
    def test_cyclic_spring_loop_closes_with_follow_through(self) -> None:
        from ob64_anim.spring import simulate_spring_chain

        num_frames = 32
        angles = np.linspace(0.0, 2.0 * math.pi, num_frames, endpoint=False)
        roots = np.stack([0.12 * np.sin(angles), np.zeros_like(angles), 0.06 * np.cos(2.0 * angles)], axis=1)
        rest_dirs = np.array([[0.0, 1.0, -0.2], [0.0, 1.0, -0.35], [0.0, 1.0, -0.5]], dtype=np.float64)
        seg_lengths = np.array([0.08, 0.08, 0.08], dtype=np.float64)

        # Warm up across 4 cycles to ensure steady-state periodic convergence.
        chain = simulate_spring_chain(
            roots,
            rest_dirs,
            seg_lengths,
            fps=60.0,
            stiffness=48.0,
            damping=10.0,
            loop=True,
            warmup_cycles=4,
            substeps=6,
        )
        self.assertEqual(chain.shape, (num_frames, 4, 3))

        # Check exact bone length preservation on every frame.
        for s, expected_len in enumerate(seg_lengths):
            actual = np.linalg.norm(chain[:, s + 1] - chain[:, s], axis=1)
            np.testing.assert_allclose(actual, expected_len, atol=1e-5)

        # Check that the tip actually moves with delayed secondary swing rather than staying rigid.
        tip_rel_x = chain[:, -1, 0] - chain[:, 0, 0]
        self.assertGreater(float(tip_rel_x.max() - tip_rel_x.min()), 0.01)

        # Check loop continuity: stepping from last frame back to frame 0 has small jump.
        step_01 = float(np.linalg.norm(chain[1, -1] - chain[0, -1]))
        step_wrap = float(np.linalg.norm(chain[0, -1] - chain[-1, -1]))
        self.assertLess(step_wrap, max(0.03, step_01 * 2.5))


class ImporterAndWebMTests(unittest.TestCase):
    def _make_track_zip(self, track_dir: Path, color: tuple[int, int, int, int], size=(64, 56)) -> Path:
        track_dir.mkdir(parents=True, exist_ok=True)
        w, h = size
        frames_meta = []
        elapsed = 0
        durations = [4, 5, 4]
        zpath = track_dir / "Timed.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, dur in enumerate(durations, start=1):
                im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                for y in range(12 + idx * 2, 34 + idx * 2):
                    for x in range(18 + idx * 3, 40 + idx * 3):
                        im.putpixel((x, y), color)
                fname = f"{idx:03}.png"
                im.save(track_dir / fname, optimize=True)
                zf.writestr(fname, (track_dir / fname).read_bytes())
                frames_meta.append({"file": fname, "startTick": elapsed, "durationTicks": dur})
                elapsed += dur
            manifest = {
                "format": "lordly-frame-sequence",
                "version": 1,
                "width": w,
                "height": h,
                "origin": {"x": w // 2, "y": h - 10},
                "framesPerSecond": 60,
                "totalTicks": elapsed,
                "frames": frames_meta,
            }
            zf.writestr("animation.json", json.dumps(manifest, separators=(",", ":")))
        return zpath

    @unittest.skipUnless(HAS_PIL, "Pillow not installed in this Python")
    def test_track_zip_webm_and_class_archive_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "TestClass"
            body_zip = self._make_track_zip(root / "00-Idle" / "Player_Left" / "Body", (40, 120, 220, 255))
            weap_zip = self._make_track_zip(root / "00-Idle" / "Player_Left" / "Sword", (230, 190, 60, 255))

            res = validate_timed_track_zip(body_zip, check_loose_siblings=True)
            self.assertEqual(res["totalTicks"], 13)
            self.assertEqual(len(res["frames"]), 3)
            self.assertEqual((res["width"], res["height"]), (64, 56))
            self.assertEqual(res["origin"], {"x": 32, "y": 46})

            webm = root / "00-Idle" / "Player_Left.webm"
            sched = [(f["file"], int(f["durationTicks"])) for f in res["frames"]]
            rgb_stream = compose_video_rgb_stream(body_zip.parent, weap_zip.parent, sched, (64, 56))
            encode_lossless_webm(webm, rgb_stream, (64, 56))
            verify_lossless_webm(webm, rgb_stream, (64, 56), 13)

            index = {
                "format": "lordly-class-animations",
                "version": 1,
                "sequences": [
                    {
                        "motion": 0,
                        "side": "player",
                        "loop": True,
                        "behind": False,
                        "body": "00-Idle/Player_Left/Body/Timed.zip",
                        "weapons": [{"path": "00-Idle/Player_Left/Sword/Timed.zip", "items": [1, 2]}],
                    }
                ],
            }
            safe_write_text(root / "class-animations.json", json.dumps(index, indent=2) + "\n")
            safe_write_text(root / "README.md", "# TestClass\n\nSynthetic unit test class pack for importer verification.\n")

            archive = Path(tmp) / "TestClass.zip"
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(root.rglob("*")):
                    if p.is_file():
                        zf.writestr(f"TestClass/{p.relative_to(root).as_posix()}", p.read_bytes())

            summary = validate_class_archive(
                archive,
                "TestClass",
                require_readme=True,
                require_webms=True,
                verify_webm_pixels=True,
            )
            self.assertEqual(summary["tracks"], 2)
            self.assertEqual(summary["webms"], 1)
            self.assertEqual(summary["canvas"], [64, 56])


class DiagnosticAndPreviewTests(unittest.TestCase):
    @unittest.skipUnless(HAS_PIL, "Pillow not installed in this Python")
    def test_diagnostic_sheets_and_autoframed_1080p_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plates = root / "plates"
            for view in ("Player_Left", "Enemy_Right"):
                vdir = plates / view
                vdir.mkdir(parents=True, exist_ok=True)
                for idx, pname in enumerate(("idle_01", "idle_02", "adv_01", "adv_02")):
                    im = Image.new("RGBA", (320, 300), (0, 0, 0, 0))
                    # Draw a visible figure block that shifts slightly per pose
                    for y in range(60, 240):
                        for x in range(110 + idx * 8, 210 + idx * 8):
                            im.putpixel((x, y), (50, 110, 210, 255) if view == "Player_Left" else (210, 50, 50, 255))
                    im.save(vdir / f"{pname}.body.png")
                    w = Image.new("RGBA", (320, 300), (0, 0, 0, 0))
                    for y in range(80, 140):
                        for x in range(180 + idx * 8, 240 + idx * 8):
                            w.putpixel((x, y), (220, 200, 120, 255))
                    w.save(vdir / f"{pname}.equip.png")

            report = {
                "passed": True,
                "issues": [],
                "skin": {"unweighted_vertices": 0, "zone_leaks": {}},
                "actions": {
                    "00-Idle": {
                        "head_bob": 0.015,
                        "worst_grip_gap": 0.001,
                        "worst_wrist_deg": 24.0,
                        "telemetry": [
                            {"pose": "idle_01", "head_z": 0.72, "sole": {"L_heel": [0, 0, -0.95], "R_heel": [0, 0, -0.95]}, "max_pole_jump_deg": 0.0},
                            {"pose": "idle_02", "head_z": 0.735, "sole": {"L_heel": [0, 0, -0.95], "R_heel": [0, 0, -0.94]}, "max_pole_jump_deg": 4.2},
                        ],
                    },
                    "05-Advance": {
                        "head_bob": 0.04,
                        "worst_grip_gap": 0.002,
                        "worst_wrist_deg": 32.0,
                        "telemetry": [
                            {"pose": "adv_01", "head_z": 0.71, "sole": {"L_heel": [0, 0, -0.95], "R_heel": [0, 0, -0.82]}, "max_pole_jump_deg": 8.0},
                            {"pose": "adv_02", "head_z": 0.75, "sole": {"L_heel": [0, 0, -0.84], "R_heel": [0, 0, -0.95]}, "max_pole_jump_deg": 12.5},
                        ],
                    },
                },
            }
            chart = generate_telemetry_chart(report, root / "diagnostic-telemetry.png")
            self.assertTrue(chart.is_file())
            with Image.open(chart) as cim:
                self.assertEqual(cim.width, 960)

            # Test Timelapse Skeleton / Chronophotography sheet generation
            skel_report = {
                "actions": {
                    "40-Test-slash": {
                        "selector": 40,
                        "head_bob": 0.12,
                        "frozen_hold_ticks": 0,
                        "upper_body_travel": 2.4,
                        "pole_spikes": [],
                        "telemetry": [
                            {
                                "pose": f"p{i}",
                                "hold": 2,
                                "skeleton": {
                                    "Root": [[0.0, 0.0, -0.15 + 0.02 * i], [0.0, 0.0, 0.05 + 0.02 * i]],
                                    "Head": [[0.0, 0.0, 0.55], [0.0, 0.0, 0.90]],
                                    "Sword": [[-0.2, -0.2 - 0.08 * i, 0.4 - 0.1 * i], [-0.1, -0.8 - 0.05 * i, 0.8 - 0.35 * i]],
                                    "Foot.L": [[0.18, -0.15, -0.85], [0.18, -0.30, -0.95]],
                                    "Foot.R": [[-0.18, 0.15, -0.85], [-0.18, 0.0, -0.95]],
                                },
                            }
                            for i in range(4)
                        ],
                    }
                }
            }
            chrono = generate_chronophoto_sheet(skel_report, root / "diagnostic-chronophoto.png", weapon_bone="Sword")
            self.assertTrue(chrono.is_file())
            with Image.open(chrono) as chim:
                self.assertGreater(chim.width, 1500)
                self.assertGreater(chim.height, 400)

            # Test Mesh Edge-Strain Heatmap & Rendered Onion-Skin sheet generation
            skel_report["passed"] = False
            skel_report["skin"] = {"preserve_volume": True}
            skel_report["actions"]["40-Test-slash"]["mesh_strain"] = {
                "worst_p99": 1.48,
                "worst_waist_p99": 1.42,
                "worst_max": 3.10,
                "worst_over_peak_edges": 45,
                "worst_frame": {
                    "pose": "p1",
                    "frame": 3,
                    "bands": {"waist_pelvis": {"p99": 1.42, "max": 3.10, "over_145": 80, "over_peak": 45}},
                    "culprits": [{"ratio": 3.10, "rest_pos": [-0.22, -0.02, -0.08], "weights": {"Root": 0.85, "Forearm.R": 0.15}}],
                    "hot_points": [[-0.22, -0.02, -0.08, 3.10], [0.05, 0.0, 0.02, 1.65]],
                },
            }
            skel_report["actions"]["40-Test-slash"]["locomotion_audit"] = {
                "pelvis_lat_sway": 0.03,
                "max_chest_roll_deg": 1.8,
                "max_root_roll_deg": 0.8,
                "max_opposing_roll_deg": 0.0,
                "weapon_sweep_deg": 18.5,
                "weapon_grip_travel": 0.12,
            }
            strain_png = generate_strain_heatmap_sheet(skel_report, root / "diagnostic-strain.png")
            self.assertTrue(strain_png.is_file())
            with Image.open(strain_png) as sim:
                self.assertGreater(sim.width, 1300)

            recipes = {
                "00-Idle": {"selector": 0, "schedule": [["idle_01", 6], ["idle_02", 6]]},
                "05-Advance": {"selector": 5, "schedule": [["adv_01", 4], ["adv_02", 4]]},
            }
            strip = generate_filmstrip_sheet(plates, recipes, root / "diagnostic-filmstrip.jpg", action_names=["00-Idle", "05-Advance"])
            self.assertTrue(strip.is_file())
            onion = generate_onionskin_sheet(plates, recipes, report, root / "diagnostic-onionskin.png", action_names=["00-Idle", "05-Advance"])
            self.assertTrue(onion.is_file())

            cfg = {
                "class_name": "UnitTestClass",
                "canvas": [112, 104],
                "anchor": [56, 83],
                "cameras": {
                    "Player_Left": [0.76, -0.58, 0.29],
                    "Enemy_Right": [-0.76, -0.58, 0.29],
                },
                "render": {
                    "plate_size": [320, 300],
                    "plate_scale": 100.0,
                    "plate_center": [0.0, 0.0, 0.0],
                    "ground_z": -0.95,
                    "equip_plate_suffix": "equip",
                },
            }
            # Deliberately extreme travel rate to verify auto-framing never crashes with margin overflow.
            movies = render_hd_sequence_movies(
                plates,
                metrics={},
                recipes=recipes,
                cfg=cfg,
                out_dir=root / "movies",
                combo_actions=[("00-Idle", 1), ("05-Advance", 4)],
                travel_rates={"05-Advance": 0.25},
            )
            for key in ("Player_Left", "Enemy_Right", "Both"):
                self.assertIn(key, movies)
                self.assertGreater(movies[key].stat().st_size, 1000)

            html = build_review_html(
                "UnitTestClass",
                (112, 104),
                ["Sword"],
                ["Player_Left", "Enemy_Right"],
                [],
            )
            self.assertIn("UnitTestClass", html)

    @unittest.skipUnless(HAS_NUMPY, "NumPy not installed in host Python")
    def test_analytical_ik_and_weapon_arm_solvers(self) -> None:
        from ob64_anim.ik import (
            apply_dir,
            apply_point,
            distribute_arm_twist,
            hinge_ik,
            interp_world_transform,
            mat4_rot_xyz,
            mat4_translation,
            solve_donor_run_leg_foot,
            solve_pinned_leg,
            solve_two_bone_ik,
            solve_weapon_arm,
            weapon_world_transform,
        )
        from ob64_anim.mesh_prep import normalize_weight_map, segment_distance, smooth_ramp

        # 1) 2-bone hinge IK preserves exact bone lengths and pole direction
        sh = np.array([-0.24, 0.0, 0.36])
        el = np.array([-0.44, 0.02, 0.14])
        wr = np.array([-0.58, -0.02, -0.02])
        l1 = float(np.linalg.norm(el - sh))
        l2 = float(np.linalg.norm(wr - el))
        target_wr = np.array([-0.15, -0.40, 0.42])
        mid = hinge_ik(sh, target_wr, pole_hint=[-1.0, 0.2, -0.3], len_upper=l1, len_lower=l2)
        self.assertAlmostEqual(float(np.linalg.norm(mid - sh)), l1, places=4)
        self.assertAlmostEqual(float(np.linalg.norm(target_wr - mid)), l2, places=4)

        m_up, m_lo, _ = solve_two_bone_ik(sh, el, wr, sh, target_wr, pole_hint_dir=[-1.0, 0.2, -0.3])
        self.assertLess(float(np.linalg.norm(apply_point(m_up, sh) - sh)), 1e-5)
        self.assertLess(float(np.linalg.norm(apply_point(m_up, el) - mid)), 1e-5)
        self.assertLess(float(np.linalg.norm(apply_point(m_lo, wr) - target_wr)), 1e-5)

        # 2) Weapon-first 1-handed sword arm pins grip to zero gap and preserves blade direction
        rest_grip = np.array([-0.60, -0.02, 0.02])
        rest_blade = np.array([-0.20, -0.96, -0.20])
        rest_edge = np.array([0.0, 0.20, -0.98])
        tgt_grip = np.array([-0.12, -0.36, 0.54])
        tgt_blade = np.array([0.0, 0.15, 0.99])
        w_mat = weapon_world_transform(rest_grip, rest_blade, rest_edge, tgt_grip, tgt_blade, cut_plane_deg=0.0)
        self.assertLess(float(np.linalg.norm(apply_point(w_mat, rest_grip) - tgt_grip)), 1e-5)
        b_out = apply_dir(w_mat, rest_blade)
        b_out /= np.linalg.norm(b_out)
        b_exp = tgt_blade / np.linalg.norm(tgt_blade)
        self.assertGreater(float(np.dot(b_out, b_exp)), 0.9999)

        u_mat, f_mat, h_mat = solve_weapon_arm(
            np.eye(4), sh, el, wr, rest_grip, w_mat, elbow_pole_world_dir=[-0.9, 0.2, -0.2]
        )
        self.assertLess(float(np.linalg.norm(apply_point(h_mat, rest_grip) - tgt_grip)), 1e-5)
        self.assertLess(float(np.linalg.norm(apply_point(f_mat, wr) - apply_point(h_mat, wr))), 1e-4)
        u_tw = distribute_arm_twist(u_mat, f_mat, sh, el, wr, share=0.45)
        self.assertLess(float(np.linalg.norm(apply_point(u_tw, sh) - sh)), 1e-5)

        # 3) Floor-pinned leg IK keeps ankle pinned while hips sink
        hip = np.array([0.12, 0.0, -0.18])
        knee = np.array([0.14, -0.02, -0.52])
        ankle = np.array([0.15, 0.0, -0.84])
        root_sunk = mat4_translation((0.0, 0.0, -0.10))
        foot_pinned = mat4_translation((0.0, -0.08, 0.0))
        m_th, m_sh, m_ft = solve_pinned_leg(root_sunk, hip, knee, ankle, foot_pinned, knee_pole_world_dir=[0.1, -1.0, 0.0])
        self.assertLess(float(np.linalg.norm(apply_point(m_sh, ankle) - apply_point(m_ft, ankle))), 1e-4)
        self.assertLess(float(np.linalg.norm(apply_point(m_th, hip) - apply_point(root_sunk, hip))), 1e-4)

        # 4) Donor foot-IK run retargeter produces grounded stance and lifted swing
        donor_bones = {
            "Thigh.L": {"head": [0.12, 0.0, 1.0], "tail": [0.12, -0.1, 0.55], "rotation": [1, 0, 0, 0]},
            "Shin.L": {"head": [0.12, -0.1, 0.55], "tail": [0.12, 0.0, 0.1], "rotation": [1, 0, 0, 0]},
            "Foot.L": {"head": [0.12, -0.2, 0.35], "tail": [0.12, -0.35, 0.30], "rotation": [0.92, 0.38, 0, 0]},
        }
        sole_pts = np.array([[0.15, -0.22, -0.95], [0.15, 0.03, -0.95]])
        _, _, ft_stance = solve_donor_run_leg_foot(
            donor_bones, "L", phase=2, support_ticks=4, rest_hip=hip, rest_knee=knee, rest_ankle=ankle,
            root_mat=mat4_translation((0, 0, -0.05)), ground_z=-0.95, sole_vertices=sole_pts
        )
        _, _, ft_swing = solve_donor_run_leg_foot(
            donor_bones, "L", phase=7, support_ticks=14, rest_hip=hip, rest_knee=knee, rest_ankle=ankle,
            root_mat=mat4_translation((0, 0, -0.02)), ground_z=-0.95, sole_vertices=sole_pts
        )
        stance_low = float((sole_pts @ ft_stance[2, :3] + ft_stance[2, 3]).min())
        swing_low = float((sole_pts @ ft_swing[2, :3] + ft_swing[2, 3]).min())
        self.assertAlmostEqual(stance_low, -0.95, places=3)
        self.assertGreater(swing_low, -0.945)

        # Ensure backward-drifting donor knee hints never invert the knee pole (+Y)
        bad_donor = {
            "Thigh.R": {"head": [-0.12, 0.0, 1.0], "tail": [-0.12, 0.4, 0.55], "rotation": [1, 0, 0, 0]},
            "Shin.R": {"head": [-0.12, 0.4, 0.55], "tail": [-0.12, 0.2, 0.1], "rotation": [1, 0, 0, 0]},
            "Foot.R": {"head": [-0.12, 0.2, 0.1], "tail": [-0.12, 0.05, 0.05], "rotation": [0.95, 0.30, 0, 0]},
        }
        m_th_r, m_sh_r, _ = solve_donor_run_leg_foot(
            bad_donor, "R", phase=5, support_ticks=10,
            rest_hip=np.array([-0.16, -0.02, -0.17]),
            rest_knee=np.array([-0.195, -0.02, -0.51]),
            rest_ankle=np.array([-0.205, -0.02, -0.84]),
            root_mat=mat4_translation((0, 0, -0.05)), ground_z=-0.95,
        )
        hip_w = apply_point(m_th_r, [-0.16, -0.02, -0.17])
        knee_w = apply_point(m_th_r, [-0.195, -0.02, -0.51])
        ankle_w = apply_point(m_sh_r, [-0.205, -0.02, -0.84])
        axis = ankle_w - hip_w
        axis /= np.linalg.norm(axis)
        pole = (knee_w - hip_w) - axis * float(np.dot(knee_w - hip_w, axis))
        self.assertLess(float(pole[1]), 0.0)

        # 5) Quaternion world interpolation & analytical smooth-ramp skinning
        m_mid = interp_world_transform(np.eye(4), mat4_rot_xyz(0, 0, 90), 0.5, (0, 0, 0))
        self.assertAlmostEqual(float(m_mid[0, 0]), math.cos(math.radians(45)), places=4)

        r_inc = smooth_ramp(0.0, 1.0, np.array([-0.5, 0.0, 0.5, 1.0, 1.5]))
        self.assertEqual(r_inc.tolist(), [0.0, 0.0, 0.5, 1.0, 1.0])
        r_dec = smooth_ramp(1.0, 0.0, np.array([0.0, 0.5, 1.0]))
        self.assertEqual(r_dec.tolist(), [1.0, 0.5, 0.0])
        d = segment_distance(np.array([[0.0, 1.0, 0.0], [2.0, 0.0, 0.0]]), (0, 0, 0), (1, 0, 0))
        self.assertAlmostEqual(float(d[0]), 1.0, places=5)
        self.assertAlmostEqual(float(d[1]), 1.0, places=5)
        wmap = normalize_weight_map({"A": np.array([0.5, 0.0]), "B": np.array([0.5, 0.0])}, fallback_bone="A")
        self.assertAlmostEqual(float(wmap["A"][1]), 1.0, places=5)


if __name__ == "__main__":
    unittest.main()
