import cv2
import numpy as np
import pytest


def _make_checkerboard(h: int = 720, w: int = 1280, low: int = 70, high: int = 190, tile: int = 32) -> np.ndarray:
    y_idx = np.arange(h) // tile
    x_idx = np.arange(w) // tile
    grid = (y_idx[:, None] + x_idx[None, :]) % 2
    gray = np.where(grid == 0, low, high).astype(np.uint8)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def test_time_aware_ema_fps_invariance():
    """Time-aware EMA baseline adaptation over 6 seconds must match between 15 FPS and 60 FPS."""
    from app.services.camera_health import CameraHealthMonitor

    base_img = _make_checkerboard(low=60, high=160)
    brighter_img = _make_checkerboard(low=90, high=200)

    mon_15 = CameraHealthMonitor(tau_ema_sec=10.0)
    mon_60 = CameraHealthMonitor(tau_ema_sec=10.0)

    # Warm-up 2.0s on base_img
    for i in range(31):
        t = i / 15.0
        mon_15.evaluate(base_img, frame_id=i + 1, capture_mono_ts=t, now_mono_ts=t, is_connected=True)
    for i in range(121):
        t = i / 60.0
        mon_60.evaluate(base_img, frame_id=i + 1, capture_mono_ts=t, now_mono_ts=t, is_connected=True)

    # Adapt 6.0s on brighter_img
    for i in range(1, 91):
        t = 2.0 + i / 15.0
        mon_15.evaluate(brighter_img, frame_id=31 + i, capture_mono_ts=t, now_mono_ts=t, is_connected=True)
    for i in range(1, 361):
        t = 2.0 + i / 60.0
        mon_60.evaluate(brighter_img, frame_id=121 + i, capture_mono_ts=t, now_mono_ts=t, is_connected=True)

    assert abs(mon_15.baseline_brightness - mon_60.baseline_brightness) < 1.5


def test_distinguishes_static_noisy_scene_from_byte_identical_frozen_stream():
    """Natural CMOS sensor noise stays CAMERA_NORMAL; byte-identical repeated frames trigger FROZEN_SUSPECTED."""
    from app.services.camera_health import CameraHealthMonitor

    rng = np.random.default_rng(42)
    base = _make_checkerboard()
    mon = CameraHealthMonitor()

    # 5 seconds of static scene with realistic +-2 pixel sensor noise
    fid = 0
    for step in range(75):
        t = step * 0.1
        fid += 1
        noisy = np.clip(base.astype(np.int16) + rng.integers(-2, 3, size=base.shape), 0, 255).astype(np.uint8)
        res = mon.evaluate(noisy, frame_id=fid, capture_mono_ts=t, now_mono_ts=t, is_connected=True)

    assert res.status == "CAMERA_NORMAL"

    # Now 3.5 seconds of completely byte-identical frozen buffer (still incrementing frame_id)
    frozen_frame = noisy.copy()
    for step in range(1, 38):
        t = 7.5 + step * 0.1
        fid += 1
        res = mon.evaluate(frozen_frame, frame_id=fid, capture_mono_ts=t, now_mono_ts=t, is_connected=True)

    assert res.status == "CAMERA_FROZEN_SUSPECTED"


def test_offline_low_light_blur_and_obstruction_states():
    """CameraHealthMonitor detects OFFLINE, LOW_LIGHT, BLUR, and OBSTRUCTION while freezing baseline."""
    from app.services.camera_health import CameraHealthMonitor

    rng = np.random.default_rng(7)
    sharp = _make_checkerboard(low=60, high=200)

    def _warm_monitor() -> CameraHealthMonitor:
        m = CameraHealthMonitor()
        for i in range(25):
            t = i * 0.1
            frm = np.clip(sharp.astype(np.int16) + rng.integers(-1, 2, size=sharp.shape), 0, 255).astype(np.uint8)
            m.evaluate(frm, frame_id=i + 1, capture_mono_ts=t, now_mono_ts=t, is_connected=True)
        return m

    # 1. OFFLINE when stale > 2.0s
    m_off = _warm_monitor()
    r_off = m_off.evaluate(sharp, frame_id=25, capture_mono_ts=2.4, now_mono_ts=4.8, is_connected=True)
    assert r_off.status == "CAMERA_OFFLINE"

    # 2. LOW_LIGHT
    m_dark = _warm_monitor()
    dark = (_make_checkerboard(low=4, high=18)).astype(np.uint8)
    for i in range(1, 26):
        t = 2.5 + i * 0.1
        frm = np.clip(dark.astype(np.int16) + rng.integers(0, 2, size=dark.shape), 0, 255).astype(np.uint8)
        r_dark = m_dark.evaluate(frm, frame_id=25 + i, capture_mono_ts=t, now_mono_ts=t, is_connected=True)
    assert r_dark.status == "CAMERA_LOW_LIGHT"

    # 3. BLUR (bright enough + contrast remains on giant blocks, or defocus blur drops Laplacian sharply)
    m_blur = _warm_monitor()
    # Large gradient waves have contrast sigma > 30 and brightness ~130, but very low Laplacian second derivative
    x_lin = np.linspace(60, 200, 1280, dtype=np.float32)
    smooth_grad = np.tile(x_lin[None, :], (720, 1))
    blur_bgr = cv2.cvtColor(smooth_grad.astype(np.uint8), cv2.COLOR_GRAY2BGR)
    for i in range(1, 36):
        t = 2.5 + i * 0.1
        frm = np.clip(blur_bgr.astype(np.int16) + rng.integers(-1, 2, size=blur_bgr.shape), 0, 255).astype(np.uint8)
        r_blur = m_blur.evaluate(frm, frame_id=25 + i, capture_mono_ts=t, now_mono_ts=t, is_connected=True)
    assert r_blur.status == "CAMERA_BLUR"

    # 4. OBSTRUCTION (flat mid-gray cover blocks both edges and contrast; baseline sharpness stays frozen!)
    m_obs = _warm_monitor()
    pre_sharpness = m_obs.baseline_laplacian
    flat_cover = np.full((720, 1280, 3), 115, dtype=np.uint8)
    for i in range(1, 40):
        t = 2.5 + i * 0.1
        frm = np.clip(flat_cover.astype(np.int16) + rng.integers(-1, 2, size=flat_cover.shape), 0, 255).astype(np.uint8)
        r_obs = m_obs.evaluate(frm, frame_id=25 + i, capture_mono_ts=t, now_mono_ts=t, is_connected=True)
    assert r_obs.status == "CAMERA_OBSTRUCTION"
    assert abs(m_obs.baseline_laplacian - pre_sharpness) < 1e-3


def test_close_person_occlusion_does_not_false_trigger_obstruction():
    """If a person bbox occupied >55% of the frame right before edge drop, avoid immediate OBSTRUCTION label."""
    from app.services.camera_health import CameraHealthMonitor

    rng = np.random.default_rng(11)
    sharp = _make_checkerboard(low=60, high=200)
    m = CameraHealthMonitor()
    for i in range(25):
        t = i * 0.1
        frm = np.clip(sharp.astype(np.int16) + rng.integers(-1, 2, size=sharp.shape), 0, 255).astype(np.uint8)
        m.evaluate(frm, frame_id=i + 1, capture_mono_ts=t, now_mono_ts=t, is_connected=True, max_person_area_ratio=0.65)

    flat_shirt = np.full((720, 1280, 3), 100, dtype=np.uint8)
    for i in range(1, 12):
        t = 2.5 + i * 0.1
        frm = np.clip(flat_shirt.astype(np.int16) + rng.integers(-1, 2, size=flat_shirt.shape), 0, 255).astype(np.uint8)
        res = m.evaluate(frm, frame_id=25 + i, capture_mono_ts=t, now_mono_ts=t, is_connected=True, max_person_area_ratio=0.62)

    assert res.status != "CAMERA_OBSTRUCTION"
