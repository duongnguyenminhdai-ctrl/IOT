"""
Công cụ cấu hình nhanh Telegram Bot & kiểm thử gửi ảnh Snapshot bằng chứng.
Phục vụ Nhiệm vụ 3 của Thành viên 2 (Edge AI & Backend).

Cách sử dụng cực nhanh (30 giây):
  Bước 1: Mở Telegram -> tìm @BotFather -> gõ /newbot -> nhận BOT_TOKEN.
  Bước 2: Mở bot vừa tạo (hoặc thêm bot vào nhóm chat của 3 thành viên) và nhắn 1 chữ "hello".
  Bước 3: Chạy lệnh tự động lấy CHAT_ID, lưu vào .env và bắn ảnh test về điện thoại:
     .\\venv\\Scripts\\python.exe scripts\\setup_telegram.py --token "DÁN_TOKEN_VÀO_ĐÂY" --test

  Nếu đã cấu hình .env rồi, chỉ cần test gửi ảnh & đo độ trễ:
     .\\venv\\Scripts\\python.exe scripts\\setup_telegram.py --test
"""
import argparse
import os
import re
import sys
from datetime import datetime

import cv2
import numpy as np
import requests

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config import settings
from app.telegram_notifier import TelegramNotifier


def update_env_var(env_path: str, key: str, value: str):
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            content = f.read()
    else:
        content = ""

    line = f"{key}={value}"
    pattern = rf"^{re.escape(key)}=.*$"
    if re.search(pattern, content, flags=re.MULTILINE):
        content = re.sub(pattern, line, content, flags=re.MULTILINE)
    else:
        content = content.rstrip() + ("\n" if content else "") + line + "\n"

    with open(env_path, "w", encoding="utf-8") as f:
        f.write(content)


def discover_chat_id(bot_token: str) -> str:
    me_resp = requests.get(f"https://api.telegram.org/bot{bot_token}/getMe", timeout=10)
    if me_resp.status_code != 200:
        raise RuntimeError(f"Token không hợp lệ! Phản hồi từ Telegram: {me_resp.text}")
    bot_info = me_resp.json().get("result", {})
    print(f"  [OK] Xác thực Bot thành công: @{bot_info.get('username')} ({bot_info.get('first_name')})")

    upd_resp = requests.get(f"https://api.telegram.org/bot{bot_token}/getUpdates", timeout=10)
    updates = upd_resp.json().get("result", [])
    if not updates:
        print("  [WARN] Bot chưa nhận được tin nhắn nào! Hãy mở Telegram nhắn 'hello' vào Bot (hoặc vào nhóm có Bot) rồi chạy lại lệnh này.")
        return ""

    # Ưu tiên tin nhắn mới nhất
    for upd in reversed(updates):
        msg = upd.get("message") or upd.get("channel_post") or upd.get("my_chat_member") or {}
        chat = msg.get("chat", {})
        if "id" in chat:
            cid = str(chat["id"])
            title = chat.get("title") or chat.get("username") or chat.get("first_name") or "Chat"
            ctype = chat.get("type", "private")
            print(f"  [OK] Đã tìm thấy Chat mới nhất: ID={cid} | Loại={ctype} | Tên={title}")
            return cid
    return ""


def build_test_snapshot(camera_index: int) -> str:
    os.makedirs(settings.SNAPSHOT_DIR, exist_ok=True)
    snap_path = os.path.abspath(os.path.join(settings.SNAPSHOT_DIR, "telegram_test_snapshot.jpg"))

    frame = None
    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(camera_index)
    if cap.isOpened():
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.FRAME_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.FRAME_HEIGHT)
        for _ in range(4):
            ret, frm = cap.read()
            if ret and frm is not None:
                frame = frm
        cap.release()

    if frame is None:
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[:] = (40, 35, 30)

    h, w = frame.shape[:2]
    # Vẽ khung mô phỏng cảnh báo chuẩn giống hệt sự kiện LOITERING
    x1, y1, x2, y2 = int(w * 0.38), int(h * 0.22), int(w * 0.62), int(h * 0.88)
    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 3)
    cv2.putText(
        frame,
        "ALERT: ID 1 Loitering 20.8s [TEST]",
        (x1, max(y1 - 12, 28)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (0, 0, 255),
        2,
    )
    cv2.putText(
        frame,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        (20, h - 20),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        2,
    )
    cv2.imwrite(snap_path, frame)
    return snap_path


def main():
    parser = argparse.ArgumentParser(description="Thiết lập & Test Telegram Bot cho Thành viên 2")
    parser.add_argument("--token", type=str, default="", help="TELEGRAM_BOT_TOKEN từ @BotFather")
    parser.add_argument("--chat-id", type=str, default="", help="TELEGRAM_CHAT_ID (bỏ trống để tự động tìm qua getUpdates)")
    parser.add_argument("--test", action="store_true", help="Chụp snapshot mẫu và gửi thử tin nhắn cảnh báo qua Telegram")
    args = parser.parse_args()

    env_path = os.path.join(BACKEND_DIR, ".env")
    token = args.token.strip() or settings.TELEGRAM_BOT_TOKEN.strip()
    chat_id = args.chat_id.strip() or settings.TELEGRAM_CHAT_ID.strip()

    if token == "your_telegram_bot_token_here":
        token = ""
    if chat_id == "your_chat_id_here":
        chat_id = ""

    print("=" * 68)
    print(" CẤU HÌNH & KIỂM THỬ TELEGRAM BOT CẢNH BÁO (THÀNH VIÊN 2)")
    print("=" * 68)

    if args.token:
        update_env_var(env_path, "TELEGRAM_BOT_TOKEN", token)
        print(f"  [OK] Đã lưu TELEGRAM_BOT_TOKEN vào {env_path}")

    if token and not chat_id:
        chat_id = discover_chat_id(token)

    if chat_id:
        update_env_var(env_path, "TELEGRAM_CHAT_ID", chat_id)
        update_env_var(env_path, "TELEGRAM_ENABLED", "true")
        print(f"  [OK] Đã kích hoạt TELEGRAM_ENABLED=true với CHAT_ID={chat_id} trong {env_path}")

    if args.test:
        snap_path = build_test_snapshot(settings.CAMERA_INDEX)
        print(f"  [OK] Đã tạo ảnh Snapshot bằng chứng mẫu: {snap_path}")

        notifier = TelegramNotifier()
        notifier.bot_token = token
        notifier.chat_id = chat_id
        notifier.enabled = bool(token and chat_id)

        caption = (
            "🚨 <b>[KIỂM THỬ HỆ THỐNG] CẢNH BÁO AN NINH!</b> 🚨\n\n"
            "⚠️ <b>Sự kiện:</b> LOITERING (Test Thành viên 2)\n"
            "📝 <b>Chi tiết:</b> Phát hiện đối tượng (ID: 1) lảng vảng trước cửa trên 20.8 giây.\n"
            f"🕒 <b>Thời gian:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            "⏱️ <b>Thời gian lảng vảng:</b> 20.8s\n"
        )

        if not notifier.enabled:
            notifier.send_alert(caption, snap_path)
            print("\n  [CHƯA CÓ TOKEN] Đã chạy chế độ Telegram Mock thành công!")
            print("  -> Để gửi ảnh thật về điện thoại, chỉ cần chạy:")
            print('     .\\venv\\Scripts\\python.exe scripts\\setup_telegram.py --token "<BOT_TOKEN>" --test')
            return

        ok = notifier.send_alert(caption, snap_path)
        if ok:
            print(f"\n  [THÀNH CÔNG] Đã gửi ảnh Snapshot về Telegram! Độ trễ phản hồi: {notifier.last_latency_ms:.1f} ms")
        else:
            print("\n  [LỖI] Gửi Telegram thất bại. Vui lòng kiểm tra lại TOKEN / CHAT_ID hoặc kết nối mạng.")
            sys.exit(1)


if __name__ == "__main__":
    main()
