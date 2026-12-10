"""Deterministic pure-Python damped spring-chain solver for headless secondary motion.

Designed for trailing chains such as helmet plumes, topknots, hair, cloaks, and
tails. Runs two full warm-up passes on cyclic loops so frame 0 and frame N match
seamlessly without viewport-dependent physics add-ons.
"""

from __future__ import annotations

import numpy as np


def simulate_spring_chain(
    root_positions: np.ndarray,
    rest_dirs: np.ndarray,
    segment_lengths: np.ndarray,
    fps: float = 60.0,
    stiffness: float = 42.0,
    damping: float = 9.5,
    gravity: tuple[float, float, float] = (0.0, 0.0, -9.81),
    loop: bool = True,
    warmup_cycles: int = 2,
    substeps: int = 4,
) -> np.ndarray:
    """Simulate a 3D multi-segment bone chain attached to a moving root point.

    Args:
        root_positions: (F, 3) array of chain root world positions over F frames.
        rest_dirs: (S, 3) unit vectors giving each segment's local rest direction.
        segment_lengths: (S,) segment lengths in Blender units.
        fps: simulation frame rate.
        stiffness: spring pull toward the rest pose (higher = stiffer).
        damping: velocity damping coefficient.
        gravity: world gravity vector.
        loop: if True, warm up across multiple cycles so start and end states match.
        warmup_cycles: number of warm-up loops when loop=True.
        substeps: integration substeps per frame for numerical stability.

    Returns:
        (F, S + 1, 3) array of joint world positions (index 0 is the root, S is the tip).
    """
    roots = np.asarray(root_positions, dtype=np.float64)
    dirs = np.asarray(rest_dirs, dtype=np.float64)
    dirs = dirs / np.maximum(np.linalg.norm(dirs, axis=1, keepdims=True), 1e-8)
    lengths = np.asarray(segment_lengths, dtype=np.float64)
    num_frames = len(roots)
    num_segs = len(lengths)
    grav = np.asarray(gravity, dtype=np.float64)
    dt = 1.0 / (fps * substeps)

    # Initialize chain in its rest pose at frame 0.
    pos = np.zeros((num_segs + 1, 3), dtype=np.float64)
    pos[0] = roots[0]
    for s in range(num_segs):
        pos[s + 1] = pos[s] + dirs[s] * lengths[s]
    vel = np.zeros_like(pos)

    if loop:
        frame_indices = list(range(num_frames)) * (warmup_cycles + 1)
    else:
        frame_indices = list(range(num_frames))

    recorded = np.zeros((num_frames, num_segs + 1, 3), dtype=np.float64)
    record_start = len(frame_indices) - num_frames

    for step_idx, frame_idx in enumerate(frame_indices):
        prev_root = roots[frame_indices[step_idx - 1]] if step_idx > 0 else roots[0]
        next_root = roots[frame_idx]
        for sub in range(1, substeps + 1):
            alpha = sub / substeps
            pos[0] = (1.0 - alpha) * prev_root + alpha * next_root
            vel[0] = 0.0
            for s in range(1, num_segs + 1):
                target = pos[s - 1] + dirs[s - 1] * lengths[s - 1]
                acc = stiffness * (target - pos[s]) - damping * vel[s] + grav * 0.15
                vel[s] = vel[s] + acc * dt
                pos[s] = pos[s] + vel[s] * dt
                # Distance constraint back to parent joint keeps bone length exact.
                delta = pos[s] - pos[s - 1]
                dist = float(np.linalg.norm(delta))
                if dist > 1e-8:
                    corrected = pos[s - 1] + delta * (lengths[s - 1] / dist)
                    vel[s] = vel[s] + (corrected - pos[s]) / dt * 0.5
                    pos[s] = corrected
        if step_idx >= record_start:
            recorded[step_idx - record_start] = pos

    return recorded
