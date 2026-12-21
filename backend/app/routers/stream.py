import cv2
import time
import logging
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Tuple

from app.config import settings
from app.routers.system import get_active_engine, is_m0_active
from app.services.behavior_engine import behavior_engine
from app.services.camera_stream import camera_manager
from app.services.loitering_engine import loitering_engine

logger = logging.getLogger("stream_router")
router = APIRouter(prefix="/api/stream", tags=["Stream"])


class ROIPointsPayload(BaseModel):
    points: List[Tuple[float, float]]


def generate_video_frames():
    """
    Streams latest pre-rendered frame from the single background vision worker.
    Never triggers inference from HTTP client threads, guaranteeing N concurrent dashboard
    viewers share 1 worker and never duplicate events (A-F04).
    """
    while True:
        active_eng = get_active_engine()
        annotated_frame = active_eng.get_latest_annotated_frame()
        if annotated_frame is None:
            pkt = camera_manager.get_frame_packet()
            if pkt.frame is None:
                time.sleep(0.03)
                continue
            annotated_frame = pkt.frame

        ret, buffer = cv2.imencode(".jpg", annotated_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ret:
            time.sleep(0.03)
            continue

        frame_bytes = buffer.tobytes()
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n"
        )
        time.sleep(0.033)


@router.get("/video_feed")
def video_feed():
    """Provides non-blocking MJPEG stream from the active vision engine (M0 or M1a/M1b)."""
    return StreamingResponse(
        generate_video_frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.get("/roi")
def get_roi():
    """Returns current normalized and pixel ROI polygon vertices."""
    eng = get_active_engine()
    pixel_pts = eng.roi_polygon.tolist() if eng.roi_polygon is not None else []
    return {
        "points": [list(p) for p in eng.current_roi_percent],
        "pixel_points": pixel_pts,
        "default_points": [list(p) for p in settings.DEFAULT_ROI_PERCENT],
    }


@router.post("/roi")
def set_roi(payload: ROIPointsPayload):
    """Dynamically updates and persists the polygon Region of Interest (ROI) across engines."""
    if len(payload.points) < 3:
        raise HTTPException(status_code=400, detail="ROI polygon must contain at least 3 vertices.")

    loitering_engine.save_roi_percent(payload.points, persist=True)
    behavior_engine.save_roi_percent(payload.points, persist=False)
    return {
        "status": "success",
        "message": "ROI updated and saved to disk successfully",
        "points": payload.points,
    }
