"""Local camera-only preview. Overrides apply only to this process."""
import os

if __name__ == "__main__":
    os.environ.update(
        ENGINE_MODE="M1b", M1_USE_POSTURE_MLP="true", CHARADES_PREVIEW="true",
        CAMERA_INDEX="2", FRAME_WIDTH="640", FRAME_HEIGHT="480", CAMERA_PREVIEW_ONLY="true",
        DEFAULT_ROI_PERCENT="[[0.2,0.25],[0.8,0.25],[0.9,1.0],[0.1,1.0]]",
        IOT_SOURCE="disabled", ALLOW_IOT_SIMULATION="false", TELEGRAM_ENABLED="false",
        TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="",
    )
    from pathlib import Path
    import uvicorn
    os.chdir(Path(__file__).resolve().parent)
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, access_log=False)
