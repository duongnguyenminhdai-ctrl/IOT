"""
CLI gửi tín hiệu cảm biến giả lập cục bộ khi chạy chế độ phát triển không phần cứng:
  APP_ENV=development ENGINE_MODE=M1b ALLOW_IOT_SIMULATION=true IOT_SOURCE=simulation
Cách dùng:
  .\\venv\\Scripts\\python.exe scripts\\simulate_iot_events.py --event DOOR_OPEN
"""
import argparse
import os
import sys
import requests

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config import settings


def main():
    parser = argparse.ArgumentParser(description="Bơm sự kiện IoT giả lập cục bộ (Loopback Only)")
    parser.add_argument(
        "--event",
        required=True,
        choices=["DOOR_OPEN", "DOOR_CLOSED", "PIR_MOTION", "PIR_STILL", "PANIC"],
        help="Tên sự kiện cảm biến cần giả lập",
    )
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}/api/system/simulate-iot"
    resp = requests.post(
        url,
        json={"event": args.event},
        headers={"X-Sim-Token": settings.IOT_SIM_TOKEN},
        timeout=5,
    )
    print(f"HTTP {resp.status_code}: {resp.text}")


if __name__ == "__main__":
    main()
