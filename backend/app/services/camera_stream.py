import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np
from app.config import settings

logger = logging.getLogger("camera_stream")


@dataclass(frozen=True)
class FramePacket:
    frame: np.ndarray
    frame_id: int
    capture_monotonic_ts: float
    is_hardware_connected: bool
    camera_session_id: int


class VideoCamera:
    def __init__(
        self,
        camera_index: Optional[int] = None,
        auto_open: bool = False,
        stale_timeout_sec: float = 2.0,
    ):
        self.camera_index = camera_index if camera_index is not None else settings.CAMERA_INDEX
        self.stale_timeout_sec = float(stale_timeout_sec)
        self.cap = None
        self.frame: Optional[np.ndarray] = None
        self._frame_id: int = 0
        self._last_ok_read_mono: float = 0.0
        self._hw_connected: bool = False
        self._session_id: int = 0
        self._consecutive_failures: int = 0
        self.is_running: bool = False
        self.lock = threading.Lock()
        self.thread: Optional[threading.Thread] = None

        if auto_open:
            self._init_camera()

    def _build_disconnected_banner(self, reason: str = "Disconnected") -> np.ndarray:
        dummy = np.zeros((settings.FRAME_HEIGHT, settings.FRAME_WIDTH, 3), dtype=np.uint8)
        cv2.putText(
            dummy,
            f"USB Camera #{self.camera_index} {reason}",
            (max(40, settings.FRAME_WIDTH // 5), settings.FRAME_HEIGHT // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.0,
            (0, 0, 255),
            2,
        )
        return dummy

    def _init_camera(self):
        try:
            if self.cap is not None:
                try:
                    self.cap.release()
                except Exception:
                    pass
            self.cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
            if not self.cap.isOpened():
                self.cap = cv2.VideoCapture(self.camera_index)

            if self.cap.isOpened():
                self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.FRAME_WIDTH)
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.FRAME_HEIGHT)
                self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                self.cap.set(cv2.CAP_PROP_FPS, 30)
                with self.lock:
                    self._session_id += 1
                    self._consecutive_failures = 0
                logger.info(f"USB Camera opened at index {self.camera_index} (session #{self._session_id})")
            else:
                with self.lock:
                    self._hw_connected = False
                    self.frame = self._build_disconnected_banner("Disconnected")
                logger.warning(f"Unable to open camera at index {self.camera_index}. Fallback banner enabled.")
        except Exception as e:
            with self.lock:
                self._hw_connected = False
                self.frame = self._build_disconnected_banner("Error")
            logger.error(f"Error opening camera: {e}")

    def start(self):
        if self.is_running:
            return
        if self.cap is None:
            self._init_camera()
        self.is_running = True
        self.thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.thread.start()
        logger.info("Camera capture thread started.")

    def _capture_loop(self):
        while self.is_running:
            if self.cap and self.cap.isOpened():
                ret, frm = self.cap.read()
                now_mono = time.monotonic()
                if ret and frm is not None:
                    with self.lock:
                        if not self._hw_connected:
                            self._session_id += 1
                        self.frame = frm
                        self._frame_id += 1
                        self._last_ok_read_mono = now_mono
                        self._hw_connected = True
                        self._consecutive_failures = 0
                else:
                    with self.lock:
                        self._consecutive_failures += 1
                        if (
                            self._consecutive_failures >= 30
                            or (self._last_ok_read_mono > 0 and now_mono - self._last_ok_read_mono > self.stale_timeout_sec)
                        ):
                            self._hw_connected = False
                            self.frame = self._build_disconnected_banner("Signal Lost")
                    time.sleep(0.03)
            else:
                banner = self._build_disconnected_banner("Disconnected")
                with self.lock:
                    self.frame = banner
                    self._hw_connected = False
                time.sleep(0.2)

    def _inject_frame_for_test(
        self,
        frame: np.ndarray,
        capture_mono_ts: Optional[float] = None,
        new_session: bool = False,
    ):
        ts = capture_mono_ts if capture_mono_ts is not None else time.monotonic()
        with self.lock:
            if self._session_id == 0 or new_session or not self._hw_connected:
                self._session_id += 1
            self.frame = frame.copy()
            self._frame_id += 1
            self._last_ok_read_mono = ts
            self._hw_connected = True

    def _set_disconnected_for_test(self):
        with self.lock:
            self._hw_connected = False
            self.frame = self._build_disconnected_banner("Signal Lost")

    def _set_last_read_mono_for_test(self, ts: float):
        with self.lock:
            self._last_ok_read_mono = ts

    def get_frame_packet(self) -> FramePacket:
        """Atomically returns frame + metadata, enforcing independent staleness watchdog against hung cap.read()."""
        now_mono = time.monotonic()
        with self.lock:
            is_stale = (
                not self._hw_connected
                or self.frame is None
                or (now_mono - self._last_ok_read_mono > self.stale_timeout_sec)
            )
            if is_stale:
                banner = self._build_disconnected_banner("Offline / Stale")
                return FramePacket(
                    frame=banner,
                    frame_id=self._frame_id,
                    capture_monotonic_ts=self._last_ok_read_mono,
                    is_hardware_connected=False,
                    camera_session_id=self._session_id,
                )
            return FramePacket(
                frame=self.frame.copy(),
                frame_id=self._frame_id,
                capture_monotonic_ts=self._last_ok_read_mono,
                is_hardware_connected=True,
                camera_session_id=self._session_id,
            )

    def get_frame(self) -> Optional[np.ndarray]:
        """Backward-compatible frame getter for M0; automatically clears stale frames when camera disconnects."""
        pkt = self.get_frame_packet()
        return pkt.frame

    def stop(self):
        self.is_running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.5)
        if self.cap and self.cap.isOpened():
            self.cap.release()
        self.cap = None
        with self.lock:
            self._hw_connected = False
        logger.info("Camera released.")


camera_manager = VideoCamera(auto_open=False)
