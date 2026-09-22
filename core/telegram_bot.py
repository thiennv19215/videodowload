import html
import io
import logging
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any

import requests

from core.api_key_store import (
    ApiKeyCapacityError,
    ApiKeyStoreDisabledError,
    ApiKeyStoreError,
    dynamic_api_key_store,
)
from core.lightweight_api import (
    ExtractError,
    extract_video,
    invalidate_video_extract,
    iter_stream_proxy,
    open_stream_proxy,
)

logger = logging.getLogger(__name__)

URL_REGEX = re.compile(
    r"https?://[^\s<>\"']+",
    re.IGNORECASE,
)
TELEGRAM_UPLOAD_HARD_LIMIT_MB = 50


def _telegram_upload_limit_bytes() -> int:
    """Return a configurable upload limit that cannot exceed Telegram's API cap."""
    try:
        configured_mb = int(os.getenv("TELEGRAM_MAX_UPLOAD_MB", "50"))
    except ValueError:
        configured_mb = TELEGRAM_UPLOAD_HARD_LIMIT_MB
    return min(
        TELEGRAM_UPLOAD_HARD_LIMIT_MB,
        max(1, configured_mb),
    ) * 1024 * 1024


def _collect_stream_bytes(chunks, byte_limit: int) -> bytes:
    """Collect a bounded stream for Telegram's multipart upload API."""
    buffer = io.BytesIO()
    for chunk in chunks:
        if buffer.tell() + len(chunk) > byte_limit:
            raise ValueError("Video vượt quá giới hạn upload Telegram")
        buffer.write(chunk)
    payload = buffer.getvalue()
    if not payload:
        raise ValueError("Nguồn video trả về nội dung rỗng")
    return payload


class TelegramBotService:
    """Telegram Bot tự động bắt link và gửi video sạch logo về chat."""

    def __init__(self) -> None:
        self.token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.mode = os.getenv("TELEGRAM_MODE", "polling").strip().lower() or "polling"
        self.api_base = f"https://api.telegram.org/bot{self.token}" if self.token else ""
        self._running = False
        self._poll_thread: threading.Thread | None = None
        self._last_offset = 0
        self._message_slots = threading.BoundedSemaphore(
            max(1, int(os.getenv("TELEGRAM_MAX_CONCURRENT_MESSAGES", "4")))
        )

    @property
    def is_enabled(self) -> bool:
        return bool(self.token)

    def submit_message(self, message: dict) -> bool:
        """Run a bot update with a hard concurrency bound."""
        if not self._message_slots.acquire(blocking=False):
            return False

        def _run() -> None:
            try:
                self.handle_message(message)
            finally:
                self._message_slots.release()

        threading.Thread(target=_run, name="telegram-message", daemon=True).start()
        return True

    def _api_call(self, method: str, data: dict | None = None, files: dict | None = None, timeout: int = 30) -> dict | None:
        if not self.is_enabled:
            return None
        url = f"{self.api_base}/{method}"
        try:
            res = requests.post(url, data=data, files=files, timeout=timeout)
            payload = res.json()
            if not payload.get("ok"):
                logger.warning(f"Telegram API {method} error: {payload.get('description')}")
            return payload
        except Exception as exc:  # noqa: BLE001 - Telegram network boundary must not stop the bot.
            logger.error(f"Telegram API request to {method} failed: {exc}")
            return None

    def send_message(self, chat_id: int | str, text: str, parse_mode: str = "HTML", reply_to_message_id: int | None = None, reply_markup: dict | None = None) -> dict | None:
        data: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        if reply_to_message_id:
            data["reply_to_message_id"] = reply_to_message_id
        if reply_markup:
            import json
            data["reply_markup"] = json.dumps(reply_markup)
        return self._api_call("sendMessage", data=data)

    def send_chat_action(self, chat_id: int | str, action: str = "upload_video") -> None:
        self._api_call("sendChatAction", data={"chat_id": chat_id, "action": action}, timeout=10)

    def send_video_file(
        self,
        chat_id: int | str,
        video_bytes: bytes,
        filename: str = "video.mp4",
        caption: str = "",
        duration: int | None = None,
        width: int | None = None,
        height: int | None = None,
        reply_to_message_id: int | None = None,
    ) -> dict | None:
        data: dict[str, Any] = {
            "chat_id": chat_id,
            "caption": caption,
            "parse_mode": "HTML",
            "supports_streaming": "true",
        }
        if duration:
            data["duration"] = duration
        if width and height:
            data["width"] = width
            data["height"] = height
        if reply_to_message_id:
            data["reply_to_message_id"] = reply_to_message_id

        files = {
            "video": (filename, io.BytesIO(video_bytes), "video/mp4"),
        }
        return self._api_call("sendVideo", data=data, files=files, timeout=120)

    def send_video_url(
        self,
        chat_id: int | str,
        video_url: str,
        caption: str = "",
        duration: int | None = None,
        reply_to_message_id: int | None = None,
        reply_markup: dict | None = None,
    ) -> dict | None:
        data: dict[str, Any] = {
            "chat_id": chat_id,
            "video": video_url,
            "caption": caption,
            "parse_mode": "HTML",
            "supports_streaming": "true",
        }
        if duration:
            data["duration"] = duration
        if reply_to_message_id:
            data["reply_to_message_id"] = reply_to_message_id
        if reply_markup:
            import json
            data["reply_markup"] = json.dumps(reply_markup)
        return self._api_call("sendVideo", data=data, timeout=60)

    def _is_admin(self, chat_id: int | str, from_user: dict | None = None) -> bool:
        admin_ids_str = os.getenv("TELEGRAM_ADMIN_IDS", "").strip()
        if not admin_ids_str:
            return False
        allowed = {item.strip() for item in admin_ids_str.split(",") if item.strip()}
        user_id = str(from_user.get("id") if from_user else "").strip()
        return str(chat_id) in allowed or (user_id != "" and user_id in allowed)

    def setup_bot_commands(self) -> None:
        """Đăng ký danh sách lệnh vào nút Menu chính thức của Telegram."""
        commands = [
            {"command": "start", "description": "🚀 Khởi động & Mở Menu chính"},
            {"command": "menu", "description": "🎛️ Bảng điều khiển chức năng"},
            {"command": "genkey", "description": "🔑 Cấp API Key mới (Admin)"},
            {"command": "listkeys", "description": "📋 Danh sách API Key (Admin)"},
            {"command": "revokekey", "description": "🗑️ Thu hồi API Key (Admin)"},
            {"command": "myid", "description": "🆔 Xem Chat ID Telegram"},
            {"command": "help", "description": "❓ Hướng dẫn sử dụng"},
        ]
        import json
        self._api_call("setMyCommands", data={"commands": json.dumps(commands)})

    def get_main_menu_keyboard(self, is_admin: bool) -> dict:
        """Tạo bàn phím nút bấm tương tác (Inline Keyboard Menu)."""
        buttons = []
        if is_admin:
            buttons.append([
                {"text": "🔑 Cấp Key (30 ngày)", "callback_data": "menu_genkey_30"},
                {"text": "♾️ Cấp Key (Vĩnh viễn)", "callback_data": "menu_genkey_forever"},
            ])
            buttons.append([
                {"text": "📋 Danh Sách Keys", "callback_data": "menu_listkeys"},
                {"text": "🆔 Xem Chat ID", "callback_data": "menu_myid"},
            ])
            buttons.append([
                {"text": "❓ Hướng Dẫn Chi Tiết", "callback_data": "menu_help"},
            ])
        else:
            buttons.append([
                {"text": "🆔 Xem Chat ID của tôi", "callback_data": "menu_myid"},
                {"text": "❓ Hướng Dẫn Sử Dụng", "callback_data": "menu_help"},
            ])
        return {"inline_keyboard": buttons}

    def handle_callback_query(self, callback_query: dict) -> None:
        """Xử lý sự kiện khi người dùng bấm vào các nút trong Menu Inline."""
        query_id = callback_query.get("id")
        from_user = callback_query.get("from") or {}
        raw_chat_id = callback_query.get("message", {}).get("chat", {}).get("id") or from_user.get("id")
        if not isinstance(raw_chat_id, (int, str)):
            return
        chat_id: int | str = raw_chat_id
        data = str(callback_query.get("data") or "").strip()

        self._api_call("answerCallbackQuery", data={"callback_query_id": query_id})
        is_admin = self._is_admin(chat_id, from_user)

        if data == "menu_myid":
            user_id = from_user.get("id") or "N/A"
            username = f"@{from_user.get('username')}" if from_user.get("username") else "N/A"
            resp = (
                f"🆔 <b>Thông tin Telegram của bạn:</b>\n\n"
                f"• <b>Chat ID:</b> <code>{chat_id}</code>\n"
                f"• <b>User ID:</b> <code>{user_id}</code>\n"
                f"• <b>Username:</b> {username}\n"
                f"• <b>Quyền Quản Trị:</b> {'✅ Admin' if is_admin else '👤 Người Dùng'}\n\n"
                f"<i>(Thêm <code>TELEGRAM_ADMIN_IDS={chat_id}</code> vào file .env)</i>"
            )
            self.send_message(chat_id, resp, reply_markup=self.get_main_menu_keyboard(is_admin))
            return

        if data == "menu_help":
            help_text = (
                "📖 <b>HƯỚNG DẪN SỬ DỤNG BOT:</b>\n\n"
                "1️⃣ <b>Tải video sạch logo:</b> Sao chép link TikTok, Reels Facebook, Shorts YouTube hoặc Douyin và dán trực tiếp vào chat.\n"
                "2️⃣ <b>Cấp API Key:</b> Dùng các nút bấm bên dưới hoặc gõ <code>/genkey &lt;client_id&gt; [ngày]</code>.\n"
                "3️⃣ <b>Tích hợp API:</b> Đính kèm header <code>X-API-Key: &lt;key&gt;</code> khi gọi vào dịch vụ."
            )
            self.send_message(chat_id, help_text, reply_markup=self.get_main_menu_keyboard(is_admin))
            return

        if data in ("menu_genkey_30", "menu_genkey_forever"):
            if not is_admin:
                self.send_message(chat_id, "⛔ Bạn không có quyền cấp API Key.")
                return
            days = 30 if data == "menu_genkey_30" else None
            client_id = f"client_{from_user.get('id') or chat_id}_{int(time.time()) % 10000}"
            desc = f"Cấp nhanh qua Menu bởi @{from_user.get('username') or chat_id}"
            try:
                result = dynamic_api_key_store.issue(client_id=client_id, description=desc, expires_in_days=days)
                exp_text = result.get("expires_at") or "Vĩnh viễn (Không hết hạn)"
                resp = (
                    "🎉 <b>CẤP API KEY THÀNH CÔNG!</b>\n\n"
                    f"• <b>Client ID:</b> <code>{html.escape(result.get('client_id', ''))}</code>\n"
                    f"• <b>Key ID:</b> <code>{html.escape(result.get('key_id', ''))}</code>\n"
                    f"• <b>Hạn Dùng:</b> {exp_text}\n\n"
                    f"🔑 <b>API KEY (Bảo mật - Chỉ hiện 1 lần):</b>\n"
                    f"<code>{html.escape(result.get('api_key', ''))}</code>\n\n"
                    "👉 <b>Cách Dùng:</b> Gửi kèm trong Header khi gọi API:\n"
                    f"<code>X-API-Key: {html.escape(result.get('api_key', ''))}</code>"
                )
                self.send_message(chat_id, resp, reply_markup=self.get_main_menu_keyboard(is_admin))
            except Exception as exc:  # noqa: BLE001 - Telegram boundary reports errors to the admin.
                self.send_message(chat_id, f"❌ Lỗi cấp key: {html.escape(str(exc))}")
            return

        if data == "menu_listkeys":
            if not is_admin:
                self.send_message(chat_id, "⛔ Bạn không có quyền xem danh sách API Key.")
                return
            try:
                keys = dynamic_api_key_store.list_keys(include_inactive=False)
                if not keys:
                    self.send_message(chat_id, "📭 Hiện chưa có API key nào đang hoạt động.", reply_markup=self.get_main_menu_keyboard(is_admin))
                    return
                lines = [f"📋 <b>DANH SÁCH API KEY HOẠT ĐỘNG ({len(keys)} keys):</b>\n"]
                for k in keys[:15]:
                    lines.append(
                        f"• <code>{k.get('key_id')}</code> | <b>{k.get('client_id')}</b>\n"
                        f"  Tiền tố: <code>{k.get('key_prefix')}...</code> | Hạn: {k.get('expires_at') or 'Vĩnh viễn'}"
                    )
                if len(keys) > 15:
                    lines.append(f"\n<i>...và còn {len(keys) - 15} keys khác.</i>")
                self.send_message(chat_id, "\n".join(lines), reply_markup=self.get_main_menu_keyboard(is_admin))
            except Exception as exc:  # noqa: BLE001 - Telegram boundary reports errors to the admin.
                self.send_message(chat_id, f"❌ Lỗi: {html.escape(str(exc))}")
            return

    def handle_message(self, message: dict) -> None:
        chat_id = message.get("chat", {}).get("id")
        from_user = message.get("from") or {}
        text = str(message.get("text") or message.get("caption") or "").strip()
        message_id = message.get("message_id")
        if not chat_id:
            return

        is_admin = self._is_admin(chat_id, from_user)

        # Lệnh tra cứu ID chat Telegram
        if text in ("/myid", "/id"):
            user_id = from_user.get("id") or "N/A"
            username = f"@{from_user.get('username')}" if from_user.get("username") else "N/A"
            resp = (
                f"🆔 <b>Thông tin Telegram của bạn:</b>\n\n"
                f"• <b>Chat ID:</b> <code>{chat_id}</code>\n"
                f"• <b>User ID:</b> <code>{user_id}</code>\n"
                f"• <b>Username:</b> {username}\n"
                f"• <b>Quyền Quản Trị:</b> {'✅ Admin' if is_admin else '👤 Người Dùng'}\n\n"
                f"<i>(Để đặt bạn làm Admin độc quyền, thêm <code>TELEGRAM_ADMIN_IDS={chat_id}</code> vào file .env)</i>"
            )
            self.send_message(chat_id, resp, reply_to_message_id=message_id, reply_markup=self.get_main_menu_keyboard(is_admin))
            return

        # Lệnh hướng dẫn & Menu
        if text in ("/start", "/help", "/menu"):
            welcome = [
                "👋 <b>Chào mừng bạn đến với Video Downloader Bot!</b>\n",
                "🚀 Tôi có thể giúp bạn tải video <b>không logo / watermark</b> từ:",
                " • <b>TikTok & TikTok Shop</b>",
                " • <b>Facebook Reels & Video</b>",
                " • <b>YouTube Shorts & Videos</b>",
                " • <b>Douyin (Tiktok Trung Quốc)</b>\n",
                "👉 <b>Cách dùng:</b> Bạn chỉ cần sao chép và gửi trực tiếp link video vào đây!",
            ]
            if is_admin:
                welcome.extend([
                    "\n🎛️ <i>Dùng các nút bấm Menu bên dưới hoặc các lệnh sau để quản trị:</i>",
                    "• <code>/genkey &lt;client_id&gt; [ngày_hạn] [mô_tả]</code>: Tạo API Key",
                    "• <code>/listkeys</code>: Xem danh sách key hoạt động",
                    "• <code>/revokekey &lt;key_id&gt;</code>: Thu hồi key",
                ])
            self.send_message(chat_id, "\n".join(welcome), reply_to_message_id=message_id, reply_markup=self.get_main_menu_keyboard(is_admin))
            return

        # Lệnh cấp API Key: /genkey hoặc /getkey
        if text.startswith(("/genkey", "/getkey")):
            if not is_admin:
                self.send_message(
                    chat_id,
                    "⛔ Bạn không có quyền cấp API Key. Vui lòng liên hệ quản trị viên.",
                    reply_to_message_id=message_id,
                )
                return
            parts = text.split()
            client_id = parts[1].strip() if len(parts) > 1 else f"user_{from_user.get('id') or chat_id}"
            days = None
            if len(parts) > 2 and parts[2].strip().isdigit():
                days = int(parts[2].strip())
            desc = " ".join(parts[3:]).strip() if len(parts) > 3 else (f"Created via Telegram by {from_user.get('username') or chat_id}")

            try:
                result = dynamic_api_key_store.issue(
                    client_id=client_id,
                    description=desc,
                    expires_in_days=days,
                )
                exp_text = result.get("expires_at") or "Vĩnh viễn (Không hết hạn)"
                resp = (
                    "🎉 <b>CẤP API KEY THÀNH CÔNG!</b>\n\n"
                    f"• <b>Client ID:</b> <code>{html.escape(result.get('client_id', ''))}</code>\n"
                    f"• <b>Key ID:</b> <code>{html.escape(result.get('key_id', ''))}</code>\n"
                    f"• <b>Hạn Sử Dụng:</b> {exp_text}\n"
                    f"• <b>Mô Tả:</b> {html.escape(result.get('description', ''))}\n\n"
                    f"🔑 <b>API KEY (Bảo mật - Chỉ hiện 1 lần):</b>\n"
                    f"<code>{html.escape(result.get('api_key', ''))}</code>\n\n"
                    "👉 <b>Cách Dùng:</b> Gửi kèm trong Header khi gọi API:\n"
                    f"<code>X-API-Key: {html.escape(result.get('api_key', ''))}</code>"
                )
                self.send_message(chat_id, resp, reply_to_message_id=message_id)
            except ApiKeyCapacityError as exc:
                self.send_message(chat_id, f"⚠️ Lỗi: {html.escape(str(exc))}", reply_to_message_id=message_id)
            except (ApiKeyStoreDisabledError, ApiKeyStoreError) as exc:
                self.send_message(chat_id, f"❌ Lỗi hệ thống kho key: {html.escape(str(exc))}", reply_to_message_id=message_id)
            return

        # Lệnh liệt kê danh sách API Key: /listkeys
        if text in ("/listkeys", "/keys"):
            if not is_admin:
                self.send_message(chat_id, "⛔ Bạn không có quyền xem danh sách API Key.", reply_to_message_id=message_id)
                return
            try:
                keys = dynamic_api_key_store.list_keys(include_inactive=False)
                if not keys:
                    self.send_message(chat_id, "📭 Hiện tại chưa có API key nào đang hoạt động.", reply_to_message_id=message_id)
                    return
                lines = [f"📋 <b>DANH SÁCH API KEY HOẠT ĐỘNG ({len(keys)} keys):</b>\n"]
                for k in keys[:25]:
                    lines.append(
                        f"• <b>ID:</b> <code>{k.get('key_id')}</code> | <b>Client:</b> <code>{k.get('client_id')}</code>\n"
                        f"  Tiền tố: <code>{k.get('key_prefix')}...</code> | Hạn: {k.get('expires_at') or 'Vĩnh viễn'}"
                    )
                if len(keys) > 25:
                    lines.append(f"\n<i>...và còn {len(keys) - 25} keys khác.</i>")
                self.send_message(chat_id, "\n".join(lines), reply_to_message_id=message_id)
            except Exception as exc:  # noqa: BLE001 - Telegram boundary reports errors to the admin.
                self.send_message(chat_id, f"❌ Không thể đọc danh sách key: {html.escape(str(exc))}", reply_to_message_id=message_id)
            return

        # Lệnh thu hồi API Key: /revokekey <key_id>
        if text.startswith(("/revokekey", "/delkey")):
            if not is_admin:
                self.send_message(chat_id, "⛔ Bạn không có quyền thu hồi API Key.", reply_to_message_id=message_id)
                return
            parts = text.split()
            if len(parts) < 2:
                self.send_message(chat_id, "⚠️ Cú pháp: <code>/revokekey &lt;key_id&gt;</code>", reply_to_message_id=message_id)
                return
            target_key_id = parts[1].strip()
            try:
                revoked = dynamic_api_key_store.revoke(target_key_id)
                if revoked:
                    self.send_message(chat_id, f"✅ Đã thu hồi thành công API key: <code>{html.escape(target_key_id)}</code>", reply_to_message_id=message_id)
                else:
                    self.send_message(chat_id, f"⚠️ Không tìm thấy hoặc key <code>{html.escape(target_key_id)}</code> đã bị thu hồi trước đó.", reply_to_message_id=message_id)
            except Exception as exc:  # noqa: BLE001 - Telegram boundary reports errors to the admin.
                self.send_message(chat_id, f"❌ Lỗi khi thu hồi key: {html.escape(str(exc))}", reply_to_message_id=message_id)
            return

        urls = URL_REGEX.findall(text)
        if not urls:
            self.send_message(
                chat_id,
                "⚠️ Vui lòng gửi một liên kết video hợp lệ (TikTok, Facebook, YouTube, Douyin).",
                reply_to_message_id=message_id,
            )
            return

        target_url = urls[0]
        self.send_chat_action(chat_id, "upload_video")

        status_msg = self.send_message(
            chat_id,
            "⏳ <i>Đang bóc tách dữ liệu và chuẩn bị video...</i>",
            reply_to_message_id=message_id,
        )
        status_msg_id = status_msg.get("result", {}).get("message_id") if status_msg else None

        try:
            base_url = (os.getenv("PUBLIC_BASE_URL") or os.getenv("BACKEND_API_BASE_URL") or "https://download.meohd.io.vn").rstrip("/")
            if "tiktok.com" in target_url.lower():
                # Do not reuse a stream token created before the TikTok player
                # URL fix; signed CDN URLs are short-lived and not portable.
                invalidate_video_extract(target_url)
            metadata = extract_video(target_url, base_url=base_url, stream_path="/v1/stream")
            platform = str(metadata.get("platform") or "video").upper()
            title = html.escape(str(metadata.get("title") or "Video"))
            raw_user = metadata.get("user")
            user: dict[str, Any] = {}
            if isinstance(raw_user, dict):
                user = {str(key): value for key, value in raw_user.items()}
            author_name = str(
                user.get("display_name")
                or metadata.get("author")
                or metadata.get("uploader")
                or ""
            ).strip()
            author_username = str(
                user.get("username")
                or metadata.get("author_username")
                or ""
            ).strip().lstrip("@")
            if author_name and author_username and author_name.lstrip("@").casefold() != author_username.casefold():
                author_label = f"{author_name} (@{author_username})"
            elif author_name:
                author_label = author_name
            elif author_username:
                author_label = f"@{author_username}"
            else:
                author_label = "Không rõ"
            author = html.escape(author_label)
            duration = int(metadata.get("duration") or 0)
            download_url = metadata.get("download_url") or metadata.get("stream_url")

            caption_lines = [
                (
                    f"🎬 <b>{title}</b>\n\n"
                    f"👤 <b>Tác giả:</b> {author}\n"
                    f"🌐 <b>Nền tảng:</b> {platform}"
                )
            ]
            if duration > 0:
                caption_lines.append(f"⏱ <b>Thời lượng:</b> {duration}s")
            caption = "\n".join(caption_lines)

            # Luồng Telegram chỉ upload file video; không gửi URL hoặc link fallback.
            if not download_url:
                raise ValueError("Không tìm thấy stream video để gửi lên Telegram")

            from urllib.parse import parse_qs, urlparse

            # Let Telegram fetch the public stream directly.  This removes the
            # VPS -> Telegram double transfer and avoids buffering the entire
            # video in RAM.  Keep the old proxy/upload path as a compatibility
            # fallback for providers or deployments Telegram cannot reach.
            direct_url_enabled = os.getenv("TELEGRAM_DIRECT_URL", "true").lower() in {
                "1",
                "true",
                "yes",
            }
            if direct_url_enabled:
                direct_res = self.send_video_url(
                    chat_id,
                    video_url=str(download_url),
                    caption=caption,
                    duration=duration,
                    reply_to_message_id=message_id,
                )
                if isinstance(direct_res, dict) and direct_res.get("ok") is True:
                    if status_msg_id:
                        self._api_call("deleteMessage", data={"chat_id": chat_id, "message_id": status_msg_id})
                    return
                logger.warning("Telegram direct URL delivery failed; falling back to proxy upload")

            token = (parse_qs(urlparse(download_url).query).get("t") or [None])[0]
            if not token:
                raise ValueError("Link video không chứa token stream hợp lệ")

            upstream, _status_code, stream_headers = open_stream_proxy(token)
            try:
                upload_limit = _telegram_upload_limit_bytes()
                content_length = int(stream_headers.get("Content-Length", 0) or 0)
                if content_length > upload_limit:
                    raise ValueError("Video vượt quá giới hạn upload Telegram")

                streamed = iter_stream_proxy(upstream)
                try:
                    video_bytes = _collect_stream_bytes(streamed, upload_limit)
                finally:
                    streamed.close()

                res = self.send_video_file(
                    chat_id,
                    video_bytes=video_bytes,
                    filename=f"{metadata.get('video_id', 'video')}.mp4",
                    caption=caption,
                    duration=duration,
                    reply_to_message_id=message_id,
                )
                if not res or not res.get("ok"):
                    description = (res or {}).get("description") or "Telegram không nhận video"
                    raise RuntimeError(description)
            finally:
                upstream.close()

            # Xoá tin nhắn trạng thái
            if status_msg_id:
                self._api_call("deleteMessage", data={"chat_id": chat_id, "message_id": status_msg_id})

        except ExtractError as exc:
            err_text = f"⚠️ <b>Không thể tải video:</b> {html.escape(exc.message)}"
            self.send_message(chat_id, err_text, reply_to_message_id=message_id)
            if status_msg_id:
                self._api_call("deleteMessage", data={"chat_id": chat_id, "message_id": status_msg_id})
        except Exception as exc:
            logger.exception("Lỗi xử lý video cho Telegram")
            err_text = f"❌ <b>Không thể tải video:</b> {html.escape(str(exc))}"
            self.send_message(chat_id, err_text, reply_to_message_id=message_id)
            if status_msg_id:
                self._api_call("deleteMessage", data={"chat_id": chat_id, "message_id": status_msg_id})

    def _poll_worker(self) -> None:
        logger.info("[TelegramBot] Bắt đầu Long Polling loop...")
        try:
            self.setup_bot_commands()
        except Exception as exc:  # noqa: BLE001
            logger.warning("[TelegramBot] Không thể đăng ký commands menu: %s", exc)

        while self._running:
            try:
                res = self._api_call(
                    "getUpdates",
                    data={"offset": self._last_offset, "timeout": 20},
                    timeout=30,
                )
                if not res or not res.get("ok"):
                    time.sleep(3)
                    continue

                updates = res.get("result", [])
                for update in updates:
                    update_id = update.get("update_id", 0)
                    if update_id >= self._last_offset:
                        self._last_offset = update_id + 1

                    callback_query = update.get("callback_query")
                    if callback_query:
                        try:
                            self.handle_callback_query(callback_query)
                        except Exception as exc:  # noqa: BLE001
                            logger.error("[TelegramBot] Lỗi xử lý callback query: %s", exc)

                    message = update.get("message")
                    if message and not self.submit_message(message):
                        logger.warning("[TelegramBot] Bỏ qua update vì đã đạt giới hạn xử lý đồng thời")

            except Exception as exc:  # noqa: BLE001 - keep the long-polling loop alive.
                logger.error(f"[TelegramBot] Polling exception: {exc}")
                time.sleep(3)

    def start(self) -> None:
        if not self.is_enabled:
            logger.info("[TelegramBot] TELEGRAM_BOT_TOKEN chưa được cấu hình. Bỏ qua khởi động Bot.")
            return

        if self.mode == "webhook":
            logger.info("[TelegramBot] Chế độ webhook đã bật; không khởi động long polling.")
            try:
                self.setup_bot_commands()
            except Exception as exc:  # noqa: BLE001
                logger.warning("[TelegramBot] Không thể đăng ký commands menu: %s", exc)
            return
        if self.mode != "polling":
            logger.error("[TelegramBot] TELEGRAM_MODE không hợp lệ: %s", self.mode)
            return

        if self._running:
            return

        # Đảm bảo chỉ duy nhất 1 worker process chạy polling loop trong môi trường multi-worker
        self._lock_file = None
        try:
            lock_path = Path(tempfile.gettempdir()) / "telegram_bot_polling.lock"
            f = open(lock_path, "a+")
            try:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._lock_file = f
            except (ImportError, OSError):
                if os.name != "nt":
                    f.close()
                    logger.info("[TelegramBot] Worker khác đã giữ polling lock; worker này xử lý API requests.")
                    return
                self._lock_file = f
        except Exception as exc:  # noqa: BLE001
            logger.debug("[TelegramBot] Không tạo được lock file: %s", exc)

        self._running = True
        self._poll_thread = threading.Thread(target=self._poll_worker, name="telegram-bot-polling", daemon=True)
        self._poll_thread.start()
        logger.info("[TelegramBot] Bot đã được kích hoạt thành công!")

    def stop(self) -> None:
        self._running = False
        if getattr(self, "_lock_file", None):
            try:
                import fcntl
                fcntl.flock(self._lock_file, fcntl.LOCK_UN)
                self._lock_file.close()
            except Exception:
                pass
            self._lock_file = None
        logger.info("[TelegramBot] Đã dừng Bot.")


telegram_bot = TelegramBotService()
