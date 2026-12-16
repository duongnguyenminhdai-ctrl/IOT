import os
import re
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Incident
from app.config import settings

router = APIRouter(prefix="/api/incidents", tags=["Incidents"])

_VALID_SNAPSHOT_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.(jpg|jpeg|png)$", re.IGNORECASE)


def _resolve_safe_snapshot_path(filename: str) -> Path:
    if not filename or len(filename) > 180:
        raise HTTPException(status_code=400, detail="Invalid snapshot filename")
    if any(sep in filename for sep in ("/", "\\", "..", ":", "\x00")):
        raise HTTPException(status_code=400, detail="Invalid snapshot filename")
    if Path(filename).name != filename or not _VALID_SNAPSHOT_NAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Invalid snapshot filename")

    snapshot_root = Path(settings.SNAPSHOT_DIR).resolve()
    candidate = (snapshot_root / filename).resolve()
    if not candidate.is_relative_to(snapshot_root):
        raise HTTPException(status_code=400, detail="Invalid snapshot filename")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return candidate


@router.get("/")
def get_incidents(limit: int = 50, skip: int = 0, db: Session = Depends(get_db)):
    """Retrieves list of incident history logs sorted by most recent first."""
    items = db.query(Incident).order_by(Incident.timestamp.desc()).offset(skip).limit(limit).all()
    results = []
    real_count = 0
    simulated_count = 0
    for item in items:
        snapshot_filename = os.path.basename(item.snapshot_path) if item.snapshot_path else None
        is_sim = bool(getattr(item, "is_simulated", False))
        if is_sim:
            simulated_count += 1
        else:
            real_count += 1
        results.append({
            "id": item.id,
            "timestamp": item.timestamp.strftime("%Y-%m-%d %H:%M:%S") if item.timestamp else "",
            "event_type": item.event_type,
            "description": item.description,
            "person_id": item.person_id,
            "dwell_time": item.dwell_time,
            "event_uid": getattr(item, "event_uid", None),
            "alert_level": getattr(item, "alert_level", None),
            "peak_score": getattr(item, "peak_score", None),
            "reason_code": getattr(item, "reason_code", None),
            "is_simulated": is_sim,
            "snapshot_url": f"/api/incidents/snapshot/{snapshot_filename}" if snapshot_filename else None,
        })
    return {
        "total": len(results),
        "real_count": real_count,
        "simulated_count": simulated_count,
        "incidents": results,
    }


@router.get("/snapshot/{filename:path}")
def get_snapshot_file(filename: str):
    """Serves annotated incident snapshots with strict path traversal protection."""
    safe_path = _resolve_safe_snapshot_path(filename)
    media_type = "image/png" if safe_path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(str(safe_path), media_type=media_type)


@router.delete("/clear")
def clear_incidents(db: Session = Depends(get_db)):
    """Clears all logged incidents."""
    db.query(Incident).delete()
    db.commit()
    return {"status": "success", "message": "All incident logs cleared."}
