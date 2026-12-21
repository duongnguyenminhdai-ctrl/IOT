import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, engine, ensure_sqlite_migrations
from app.mqtt_client import mqtt_manager
from app.telegram_notifier import telegram_notifier
from app.services.behavior_engine import behavior_engine
from app.services.camera_stream import camera_manager
from app.services.loitering_engine import loitering_engine
from app.routers import stream, incidents, system

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing Database & Checking V2 Migrations...")
    Base.metadata.create_all(bind=engine)
    ensure_sqlite_migrations()

    logger.info("Starting Telegram Notification Worker...")
    telegram_notifier.start()

    if settings.IOT_SOURCE == "mqtt_hardware":
        logger.info("Starting MQTT Manager...")
        mqtt_manager.start()
    elif settings.IOT_SOURCE == "simulation":
        logger.warning("Running in isolated IOT_SOURCE=simulation mode (physical MQTT disabled).")
    else:
        logger.info("Running in camera-only mode (IOT_SOURCE=disabled, physical MQTT disabled).")

    logger.info("Starting Video Camera Grabber Thread...")
    camera_manager.start()

    # Exclusive Single Vision Worker Selection (never run M0 and M1 simultaneously)
    req_mode = (settings.ENGINE_MODE or "M0").strip().upper()
    active_worker = loitering_engine
    if req_mode != "M0":
        eff = behavior_engine.initialize_models(m0_detector_ok=loitering_engine.is_model_ready)
        if eff not in ("M0", "UNAVAILABLE"):
            active_worker = behavior_engine
        elif eff == "UNAVAILABLE":
            active_worker = behavior_engine
            logger.error(f"All vision models unavailable for requested {req_mode}: {behavior_engine.fallback_reason}")
        else:
            logger.warning(f"Downgraded from {req_mode} to M0: {behavior_engine.fallback_reason}")

    logger.info(f"Starting Exclusive Vision Worker ({active_worker.__class__.__name__})...")
    active_worker.start_background_loop(camera_manager)

    yield

    logger.info("Stopping Exclusive Vision Worker...")
    active_worker.stop_background_loop()

    logger.info("Stopping Video Camera Grabber...")
    camera_manager.stop()

    if settings.IOT_SOURCE == "mqtt_hardware":
        logger.info("Stopping MQTT Manager...")
        mqtt_manager.stop()

    logger.info("Stopping Telegram Notification Worker...")
    telegram_notifier.stop()
    logger.info("Shutdown complete.")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(stream.router)
app.include_router(incidents.router)
app.include_router(system.router)


@app.get("/")
def health_check():
    return {
        "status": "online",
        "system": settings.APP_NAME,
        "version": settings.VERSION,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000)
