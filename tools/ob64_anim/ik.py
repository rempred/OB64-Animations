"""World-space analytical 2-bone IK, weapon-first arm solving, and donor foot-IK retargeting.

Implements the exact animation architecture proven on Ronin (r07-r10) and Crone:
  - Define poses in world space (exact 3D weapon grip + blade vector, exact floor-pinned
    foot positions, and explicit knee/elbow pole hints) rather than raw FK Euler angles.
  - Solve arms and legs analytically via 2-bone law-of-cosines IK + minimal-twist
    quaternion fitting on every keyframe and every interpolated sample.
  - Distribute axial forearm twist smoothly across the upper arm so high overhead arcs
    never crimp elbows or fold shoulder pauldrons.
  - Retarget donor locomotion (Quaternius Knight, UAL, KayKit) by pinning stance feet to
    ground progression, rolling boots around the heel/toe contact patch, and driving
    full rear-ankle extension through toe-off and recovery.
  - Compose local Blender pose matrices via quaternion `matrix_basis` + `make_compatible`
    continuity with Blender 5.1 action-slot channelbag support.
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np


def _v3(x: Iterable[float]) -> np.ndarray:
    return np.asarray(x, dtype=np.float64).reshape(3)


def _norm(v: np.ndarray) -> float:
    return float(np.linalg.norm(v))


def normalize(v: Iterable[float], fallback: tuple[float, float, float] = (0.0, 0.0, 1.0)) -> np.ndarray:
    arr = _v3(v)
    n = _norm(arr)
    if n < 1e-10:
        return _v3(fallback)
    return arr / n


def reject(v: Iterable[float], axis: Iterable[float]) -> np.ndarray:
    """Return the component of `v` perpendicular to unit `axis`."""
    vv = _v3(v)
    aa = normalize(axis)
    return vv - float(np.dot(vv, aa)) * aa


def angle_deg(u: Iterable[float], v: Iterable[float]) -> float:
    uu = normalize(u)
    vv = normalize(v)
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(uu, vv))))))


# ---------------------------------------------------------------------------
# Quaternions (w, x, y, z) and 4x4 Homogeneous Matrices (row-major, col-vec)
# ---------------------------------------------------------------------------

def quat_normalize(q: Iterable[float]) -> np.ndarray:
    arr = np.asarray(q, dtype=np.float64).reshape(4)
    n = float(np.linalg.norm(arr))
    if n < 1e-12:
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    return arr / n


def quat_mul(q1: Iterable[float], q2: Iterable[float]) -> np.ndarray:
    w1, x1, y1, z1 = np.asarray(q1, dtype=np.float64)
    w2, x2, y2, z2 = np.asarray(q2, dtype=np.float64)
    return quat_normalize(
        [
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        ]
    )


def quat_conj(q: Iterable[float]) -> np.ndarray:
    w, x, y, z = np.asarray(q, dtype=np.float64)
    return np.array([w, -x, -y, -z], dtype=np.float64)


def quat_rotate_vec(q: Iterable[float], v: Iterable[float]) -> np.ndarray:
    qq = quat_normalize(q)
    vv = _v3(v)
    t = 2.0 * np.cross(qq[1:], vv)
    return vv + qq[0] * t + np.cross(qq[1:], t)


def quat_from_axis_angle(axis: Iterable[float], angle_rad: float) -> np.ndarray:
    aa = normalize(axis)
    half = 0.5 * float(angle_rad)
    s = math.sin(half)
    return quat_normalize([math.cos(half), aa[0] * s, aa[1] * s, aa[2] * s])


def quat_from_two_vectors(u: Iterable[float], v: Iterable[float]) -> np.ndarray:
    """Minimal-arc unit quaternion rotating direction `u` onto `v`."""
    uu = normalize(u)
    vv = normalize(v)
    dot = max(-1.0, min(1.0, float(np.dot(uu, vv))))
    if dot > 1.0 - 1e-10:
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    if dot < -1.0 + 1e-10:
        # 180-degree rotation around any orthogonal axis
        ortho = np.cross(np.array([1.0, 0.0, 0.0]), uu)
        if _norm(ortho) < 1e-4:
            ortho = np.cross(np.array([0.0, 1.0, 0.0]), uu)
        return quat_from_axis_angle(ortho, math.pi)
    c = np.cross(uu, vv)
    return quat_normalize([1.0 + dot, c[0], c[1], c[2]])


def quat_slerp(q1: Iterable[float], q2: Iterable[float], t: float) -> np.ndarray:
    a = quat_normalize(q1)
    b = quat_normalize(q2)
    dot = float(np.dot(a, b))
    if dot < 0.0:
        b = -b
        dot = -dot
    if dot > 0.9995:
        return quat_normalize(a + float(t) * (b - a))
    theta = math.acos(max(-1.0, min(1.0, dot)))
    sin_t = math.sin(theta)
    w1 = math.sin((1.0 - float(t)) * theta) / sin_t
    w2 = math.sin(float(t) * theta) / sin_t
    return quat_normalize(w1 * a + w2 * b)


def quat_to_mat3(q: Iterable[float]) -> np.ndarray:
    w, x, y, z = quat_normalize(q)
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
            [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
            [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=np.float64,
    )


def mat3_to_quat(m: np.ndarray) -> np.ndarray:
    """Extract unit quaternion (w, x, y, z) from an orthonormal 3x3 matrix."""
    # Orthonormalize via polar decomposition / SVD if slight scale exists
    u, _, vt = np.linalg.svd(np.asarray(m, dtype=np.float64)[:3, :3])
    r = u @ vt
    if np.linalg.det(r) < 0.0:
        u[:, -1] *= -1.0
        r = u @ vt
    tr = float(r[0, 0] + r[1, 1] + r[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = [0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s]
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = 2.0 * math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2])
        q = [(r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s]
    elif r[1, 1] > r[2, 2]:
        s = 2.0 * math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2])
        q = [(r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s]
    else:
        s = 2.0 * math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1])
        q = [(r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s]
    return quat_normalize(q)


def quat_to_euler_xyz_deg(q: Iterable[float]) -> tuple[float, float, float]:
    """Return intrinsic XYZ Euler angles (degrees) matching Blender's Quaternion.to_euler('XYZ')."""
    r = quat_to_mat3(q)
    sy = max(-1.0, min(1.0, -float(r[2, 0])))
    y = math.asin(sy)
    if abs(sy) < 0.999999:
        x = math.atan2(float(r[2, 1]), float(r[2, 2]))
        z = math.atan2(float(r[1, 0]), float(r[0, 0]))
    else:
        x = math.atan2(-float(r[1, 2]), float(r[1, 1]))
        z = 0.0
    return (math.degrees(x), math.degrees(y), math.degrees(z))


def mat4_translation(t: Iterable[float]) -> np.ndarray:
    m = np.eye(4, dtype=np.float64)
    m[:3, 3] = _v3(t)
    return m


def mat4_rot_xyz(rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0) -> np.ndarray:
    """Intrinsic XYZ rotation matrix (Rz @ Ry @ Rx, matching Blender Euler('XYZ'))."""
    cx, sx = math.cos(math.radians(rx_deg)), math.sin(math.radians(rx_deg))
    cy, sy = math.cos(math.radians(ry_deg)), math.sin(math.radians(ry_deg))
    cz, sz = math.cos(math.radians(rz_deg)), math.sin(math.radians(rz_deg))
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = rz @ ry @ rx
    return m


def mat4_from_quat_pivot(q: Iterable[float], local_point: Iterable[float], world_target: Iterable[float]) -> np.ndarray:
    """Rigid 4x4 transform rotating by `q` and mapping `local_point` to `world_target`."""
    r = quat_to_mat3(q)
    lp = _v3(local_point)
    wt = _v3(world_target)
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = r
    m[:3, 3] = wt - r @ lp
    return m


def around(point: Iterable[float], rot4: np.ndarray) -> np.ndarray:
    """Conjugate transform `rot4` around world pivot `point`."""
    p = _v3(point)
    return mat4_translation(p) @ rot4 @ mat4_translation(-p)


def pivot_axis(point: Iterable[float], angle_deg: float, axis: str | Iterable[float]) -> np.ndarray:
    """Rotate around world `point` by `angle_deg` around `axis` ('X','Y','Z' or 3-vector)."""
    if isinstance(axis, str):
        a = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[axis.upper()]
    else:
        a = axis
    q = quat_from_axis_angle(a, math.radians(angle_deg))
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = quat_to_mat3(q)
    return around(point, m)


def apply_point(mat4: np.ndarray, p: Iterable[float]) -> np.ndarray:
    return mat4[:3, :3] @ _v3(p) + mat4[:3, 3]


def apply_dir(mat4: np.ndarray, d: Iterable[float]) -> np.ndarray:
    return mat4[:3, :3] @ _v3(d)


# ---------------------------------------------------------------------------
# Analytical 2-Bone IK, Minimal-Twist Limb Fitting, and Twist Distribution
# ---------------------------------------------------------------------------

def hinge_ik(
    start: Iterable[float],
    target: Iterable[float],
    pole_hint: Iterable[float],
    len_upper: float,
    len_lower: float,
) -> np.ndarray:
    """Analytical law-of-cosines 2-bone IK joint solver.

    Places the mid-joint (knee or elbow) in the plane defined by `(target - start)`
    and `pole_hint` (a direction vector from `start` toward the desired bend side).
    Gracefully scales reach if `target` slightly exceeds `len_upper + len_lower`.
    """
    a = _v3(start)
    c = _v3(target)
    d = c - a
    dist = max(_norm(d), 1e-6)
    axis = d / dist
    l = float(len_upper)
    m = float(len_lower)
    # Prevent degenerate reach collapse or NaN when fully extended
    if dist >= (l + m) * 0.9999:
        ext = (dist / (l + m)) * 1.00005
        l *= ext
        m *= ext
    elif dist <= abs(l - m) + 1e-5:
        dist = abs(l - m) + 1e-5
    along = (l * l - m * m + dist * dist) / (2.0 * dist)
    h = math.sqrt(max(1e-10, l * l - along * along))
    bend = reject(pole_hint, axis)
    if _norm(bend) < 1e-7:
        bend = reject(np.array([0.0, -1.0, 0.0]), axis)
        if _norm(bend) < 1e-7:
            bend = reject(np.array([1.0, 0.0, 0.0]), axis)
    bend = normalize(bend)
    return a + along * axis + h * bend


def limb_fit(
    rest_a: Iterable[float],
    rest_b: Iterable[float],
    world_a: Iterable[float],
    world_b: Iterable[float],
    ref_quat: Iterable[float] | None = None,
    allow_stretch: bool = True,
) -> np.ndarray:
    """Fit bone segment `(rest_a -> rest_b)` onto `(world_a -> world_b)` cleanly.

    When `ref_quat` is provided, swings `ref_quat @ (rest_b - rest_a)` onto `(world_b - world_a)`
    so roll continuity follows `ref_quat` (matching Ronin r07 `endpoint_fit`).
    """
    ra, rb = _v3(rest_a), _v3(rest_b)
    wa, wb = _v3(world_a), _v3(world_b)
    u = rb - ra
    v = wb - wa
    u_len = max(_norm(u), 1e-7)
    v_len = max(_norm(v), 1e-7)

    if ref_quat is not None:
        rq = quat_normalize(ref_quat)
        cur_dir = quat_rotate_vec(rq, u)
        q = quat_mul(quat_from_two_vectors(cur_dir, v), rq)
    else:
        q = quat_from_two_vectors(u, v)

    r = quat_to_mat3(q)
    if allow_stretch and abs(v_len / u_len - 1.0) > 1e-4:
        # Stretch strictly along rest bone direction `u`
        u_hat = u / u_len
        s = v_len / u_len
        stretch = np.eye(3, dtype=np.float64) + (s - 1.0) * np.outer(u_hat, u_hat)
        rs = r @ stretch
    else:
        rs = r

    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = rs
    m[:3, 3] = wa - rs @ ra
    return m


def orient_segment_with_ref(
    rest_dir: Iterable[float],
    world_dir: Iterable[float],
    rest_ref: Iterable[float],
    world_ref: Iterable[float],
) -> np.ndarray:
    """Return unit quaternion swinging `rest_dir -> world_dir` and aligning `rest_ref -> world_ref`."""
    axis = normalize(world_dir)
    swing = quat_from_two_vectors(rest_dir, axis)
    a = normalize(reject(quat_rotate_vec(swing, rest_ref), axis))
    b = normalize(reject(world_ref, axis))
    twist = math.atan2(float(np.dot(axis, np.cross(a, b))), float(np.dot(a, b)))
    return quat_mul(quat_from_axis_angle(axis, twist), swing)


def solve_two_bone_ik(
    rest_a: Iterable[float],
    rest_b: Iterable[float],
    rest_c: Iterable[float],
    world_a: Iterable[float],
    world_c: Iterable[float],
    pole_hint_dir: Iterable[float],
    ref_upper_quat: Iterable[float] | None = None,
    ref_lower_quat: Iterable[float] | None = None,
    allow_stretch: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve 2-bone analytical IK returning `(upper_mat4, lower_mat4, world_mid)`."""
    ra, rb, rc = _v3(rest_a), _v3(rest_b), _v3(rest_c)
    wa, wc = _v3(world_a), _v3(world_c)
    mid = hinge_ik(wa, wc, pole_hint_dir, _norm(rb - ra), _norm(rc - rb))
    m_up = limb_fit(ra, rb, wa, mid, ref_quat=ref_upper_quat, allow_stretch=allow_stretch)
    m_lo = limb_fit(rb, rc, mid, wc, ref_quat=ref_lower_quat, allow_stretch=allow_stretch)
    return m_up, m_lo, mid


def distribute_arm_twist(
    upper_mat: np.ndarray,
    lower_mat: np.ndarray,
    rest_sh: Iterable[float],
    rest_el: Iterable[float],
    rest_wr: Iterable[float],
    share: float = 0.45,
) -> np.ndarray:
    """Distribute axial forearm roll partially into the upper arm (Ronin r07).

    Prevents elbow crimping and shoulder pauldron collapse during extreme slashes.
    Returns the adjusted `upper_mat`.
    """
    r_sh, r_el, r_wr = _v3(rest_sh), _v3(rest_el), _v3(rest_wr)
    sh = apply_point(upper_mat, r_sh)
    el = apply_point(upper_mat, r_el)
    wr = apply_point(lower_mat, r_wr)
    upper_dir = normalize(el - sh)
    fore_dir = normalize(wr - el)

    uq = mat3_to_quat(upper_mat[:3, :3])
    fq = mat3_to_quat(lower_mat[:3, :3])
    minimal_fq = quat_mul(quat_from_two_vectors(quat_rotate_vec(uq, r_wr - r_el), fore_dir), uq)

    # Measure axial twist between minimal forearm frame and target forearm frame
    ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(ref, fore_dir))) > 0.92:
        ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    v_min = normalize(reject(quat_rotate_vec(minimal_fq, ref), fore_dir))
    v_tgt = normalize(reject(quat_rotate_vec(fq, ref), fore_dir))
    axial = math.atan2(float(np.dot(fore_dir, np.cross(v_min, v_tgt))), float(np.dot(v_min, v_tgt)))

    new_uq = quat_mul(quat_from_axis_angle(upper_dir, float(share) * axial), uq)
    return limb_fit(r_sh, r_el, sh, el, ref_quat=new_uq, allow_stretch=True)


# ---------------------------------------------------------------------------
# Weapon-First Arm Solver & Floor-Pinned Leg Solver
# ---------------------------------------------------------------------------

def weapon_world_transform(
    rest_grip: Iterable[float],
    rest_blade_dir: Iterable[float],
    rest_edge_dir: Iterable[float],
    target_grip: Iterable[float],
    target_blade_dir: Iterable[float],
    cut_plane_deg: float = 0.0,
    target_edge_hint: Iterable[float] | None = None,
) -> np.ndarray:
    """Build a rigid 4x4 weapon transform mapping rest grip/blade onto a 3D combat arc.

    Aligns the cutting edge into the plane of the cut (matching Ronin r01/r07), or onto
    `target_edge_hint` when specified.
    """
    b_dir = normalize(target_blade_dir)
    if target_edge_hint is not None:
        edge = reject(target_edge_hint, b_dir)
        if _norm(edge) < 1e-4:
            edge = reject((0.0, 0.0, -1.0), b_dir)
    else:
        ang = math.radians(cut_plane_deg)
        edge = np.array([math.sin(-ang), 0.0, -math.cos(ang)], dtype=np.float64)
        edge = reject(edge, b_dir)
        if _norm(edge) < 0.07:
            side = np.array([math.cos(ang), 0.0, math.sin(ang)], dtype=np.float64)
            edge = reject(side, b_dir)
    q = orient_segment_with_ref(rest_blade_dir, b_dir, rest_edge_dir, edge)
    return mat4_from_quat_pivot(q, rest_grip, target_grip)


def solve_weapon_arm(
    chest_mat: np.ndarray,
    rest_sh: Iterable[float],
    rest_el: Iterable[float],
    rest_wr: Iterable[float],
    rest_grip: Iterable[float],
    weapon_mat: np.ndarray,
    elbow_pole_world_dir: Iterable[float],
    hand_rest_quat: Iterable[float] | None = None,
    twist_share: float = 0.45,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve `(Upper arm, Forearm, Hand)` world transforms locked to a 1-handed weapon.

    Because `Hand` rides rigidly on `weapon_mat`, the gauntlet fist wraps the hilt with
    zero grip gap while 2-bone IK + twist distribution drives natural shoulder/elbow flow.
    """
    r_sh, r_el, r_wr, r_gr = _v3(rest_sh), _v3(rest_el), _v3(rest_wr), _v3(rest_grip)
    hand_mat = weapon_mat.copy()
    if hand_rest_quat is not None:
        hq = quat_mul(mat3_to_quat(weapon_mat[:3, :3]), quat_normalize(hand_rest_quat))
        hand_mat = mat4_from_quat_pivot(hq, r_gr, apply_point(weapon_mat, r_gr))

    sh_w = apply_point(chest_mat, r_sh)
    wr_w = apply_point(hand_mat, r_wr)
    el_w = hinge_ik(sh_w, wr_w, elbow_pole_world_dir, _norm(r_el - r_sh), _norm(r_wr - r_el))

    hand_q = mat3_to_quat(hand_mat[:3, :3])
    # Align upper arm flexion plane cleanly with the elbow bend (Ronin r07 `oriented`)
    u_q = orient_segment_with_ref(r_el - r_sh, el_w - sh_w, r_wr - r_el, wr_w - el_w)
    m_up = limb_fit(r_sh, r_el, sh_w, el_w, ref_quat=u_q, allow_stretch=True)
    m_lo = limb_fit(r_el, r_wr, el_w, wr_w, ref_quat=hand_q, allow_stretch=True)
    if twist_share > 0.0:
        m_up = distribute_arm_twist(m_up, m_lo, r_sh, r_el, r_wr, share=twist_share)
    return m_up, m_lo, hand_mat


def solve_pinned_leg(
    root_mat: np.ndarray,
    rest_hip: Iterable[float],
    rest_knee: Iterable[float],
    rest_ankle: Iterable[float],
    foot_mat: np.ndarray,
    knee_pole_world_dir: Iterable[float],
    ref_thigh_quat: Iterable[float] | None = None,
    ref_shin_quat: Iterable[float] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve `(Thigh, Shin, Foot)` world transforms pinning the ankle to `foot_mat`."""
    r_h, r_k, r_a = _v3(rest_hip), _v3(rest_knee), _v3(rest_ankle)
    hip_w = apply_point(root_mat, r_h)
    ankle_w = apply_point(foot_mat, r_a)
    foot_q = mat3_to_quat(foot_mat[:3, :3])
    m_th, m_sh, _ = solve_two_bone_ik(
        r_h,
        r_k,
        r_a,
        hip_w,
        ankle_w,
        knee_pole_world_dir,
        ref_upper_quat=ref_thigh_quat if ref_thigh_quat is not None else mat3_to_quat(root_mat[:3, :3]),
        ref_lower_quat=ref_shin_quat if ref_shin_quat is not None else foot_q,
        allow_stretch=True,
    )
    return m_th, m_sh, foot_mat.copy()


def interp_world_transform(
    mat_a: np.ndarray,
    mat_b: np.ndarray,
    k: float,
    local_pivot: Iterable[float],
) -> np.ndarray:
    """Interpolate two rigid world transforms using quaternion slerp + pivot lerp."""
    lp = _v3(local_pivot)
    qa = mat3_to_quat(mat_a[:3, :3])
    qb = mat3_to_quat(mat_b[:3, :3])
    q = quat_slerp(qa, qb, k)
    pa = apply_point(mat_a, lp)
    pb = apply_point(mat_b, lp)
    p = (1.0 - float(k)) * pa + float(k) * pb
    return mat4_from_quat_pivot(q, lp, p)


# ---------------------------------------------------------------------------
# Donor Foot-IK + Stance-Pin + Toe-Roll Locomotion Retargeter (Ronin r09+r10)
# ---------------------------------------------------------------------------

def solve_donor_run_leg_foot(
    sample_bones: dict[str, dict],
    side: str,
    phase: int,
    support_ticks: int,
    rest_hip: Iterable[float],
    rest_knee: Iterable[float],
    rest_ankle: Iterable[float],
    root_mat: np.ndarray,
    ground_z: float,
    sole_toe_y: float = -0.26,
    sole_heel_y: float = 0.04,
    stance_start_y: float = -0.32,
    stance_step_per_tick: float = 0.060,
    recovery_y_scale: float = 0.30,
    recovery_y_bias: float = -0.06,
    recovery_z_base: float = 0.24,
    recovery_z_scale: float = 0.145,
    stance_x_inward: float = 0.055,
    yaw_deg: float = 8.0,
    sole_vertices: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute grounded foot-IK `(Thigh, Shin, Foot)` for one run frame (Ronin r09+r10).

    - Phases 0..5 (stance): pins foot along linear ground progression and rolls the boot
      around its heel (landing) or toe (push-off) contact patch on `ground_z`.
    - Phases 6..19 (flight/recovery): tracks donor ankle sweep and drives full rear-foot
      plantarflexion (`67 -> 98 -> 115 -> 122 deg` early recovery), keeping sole above
      `ground_z + 0.010` and aligning the kneecap with the travel plane.
    """
    sign = 1.0 if side == "L" else -1.0
    r_h, r_k, r_a = _v3(rest_hip), _v3(rest_knee), _v3(rest_ankle)

    donor_foot = _v3(sample_bones[f"Foot.{side}"]["head"])
    donor_knee = _v3(sample_bones[f"Shin.{side}"]["head"])
    donor_hip = _v3(sample_bones[f"Thigh.{side}"]["head"])
    donor_pitch = quat_to_euler_xyz_deg(sample_bones[f"Foot.{side}"]["rotation"])[0]

    # Step 1: Ronin r09 base stance progression vs recovery trajectory
    if phase <= 5:
        pos_y = stance_start_y + stance_step_per_tick * support_ticks
        base_ang = (-6.0, 0.0, 0.0, 0.0, 5.0, 17.0)[phase]
        height = 0.0
    else:
        pos_y = recovery_y_scale * float(donor_foot[1]) + recovery_y_bias
        base_ang = max(-10.0, min(42.0, donor_pitch * 0.34))
        height = max(0.009, (float(donor_foot[2]) - recovery_z_base) * recovery_z_scale)

    yaw_mat = pivot_axis(r_a, yaw_deg + sign, "Z")
    sole_pivot = np.array([r_a[0], sole_heel_y if base_ang < 0.0 else sole_toe_y, ground_z], dtype=np.float64)
    rot_mat = yaw_mat @ pivot_axis(sole_pivot, base_ang, "X")
    if phase > 5:
        pos_y -= float(apply_point(rot_mat, r_a)[1] - r_a[1])

    shift_x = -sign * stance_x_inward - 0.14 * pos_y
    foot_mat = mat4_translation((shift_x, pos_y, height)) @ rot_mat

    # Step 2: Ronin r10 rear-ankle extension during toe-off (phase 4-5) & swing (phase 6-16)
    target_pitch = None
    if 4 <= phase <= 5:
        target_pitch = (12.0, 38.0)[phase - 4]
    elif 6 <= phase <= 9:
        target_pitch = (67.0, 96.0, 112.0, 118.0)[phase - 6]
    elif 10 <= phase <= 16:
        target_pitch = max(-10.0, min(118.0, donor_pitch))

    if target_pitch is not None:
        fwd_w = apply_dir(foot_mat, (0.0, -1.0, 0.0))
        prev_pitch = math.degrees(math.atan2(-float(fwd_w[2]), math.hypot(float(fwd_w[0]), float(fwd_w[1]))))
        lateral_w = apply_dir(foot_mat, (1.0, 0.0, 0.0))
        if phase <= 5:
            piv_w = apply_point(foot_mat, (r_a[0], sole_toe_y, ground_z))
        else:
            piv_w = apply_point(foot_mat, r_a)
        foot_mat = pivot_axis(piv_w, target_pitch - prev_pitch, lateral_w) @ foot_mat
        if phase > 5 and sole_vertices is not None and len(sole_vertices) > 0:
            z_vals = sole_vertices @ foot_mat[2, :3] + foot_mat[2, 3]
            low = float(z_vals.min())
            if low < ground_z + 0.010:
                foot_mat = mat4_translation((0.0, 0.0, (ground_z + 0.010) - low)) @ foot_mat

    # Step 3: Knee pole always stays on the anatomical forward (-Y) side of the hip->ankle axis,
    # blending cleanly into the travel plane at full extension so knees NEVER flip backward!
    hip_w = apply_point(root_mat, r_h)
    ankle_w = apply_point(foot_mat, r_a)
    axis = normalize(ankle_w - hip_w)
    ref_fwd = np.array([0.10 + sign * 0.06, -1.0, 0.0], dtype=np.float64)
    fwd_n = normalize(reject(ref_fwd, axis))

    raw_hint = (donor_knee - donor_hip) * 0.35 + np.array([sign * 0.024, 0.0, 0.0], dtype=np.float64)
    pole_proj = reject(raw_hint, axis)
    if _norm(pole_proj) < 1e-4 or float(np.dot(normalize(pole_proj), fwd_n)) < 0.25:
        knee_hint = fwd_n
    else:
        pole_n = normalize(pole_proj)
        if target_pitch is not None and target_pitch > 30.0:
            w = min(1.0, max(0.0, (target_pitch - 30.0) / 60.0)) * 0.90
            knee_hint = normalize((1.0 - w) * pole_n + w * fwd_n)
        else:
            knee_hint = normalize(0.75 * pole_n + 0.25 * fwd_n)

    return solve_pinned_leg(root_mat, r_h, r_k, r_a, foot_mat, knee_hint)


# ---------------------------------------------------------------------------
# Blender 5.1 Pose Application & Stepped Channelbag Helpers
# ---------------------------------------------------------------------------

def apply_world_transforms_in_blender(
    rig_obj,
    world_transforms: dict[str, np.ndarray],
    frame: int | None = None,
    custom_props: dict[tuple[str, str], float] | None = None,
) -> None:
    """Apply world-space 4x4 bone delta matrices cleanly onto a Blender armature.

    Uses Astra's exact quaternion `matrix_basis` formula:
        delta = parent_world_inv @ bone_world
        pb.matrix_basis = rest_local_inv @ delta @ rest_local
    with `q.make_compatible(prior)` to eliminate quaternion double-cover flips.
    """
    from mathutils import Matrix

    bones = rig_obj.data.bones
    pbones = rig_obj.pose.bones

    for bone in bones:
        if bone.name not in world_transforms:
            continue
        t_cur = Matrix(world_transforms[bone.name].tolist())
        if bone.parent and bone.parent.name in world_transforms:
            t_par = Matrix(world_transforms[bone.parent.name].tolist())
            delta = t_par.inverted_safe() @ t_cur
        else:
            delta = t_cur

        pb = pbones[bone.name]
        rest = bone.matrix_local
        prior = pb.rotation_quaternion.copy()
        pb.rotation_mode = "QUATERNION"
        pb.matrix_basis = rest.inverted_safe() @ delta @ rest
        q = pb.rotation_quaternion.copy()
        q.make_compatible(prior)
        pb.rotation_quaternion = q

        if frame is not None:
            for ch in ("location", "rotation_quaternion", "scale"):
                pb.keyframe_insert(ch, frame=frame, group=bone.name)

    if custom_props:
        for (bname, prop_name), val in custom_props.items():
            pb = pbones[bname]
            pb[prop_name] = float(val)
            if frame is not None:
                pb.keyframe_insert(data_path=f'["{prop_name}"]', frame=frame, group=bname)


def set_action_constant_interpolation(action, rig_obj=None) -> None:
    """Set CONSTANT interpolation on every keyframe in a Blender 4.x or 5.1 layered action."""
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in layer.strips:
                cbags = []
                if rig_obj is not None and rig_obj.animation_data and getattr(rig_obj.animation_data, "action_slot", None):
                    cbag = strip.channelbag(rig_obj.animation_data.action_slot)
                    if cbag is not None:
                        cbags.append(cbag)
                if not cbags and hasattr(strip, "channelbags"):
                    cbags.extend(strip.channelbags)
                for cbag in cbags:
                    for fc in cbag.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "CONSTANT"
                        fc.update()
    elif hasattr(action, "fcurves"):
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
            fc.update()
