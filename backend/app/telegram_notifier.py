import logging
import os
import queue
import re
import threading
import time
from typing import List, Optional, Tuple

import requests
from app.config import settings

logger = logging.getLogger("telegram_notifier")

_BOT_URL_TOKEN_RE = re.compile(r"bot[0-9]{5,15}:[A-Za-z0-9_-]{10,}")


class TelegramNotifier:
    def __init__(self, queue_maxsize: int = 32, start_worker: bool = False):
        self.bot_token = settings.TELEGRAM_BOT_TOKEN
        self.chat_id = settings.TELEGRAM_CHAT_ID
        self.enabled = (
            settings.TELEGRAM_ENABLED
            and bool(self.bot_token)
            and self.bot_token != "your_telegram_bot_token_here"
            and bool(self.chat_id)
            and self.chat_id != "your_chat_id_here"
        )
        self.last_latency_ms: Optional[float] = None
        self.latency_history_ms: List[float] = []
        self.dropped_notifications_count: int = 0
        self.unsent_on_shutdown_count: int = 0

        self._queue: queue.Queue[Optional[Tuple[str, Optional[str], str]]] = queue.Queue(maxsize=queue_maxsize)
        self._worker_running = False
        self._worker_thread: Optional[threading.Thread] = None
        if start_worker:
            self.start()

    def _redact(self, text: str) -> str:
        if not text:
            return ""
        out = str(text)
        if self.bot_token and len(self.bot_token) >= 6:
            out = out.replace(self.bot_token, "<REDACTED_TOKEN>")
        out = _BOT_URL_TOKEN_RE.sub("bot<REDACTED_TOKEN>", out)
        return out

    def start(self):
        if self._worker_running:
            return
        self._worker_running = True
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()

    def stop(self, drain_timeout_sec: float = 1.5):
        self._worker_running = False
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=drain_timeout_sec)

        # Account explicitly for any queued items remaining on shutdown so they are never silently lost
        remaining = 0
        while True:
            try:
                leftover = self._queue.get_nowait()
                if leftover is not None:
                    remaining += 1
            except queue.Empty:
                break
        if remaining > 0:
            self.unsent_on_shutdown_count += remaining
            logger.warning(f"Telegram worker stopped with {remaining} unsent queued alert(s).")

    def _worker_loop(self):
        while self._worker_running:
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            message, image_path, _priority = item
            self._send_sync(message, image_path, max_retries=2)

    def enqueue_alert(self, message: str, image_path: Optional[str] = None, priority: str = "WARNING") -> bool:
        """Non-blocking alert enqueue; drops excess items safely when queue is full instead of blocking video thread."""
        if not self.enabled:
            logger.info("[Telegram Mock] Alert queued (Telegram disabled).")
            return False

        item = (message, image_path, priority)
        try:
            self._queue.put_nowait(item)
            return True
        except queue.Full:
            if priority == "ALARM":
                # Evict oldest queued item once to make room for high-priority ALARM
                try:
                    _ = self._queue.get_nowait()
                    self.dropped_notifications_count += 1
                    self._queue.put_nowait(item)
                    logger.warning("Telegram queue full: evicted oldest item to enqueue ALARM notification.")
                    return True
                except (queue.Empty, queue.Full):
                    pass
            self.dropped_notifications_count += 1
            logger.warning(
                f"Telegram notification dropped (queue full, total dropped={self.dropped_notifications_count})."
            )
            return False

    def send_alert(self, message: str, image_path: Optional[str] = None) -> bool:
        """Synchronous alert send (preserved for CLI verification scripts and backward compatibility)."""
        return self._send_sync(message, image_path, max_retries=2)

    def _send_sync(self, message: str, image_path: Optional[str] = None, max_retries: int = 2) -> bool:
        if not self.enabled:
            logger.info(f"[Telegram Mock] {message}")
            return False

        attempts = max(1, int(max_retries))
        for attempt in range(1, attempts + 1):
            t0 = time.perf_counter()
            try:
                timeout_cfg = (4.0, 8.0)
                if image_path and os.path.exists(image_path):
                    url = f"https://api.telegram.org/bot{self.bot_token}/sendPhoto"
                    with open(image_path, "rb") as photo:
                        data = {"chat_id": self.chat_id, "caption": message, "parse_mode": "HTML"}
                        files = {"photo": photo}
                        response = requests.post(url, data=data, files=files, timeout=timeout_cfg)
                else:
                    url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
                    payload = {"chat_id": self.chat_id, "text": message, "parse_mode": "HTML"}
                    response = requests.post(url, json=payload, timeout=timeout_cfg)

                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self.last_latency_ms = round(elapsed_ms, 2)
                self.latency_history_ms.append(self.last_latency_ms)
                if len(self.latency_history_ms) > 50:
                    self.latency_history_ms = self.latency_history_ms[-50:]

                if response.status_code == 200:
                    logger.info(f"Telegram notification sent successfully in {elapsed_ms:.1f} ms.")
                    return True

                safe_resp = self._redact(response.text)
                logger.error(f"Telegram API error (attempt {attempt}/{attempts}, {elapsed_ms:.1f} ms): {safe_resp}")
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self.last_latency_ms = round(elapsed_ms, 2)
                safe_err = self._redact(repr(exc))
                logger.error(f"Error sending Telegram notification (attempt {attempt}/{attempts}): {safe_err}")

            if attempt < attempts:
                time.sleep(0.5 * attempt)

        return False


telegram_notifier = TelegramNotifier(queue_maxsize=32, start_worker=False)
