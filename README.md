# 🚀 Centralized Video Downloader Service (Dịch vụ Tải Video Trung Tâm)

📘 Tài liệu REST API dành cho đối tác: [docs/API_INTEGRATION.md](docs/API_INTEGRATION.md)

Dịch vụ độc lập chuyên bóc metadata và stream proxy video từ **TikTok, Douyin, Facebook Reels/Watch, YouTube Shorts, RedNote/Xiaohongshu và các website do yt-dlp hỗ trợ**. REST API dùng chung cho Bot Telegram, Web App, Worker và các backend tích hợp; URL media gốc được giữ trong token RAM ngắn hạn và không trả trực tiếp cho client.

---

## 🌟 Tính Năng Nổi Bật

1. **Kiến trúc provider theo Strategy Pattern:** `ProviderRegistry` điều phối `TikTokProvider`, `DouyinProvider`, `FacebookProvider`, `YouTubeProvider`, `RedNoteProvider` và `GenericProvider`.
2. **Fallback theo nền tảng:** TikTok dùng native TikTok Web API để lấy URL CDN trực tiếp, sau đó mới dùng `GenericProvider`/yt-dlp như đường tương thích cuối; Facebook, YouTube và Douyin có provider riêng trước fallback tổng quát.
3. **Proxy/cookie tùy chọn:** dùng `YTDLP_PROXY`, `YTDLP_COOKIES_FILE` hoặc `YOUTUBE_COOKIES_FILE`. Service không tự xoay Elastic IP hay gọi webhook đổi proxy.
4. **Quét kênh và batch:** hỗ trợ channel/profile/playlist và tối đa 50 URL trong một request batch.
5. **Proxy trực tiếp + ghép Facebook:** format đã có tiếng được stream trực tiếp; format Facebook tách luồng được ghép bằng FFmpeg trong vùng tạm và xóa ngay sau khi gửi.

---

## 🏗️ Kiến Trúc Hệ Thống & Hướng Dẫn Phát Triển (Developer Guide)

Dự án dùng Strategy Pattern cho provider và không lưu file video xuống đĩa.

### 1. Luồng xử lý dữ liệu (Data Flow):
1. **Entrypoint (`main.py`)**: Tiếp nhận REST API request, kiểm tra Auth (`core/auth.py`), Rate Limit (`core/rate_limit.py`) và bảo vệ SSRF (`core/security.py`).
2. **Core service (`core/service.py`, `core/stream.py`)**:
   - `service.py` điều phối provider, cache/singleflight, chuẩn hóa metadata, channel và batch.
   - `stream.py` lưu URL media gốc trong token RAM TTL ngắn hạn và stream từng chunk từ CDN về client.
   - `core/lightweight_api.py` chỉ là facade tương thích export các hàm của hai module trên.
3. **Provider Registry (`core/providers/registry.py`)**:
   - Provider chuyên biệt xử lý TikTok, Douyin, Facebook, YouTube và RedNote/Xiaohongshu.
   - `GenericProvider` dùng yt-dlp là fallback cho mọi URL còn lại.

### 2. Cấu Trúc File & Module (Modular Monolith Chuẩn):
```text
├── main.py                     # 🌐 TẦNG API: Định tuyến FastAPI, Auth & Swagger docs
├── core/
│   ├── service.py              # 🎯 ĐIỀU PHỐI DỊCH VỤ: Singleflight cache, bóc tách video, quét kênh, batch
│   ├── stream.py               # ⚡ STREAM PROXY: Cấp Token RAM (TTL) + Streaming trực tiếp 0 ghi đĩa
│   ├── security.py             # 🛡️ BẢO MẬT URL/IP: chặn SSRF, kiểm tra redirect và nhận diện platform
│   ├── auth.py                 # 🔑 API key/Bearer auth và quota backend
│   ├── rate_limit.py           # 🚦 Rate limiter RAM theo IP/client_id
│   ├── api_key_store.py        # 🗃️ Kho API key SQLite tùy chọn
│   ├── user_agents.py          # 📱 Mobile User-Agent pool cho TikTok channel và fallback
│   ├── ytdlp_options.py        # 🍪 Proxy/cookie options dùng chung cho yt-dlp
│   ├── lightweight_api.py      # 🔄 Facade tương thích cho service/stream
│   ├── models.py               # 📋 Pydantic Schemas request & response
│   │
│   └── providers/              # 🔌 NỀN TẢNG TỰ QUẢN (Mỗi nền tảng 1 file duy nhất)
│       ├── tiktok.py           # 🎵 TikTok: Tải video HD không watermark + Quét kênh TikTok
│       ├── douyin.py           # 🇨🇳 Douyin: Tải video HD không watermark + Quét tác giả Douyin
│       ├── facebook.py         # 📘 Facebook: Tải Reels/Watch + Quét page FB
│       ├── youtube.py          # 🔴 YouTube: Tải video/Shorts + Quét channel YT
│       ├── rednote.py          # 📕 RedNote/Xiaohongshu: xử lý link bài và xhslink
│       ├── generic.py          # 🌐 Fallback yt-dlp cho các trang web khác
│       ├── registry.py         # 🎛️ ProviderRegistry điều phối
│       └── base.py             # 📄 BaseProvider & ProviderError
```

### 3. Cách thêm một Nền tảng Mới (Chỉ mất 5 phút):
Để tích hợp thêm một trang web/nền tảng mới (ví dụ: Instagram, Threads, Bilibili), bạn chỉ cần tạo **1 file duy nhất** trong `core/providers/` kế thừa `BaseProvider`:

```python
from core.providers.base import BaseProvider

class InstagramProvider(BaseProvider):
    name = "instagram"
    platform = "instagram"

    def can_handle(self, url: str) -> bool:
        return "instagram.com" in url

    def extract(self, url: str) -> dict:
        # Bóc tách video đơn lẻ
        return {"id": "123", "title": "Video title", "formats": [...], "_link_provider": self.name}

    def can_handle_channel(self, url: str) -> bool:
        return "instagram.com" in url

    def extract_channel(self, url: str, limit: int = 30) -> dict | None:
        # Quét profile/feed (hoặc return None để fallback yt-dlp)
        return None
```
Sau đó đăng ký 1 dòng vào `ProviderRegistry` trong [`core/providers/registry.py`](core/providers/registry.py). Xong!

### 4. Chạy thử nghiệm & Kiểm thử Local:
```bash
# 1. Cài đặt dependencies
pip install -r requirements.txt

# 2. Chạy toàn bộ Unit Tests (51/51 tests)
python -m unittest discover tests

# 3. Khởi chạy server phát triển
uvicorn main:app --reload --port 8001
```


## 🚀 HƯỚNG DẪN ĐẨY LÊN VPS & TRIỂN KHAI

### Bước 1: Đẩy mã nguồn lên VPS

**Cách A (Dùng Git - Khuyên Dùng):**
```bash
# Trên VPS:
cd /var/www || cd ~
git clone <URL_REPO_CUA_BAN> video_downloader_service
cd video_downloader_service
```

**Cách B (Dùng SCP từ máy tính):**
```bash
# Chạy từ máy tính cá nhân của bạn:
scp -r c:\Users\nguye\Desktop\video_downloader_service root@<IP_VPS>:/var/www/video_downloader_service
```

---

### Bước 2: Cấu hình biến môi trường (`.env`)

Tạo file `.env` từ file mẫu:
```bash
cp .env.example .env
nano .env
```

Nội dung cấu hình quan trọng:
```ini
PORT=8001
API_KEY=replace-with-a-long-random-secret
PUBLIC_BASE_URL=https://download.meohd.io.vn
CLOUDFLARE_TUNNEL_TOKEN=<tunnel-token>

# Tùy chọn khi upstream cần proxy/cookie
YTDLP_PROXY=
YTDLP_COOKIES_FILE=
YOUTUBE_COOKIES_FILE=
```

---

### Bước 3: Triển khai One-Click (`deploy.sh`)

Chỉ cần cấp quyền và chạy script tự động:
```bash
chmod +x deploy.sh
./deploy.sh
```
Chạy bằng user deploy có quyền `sudo`, không chạy script bằng `root`. Script tự đặt quyền
`600` cho `.env` trước khi tạo service systemd.
Script sẽ tự động:
- Cài `curl`, `git`, `python3`, `pip` và `venv` khi cần.
- Khởi chạy dưới dạng **Docker Container** (nếu VPS có Docker) hoặc tạo **Systemd Service** tự khởi động cùng VPS.

Hoặc tự chạy thủ công bằng **Docker Compose**:
```bash
docker compose up -d --build
```

Deploy từ máy quản trị lên EC2 bằng release artifact:

```bash
# Working tree phải sạch và thay đổi đã được commit.
# Lần đầu dùng shared .env trên VPS:
DEPLOY_UPLOAD_ENV=true python deploy_to_vps.py

# Các lần sau giữ nguyên .env trên VPS:
python deploy_to_vps.py
```

Script dùng `git archive` của đúng commit hiện tại, vì vậy bao gồm đầy đủ `static`, source
và Docker config. Release mới chỉ được đặt làm `current` sau khi health check thành công;
nếu health check thất bại, script thử khởi động lại release trước.

`deploy_to_vps.py` dùng `AWS_REGION` và `AWS_INSTANCE_ID` trên máy quản trị để tìm EC2 và gửi release qua EC2 Instance Connect. Hai biến này chỉ phục vụ deploy; service không tự đổi Elastic IP khi upstream chặn.

---

## 📡 API Extract & Stream Video

| Endpoint | Method | Chức năng |
| :--- | :--- | :--- |
| `/` | `GET` | Giao diện web nhập link, chọn format và duyệt kênh |
| `/health` | `GET` | Kiểm tra trạng thái server, cache và provider |
| `/api/extract` | `POST` | Bóc metadata và danh sách format, không tải file về VPS |
| `/api/stream?t=...` | `GET` | Stream video qua backend, hỗ trợ Range và tên file tải xuống |
| `/api/channel` | `POST` | Liệt kê video trong channel/playlist/profile bằng flat extraction |
| `/api/batch` | `POST` | Endpoint public extract tối đa 50 URL |
| `/v1/download`, `/v1/extract` | `POST` | Contract có API key, tự nhận diện platform |
| `/v1/{platform}/download`, `/v1/{platform}/extract` | `POST` | Contract có API key và kiểm tra platform trên path |
| `/v1/stream?t=...` | `GET` | Stream token backend, hỗ trợ Range; không dùng API key |
| `/v1/channel` | `POST` | Backend API liệt kê video kênh |
| `/v1/batch`, `/v1/batch-download` | `POST` | Backend API extract hàng loạt |
| `/v1/telegram/webhook` | `POST` | Webhook Telegram, xác thực bằng secret riêng |
| `/api/v1/download`, `/api/v1/extract`, `/api/v1/stream` | `POST/GET` | Alias tương thích client cũ |
| `/docs` | `GET` | Swagger UI tương tác trực tiếp |

### API nhẹ tương thích kiểu GenDownload

Các endpoint `/api/extract`, `/api/stream`, `/api/channel`, `/api/batch` và `/health`
không yêu cầu API key. Backend khác gọi hostname riêng `download.meohd.io.vn` với prefix `/v1`
và API key; các alias cũ vẫn được giữ trong giai đoạn chuyển đổi.

```bash
curl -X POST "http://localhost:8001/api/extract" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.youtube.com/watch?v=VIDEO_ID"}'
```

Kết quả có `download_url` ở top-level để Bot/Web/Worker chỉ cần đọc một trường. Đây là
URL ngắn thuộc backend dạng `/api/stream?t=...`; URL CDN/provider gốc không xuất hiện
trong response. Mỗi phần tử trong `formats` có `download_url` và `stream_url` cùng
trỏ tới backend để client chọn chất lượng. Khi người dùng GET URL này, VPS proxy video
theo luồng, chuyển tiếp header `Range`, trả `200/206` và `Content-Disposition:
attachment`. VPS chỉ tạo file tạm khi cần ghép luồng hình/tiếng rời của Facebook và tự xóa sau khi truyền xong.

Ví dụ response rút gọn:

```json
{
  "video_id": "123",
  "webpage_url": "https://www.tiktok.com/@creator/video/123",
  "source": "tiktok",
  "platform": "tiktok",
  "provider": "tiktok",
  "title": "Caption gốc #review #congnghe",
  "caption": "Caption gốc #review #congnghe",
  "description": "Caption gốc #review #congnghe",
  "content": "Caption gốc #review #congnghe",
  "hashtags": ["#review", "#congnghe"],
  "mentions": [],
  "tags": [],
  "user": {
    "id": "user-id",
    "username": "creator",
    "display_name": "Creator Name",
    "avatar_url": "https://cdn.example/avatar.jpg",
    "profile_url": "https://www.tiktok.com/@creator"
  },
  "engagement": {
    "views": 1000,
    "likes": 100,
    "comments": 10,
    "shares": 5,
    "favorites": 3,
    "downloads": 2
  },
  "download_url": "https://api.example/api/stream?t=...",
  "stream_url": "https://api.example/api/stream?t=...",
  "formats": [
    {
      "label": "No watermark",
      "type": "video",
      "ext": "mp4",
      "download_url": "https://api.example/api/stream?t=...",
      "stream_url": "https://api.example/api/stream?t=...",
      "format_id": "tiktok-1",
      "has_video": true,
      "has_audio": true
    }
  ]
}
```

`caption`, `description` và `content` giữ nguyên text provider trả về, không cắt ngắn.
`hashtags` và `mentions` được bóc thành danh sách riêng, hỗ trợ ký tự Unicode. `user` là
object thống nhất để các bên tích hợp không phải tự ánh xạ tên field khác nhau giữa TikTok,
YouTube và các nền tảng khác.

Token stream tự hết hạn theo `LIGHTWEIGHT_TOKEN_TTL_SECONDS` và chỉ nhận tối đa
`MAX_STREAM_REQUESTS_PER_TOKEN` request để hạn chế replay. Client nên gọi lại
`/api/extract` khi nhận `404` do token hết hạn hoặc `429` do vượt số lượt sử dụng.
Các request `Range`/resume vẫn được hỗ trợ trong hạn mức này.
Format có nhãn `(video only)` là luồng hình rời; chọn format `type=video` có cả
`has_video=true` và `has_audio=true` nếu cần một file phát được cả hình và tiếng.

```bash
curl -X POST "http://localhost:8001/api/channel" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.youtube.com/@CHANNEL/videos","limit":30}'
```

### Giao diện nhiều liên kết

Trang `/` nhận tối đa 20 URL trong cùng một lần nhập, tự loại link trùng và chỉ gửi tối đa
3 yêu cầu extract song song từ browser. Người dùng có thể chuyển giữa `Video` và
`Âm thanh`; âm thanh là M4A/WebM/Opus gốc do nền tảng cung cấp, không chuyển mã MP3.

Backend cache metadata video 90 giây và channel 120 giây. Những request cùng URL đang chạy
được gộp thành một lần gọi provider. `.env.example` đặt 4 extractor và 60
request public/phút/IP; `docker-compose.yml` ghi đè production thành 20 extractor và 120 request/phút/IP.

```ini
MAX_CONCURRENT_EXTRACTS=4
EXTRACT_CACHE_TTL_SECONDS=90
CHANNEL_CACHE_TTL_SECONDS=120
EXTRACT_CACHE_MAX_ITEMS=512
PUBLIC_RATE_LIMIT_PER_MINUTE=60
```

### Chạy với Docker Compose
 
Hệ thống sử dụng `Dockerfile` có FFmpeg để ghép các luồng Facebook rời và khởi chạy hoàn toàn tự động qua `docker-compose.yml`:
 
```bash
docker compose up -d --build
```
 
Production sử dụng `docker-compose.yml` với Cloudflare Tunnel, cơ chế bảo vệ phân quyền non-root user và read-only rootfs an toàn tối đa. Token stream, cache và rate limit đều nằm trong RAM.

---

## Xác thực API

Các endpoint `https://download.meohd.io.vn/v1/*` yêu cầu API key, ngoại trừ `/v1/stream`
dùng token ngắn hạn và `/v1/telegram/webhook` dùng secret riêng của Telegram.
Có thể cấu hình nhiều khóa backend bằng `BACKEND_API_KEYS_JSON`; quota được tính riêng theo
`client_id` trong bộ nhớ process. `API_KEY` vẫn hoạt động như client `default` để tương thích cũ.

```ini
API_KEY=mot-chuoi-bi-mat-dai-va-ngau-nhien
```

Client có thể gửi một trong hai header sau:

```http
X-API-Key: <API_KEY>
Authorization: Bearer <API_KEY>
```

Production có thể xác thực key đã được cấp trong SQLite tại `API_KEY_DB_PATH`.
Phiên bản hiện tại **không expose endpoint HTTP để cấp, liệt kê hoặc thu hồi key**;
key tĩnh nên được cấu hình qua `API_KEY`, `BACKEND_API_KEYS_JSON` hoặc `BACKEND_API_KEYS`.

Endpoint khuyến nghị cho đối tác, chỉ `url` là bắt buộc:

```bash
curl -X POST "https://download.meohd.io.vn/v1/extract" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"url":"https://www.facebook.com/share/v/VIDEO_ID/"}'
```

Request `/v1/extract` và `/v1/download` chỉ nhận `url`; field thừa bị trả `422`.
Khi cần contract theo platform, dùng `/v1/{platform}/download` hoặc
`/v1/{platform}/extract`, với `platform` thuộc `tiktok`, `facebook`, `youtube`, `douyin`,
`generic`. Backend trả `422 platform_mismatch` nếu platform trên path không khớp URL.

Request download chỉ nhận `url`. Service không lưu hoặc upload file và luôn trả
`download_url` thuộc backend; URL provider chỉ tồn tại trong token TTL ở RAM.

Các giới hạn vận hành có thể cấu hình trong `.env`:

```ini
MAX_CONCURRENT_EXTRACTS=4
EXTRACT_QUEUE_WAIT_SECONDS=15
MAX_DOWNLOAD_MB=500
YTDLP_RETRIES=3
PUBLIC_STREAM_RATE_LIMIT_PER_MINUTE=30
PUBLIC_BATCH_URLS_PER_MINUTE=50
BACKEND_BATCH_URLS_PER_MINUTE=200
MAX_CONCURRENT_STREAMS=8
STREAM_QUEUE_WAIT_SECONDS=2
MAX_STREAM_REQUESTS_PER_TOKEN=8
MAX_STREAM_DURATION_SECONDS=900
MIN_STREAM_BYTES_PER_SECOND=1024
MAX_GLOBAL_BATCH_WORKERS=10
```

Quota batch được tính theo số URL duy nhất, không chỉ theo số HTTP request. Route
`/api/channel` public nhận tối đa 30 mục; route backend `/v1/channel` nhận tối đa 1.000.
Kênh không có video công khai trả `404` với mã `channel_empty`; dữ liệu channel
không tạo được URL video hợp lệ trả `502` với mã `invalid_channel_response`.

Nếu bật Telegram Bot, phải đặt `TELEGRAM_ADMIN_IDS`. Khi biến này trống, các lệnh
`/genkey`, `/listkeys` và `/revokekey` bị khóa cho mọi người dùng.

Nếu cài trực tiếp unit `video-downloader.service`, chuẩn bị quyền cho user `www-data`:

```bash
sudo chown root:www-data /var/www/video_downloader_service/.env
sudo chmod 640 /var/www/video_downloader_service/.env
```

Systemd tự tạo `/var/lib/video-downloader` với owner `www-data`. Để bật kho API key
SQLite trong chế độ này, đặt `API_KEY_DB_PATH=/var/lib/video-downloader/api_keys.sqlite3`.

`MAX_DOWNLOAD_MB` giới hạn tổng kích thước upstream mà stream proxy/luồng ghép chấp
nhận. API không nhận `dest_dir` hoặc `custom_filename`; file ghép chỉ tồn tại tạm thời
trong `MERGE_TEMP_DIR` và được xóa khi response đóng.

### Cloudflare Tunnel trên VPS

Production chạy `cloudflared` cùng Docker network với API. Cổng `8001` chỉ bind vào
`127.0.0.1` trên VPS; người dùng truy cập qua domain HTTPS của Cloudflare.

```ini
PUBLIC_BASE_URL=https://download.meohd.io.vn
BACKEND_API_BASE_URL=https://download.meohd.io.vn
CLOUDFLARE_TUNNEL_TOKEN=<tunnel-token>
```

Trong Cloudflare Dashboard, cấu hình Published application:

- Public hostname: `download.meohd.io.vn`
- Service type: `HTTP`
- Service URL: `video-downloader:8001`

Không dùng `localhost:8001` ở đây vì `cloudflared` chạy trong container riêng. Token là
secret, chỉ lưu trong `.env` mode `600` trên VPS và phải rotate nếu bị lộ.

### Trạng thái trong bộ nhớ

Service không yêu cầu Redis hoặc worker nền. Token stream, cache extract và rate limit
nằm trong RAM; kho API key tùy chọn nằm trong SQLite. Compose production chạy một worker
Uvicorn để các thành phần RAM dùng chung một vùng nhớ. Không tăng `--workers` nếu
chưa thay kiến trúc lưu trạng thái.

---

## Provider link tải

Provider mặc định được đăng ký theo thứ tự:

1. `TikTokProvider` gọi TikTok Web API `/api/item/detail/`, parse `playAddr`/`downloadAddr` và giữ các mirror CDN để stream trực tiếp. Provider có identity pool nhẹ trong RAM; mỗi identity giữ riêng UA/device/cookie/proxy và được cooldown khi TikTok risk-control hoặc trả media rỗng.
2. `DouyinProvider`, `FacebookProvider`, `YouTubeProvider` và `RedNoteProvider` xử lý nền tảng tương ứng.
3. `GenericProvider` dùng yt-dlp và luôn đứng cuối làm fallback.

Có thể thêm provider mới bằng cách kế thừa `BaseProvider` rồi đăng ký vào
`ProviderRegistry`. API contract không đổi khi thay hoặc thêm provider.

```ini
ENABLE_TIKTOK_PROVIDER=true
ENABLE_DOUYIN_PROVIDER=true
ENABLE_FACEBOOK_PROVIDER=true
ENABLE_YOUTUBE_PROVIDER=true
TIKTOK_SSSTIK_API_URL=https://ssstik.io/abc?url=dl
TIKTOK_PROVIDER_TIMEOUT_SECONDS=10
YTDLP_PROXY=
YTDLP_COOKIES_FILE=
YOUTUBE_COOKIES_FILE=
```
