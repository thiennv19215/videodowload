# 🚀 Centralized Video Downloader Service (Dịch vụ Tải Video Trung Tâm)

📘 Tài liệu REST API dành cho đối tác: [docs/API_INTEGRATION.md](docs/API_INTEGRATION.md)

Dịch vụ độc lập chuyên tải video sạch logo (No-watermark) từ **TikTok, Douyin, Facebook Reels/Watch, YouTube Shorts, v.v.** Cung cấp REST API chuẩn để tất cả các dự án khác (Bot Telegram, Tool Reup, Web App, Worker) có thể gọi dùng chung dễ dàng và tích hợp cơ chế **tự động xoay IP khi bị chặn (Rate Limit / 403 / Cloudflare)**.

---

## 🌟 Tính Năng Nổi Bật

1. **Kiến trúc Modular / Strategy Pattern:**
   * Luồng trả link dùng `LinkProviderRegistry`; mỗi bên tích hợp chỉ cần implement `BaseLinkProvider`.
   * **TikTok**: Bóc tách trực tiếp qua `SSSTik` (Tier 1 siêu nhanh ~0.5s, nhận diện link rút gọn `vt.tiktok.com`, `vm.tiktok.com` và link web đầy đủ, trích xuất Video không logo, Thumbnail CDN TikTok, Avatar & Tên tác giả).
   * **Các nền tảng khác & Quét kênh**: Dùng `yt-dlp` core tối ưu (chế độ `extract_flat` không ghi đĩa).
2. **Đa tầng dự phòng (Multi-fallback):**
   * **TikTok:** SSSTik $\rightarrow$ yt-dlp $\rightarrow$ Tự động xoay IP VPS.
   * **Facebook / Instagram / Douyin / Khác:** yt-dlp direct $\rightarrow$ Tự động xoay IP.
   * **YouTube:** yt-dlp engine. *Lưu ý*: Trên các máy chủ đám mây (AWS/GCP/DO), Google chặn IP datacenter; cần cấu hình `YTDLP_COOKIES_PATH` (hoặc `YTDLP_COOKIES_CONTENT`) hoặc `YOUTUBE_PROXY` trong `.env` để xác thực.
3. **Cơ Chế Xoay IP Đa Dạng (IP Rotator):**
   * **AWS EC2 Elastic IP:** Tự động cấp phát IP mới, gán vào VPS và giải phóng IP cũ trong 2 giây.
   * **Rotating Proxy Webhook:** Hỗ trợ gọi URL webhook để đổi IP proxy 4G/dân cư.
4. **Quét kênh (Channel Extractor) & Tải hàng loạt đa luồng (Batch Download)**.
5. **Sẵn sàng triển khai VPS:** Đi kèm `Dockerfile` siêu nhẹ (~120MB, không cần FFmpeg), `docker-compose.yml`, và `deploy_to_vps.py`.

---

## 🏗️ Kiến Trúc Hệ Thống & Hướng Dẫn Phát Triển (Developer Guide)

Dự án được thiết kế theo **nguyên lý Zero-Disk & Strategy Pattern**, cực kỳ mạch lạc và dễ mở rộng. Bất kỳ lập trình viên nào mới tham gia có thể nắm bắt toàn bộ luồng chỉ trong 2 phút:

### 1. Luồng xử lý dữ liệu (Data Flow):
1. **Entrypoint (`main.py`)**: Tiếp nhận REST API request, kiểm tra Auth (`core/auth.py`), Rate Limit (`core/rate_limit.py`) và bảo vệ SSRF (`core/security.py`).
2. **Core Engine (`core/lightweight_api.py`)**:
   - Điều phối việc trích xuất qua `LinkProviderRegistry`.
   - Lưu trữ URL media gốc vào Token Store an toàn trong RAM (TTL ngắn hạn) và sinh ra `stream_url = /api/stream?t=token`.
   - Khi người dùng tải, `open_stream_proxy` / `iter_stream_proxy` stream trực tiếp từng chunk từ CDN gốc về client (Zero Disk IO, hỗ trợ Range Header/Tua).
3. **Provider Registry (`core/link_providers.py`)**:
   - `SssTikLinkProvider`: Bóc tách trực tiếp video TikTok không watermark (Tier 1 siêu nhanh ~0.5s).
   - `YtDlpLinkProvider`: Bóc tách fallback cho mọi nền tảng (YouTube, Facebook, Douyin, v.v.).

### 2. Cấu Trúc File & Module:
```text
├── core/
│   ├── channel_scanner.py      # 📡 CHUYÊN QUÉT KÊNH: Quét danh sách video profile/channel
│   ├── video_service.py        # 🎬 CHUYÊN TẢI VIDEO: Bóc tách video đơn lẻ, chọn format, caption
│   ├── stream_proxy.py         # ⚡ CHUYÊN STREAM PROXY: Chunking, Range 206, truyền trực tiếp
│   ├── token_store.py          # 🔑 CHUYÊN TOKEN: Quản lý Delivery Token trong RAM có TTL
│   ├── lightweight_api.py      # 📦 Facade re-exporting cho tương thích ngược
│   ├── security.py             # 🛡️ Chặn SSRF, DNS check, IP Private, làm sạch URL
│   ├── auth.py                 # 🔑 Xác thực API Key, Bearer Token
│   ├── api_key_store.py        # 🗄️ Quản lý API Key SQLite
│   ├── rate_limit.py           # ⏱️ Sliding window rate limiter trong RAM
│   ├── user_agents.py          # 📱 User-Agent rotation pool
│   ├── file_safety.py          # 🔒 Chống Path Traversal
│   ├── ytdlp_options.py        # ⚙️ Cookies.txt và cấu hình Proxy yt-dlp
│   └── providers/              # 🔌 CÁC BỘ BÓC TÁCH NỀN TẢNG ĐỘC LẬP
│       ├── __init__.py         # Export các Providers
│       ├── base.py             # BaseProvider & ProviderError
│       ├── registry.py         # ProviderRegistry điều phối
│       ├── tiktok.py           # TikTokProvider
│       ├── douyin.py           # DouyinProvider
│       ├── facebook.py         # FacebookProvider
│       ├── youtube.py          # YouTubeProvider
│       └── generic.py          # GenericProvider
├── main.py                     # 🌐 FastAPI App & REST API Routes
```

### 3. Cách thêm một Nền tảng / Provider Mới (Chỉ mất 5 phút):
Để tích hợp thêm một trang web/nền tảng mới (ví dụ: Threads, Instagram, Bilibili), bạn chỉ cần tạo file mới trong `core/providers/` kế thừa `BaseProvider`:

```python
from core.providers.base import BaseProvider

class InstagramProvider(BaseProvider):
    name = "instagram"
    platform = "instagram"

    def can_handle(self, url: str) -> bool:
        return "instagram.com" in url

    def extract(self, url: str) -> dict:
        return {
            "id": "123",
            "title": "My Title",
            "thumbnail": "https://...",
            "formats": [
                {
                    "format_id": "hd",
                    "url": "https://direct-cdn-video.mp4",
                    "ext": "mp4",
                    "vcodec": "h264",
                    "acodec": "aac",
                }
            ],
            "_link_provider": self.name,
        }
```
Sau đó đăng ký vào `ProviderRegistry` trong [`core/providers/registry.py`](core/providers/registry.py).

### 3. Chạy thử nghiệm & Kiểm thử Local:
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
DOWNLOAD_DIR=./downloads

# Cấu hình xoay Elastic IP nếu dùng AWS EC2:
AWS_REGION=ap-southeast-1
AWS_INSTANCE_ID=i-your-instance-id

# Nếu VPS đã gắn IAM Role (khuyên dùng), để trống 2 dòng dưới:
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=

# (Tùy chọn) Webhook đổi IP Proxy nếu không dùng AWS:
# PROXY_ROTATION_URL=http://proxy-provider.com/rotate?key=abc
```

---

### Bước 3: Triển khai One-Click (`deploy.sh`)

Chỉ cần cấp quyền và chạy script tự động:
```bash
chmod +x deploy.sh
./deploy.sh
```
Script sẽ tự động:
- Cài đặt `ffmpeg`, `curl`, `python3`, `pip`.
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

---

## 🔄 CẤU HÌNH XOAY IP TRÊN VPS AWS EC2

Để VPS EC2 có thể tự động đổi Elastic IP khi bị TikTok/Cloudflare chặn, bạn thực hiện 1 trong 2 cách sau:

### Cách 1: Gán IAM Role cho EC2 (Bảo Mật & Khuyên Dùng Nhất)
1. Vào **AWS Console** $\rightarrow$ **IAM** $\rightarrow$ **Roles** $\rightarrow$ **Create Role**.
2. Chọn **AWS service** $\rightarrow$ **EC2**.
3. Tạo policy với quyền sau và gán vào Role:
```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "ec2:AllocateAddress",
                "ec2:AssociateAddress",
                "ec2:DisassociateAddress",
                "ec2:ReleaseAddress",
                "ec2:DescribeAddresses",
                "ec2:DescribeInstances"
            ],
            "Resource": "*"
        }
    ]
}
```
4. Vào **EC2 Dashboard** $\rightarrow$ Click chuột phải vào VPS Instance $\rightarrow$ **Security** $\rightarrow$ **Modify IAM role** $\rightarrow$ Chọn Role vừa tạo.
*(Khi dùng cách này, không cần điền Access Key/Secret Key vào file `.env`)*.

### Cách 2: Điền Access Key & Secret Key vào `.env`
Điền trực tiếp `AWS_ACCESS_KEY_ID` và `AWS_SECRET_ACCESS_KEY` của tài khoản IAM có quyền EC2 vào file `.env`.

---

## 📡 API Quản Lý & Tải Video

| Endpoint | Method | Chức năng |
| :--- | :--- | :--- |
| `/` | `GET` | Giao diện web nhập link, chọn format và duyệt kênh |
| `/health` | `GET` | Kiểm tra trạng thái server, cache và provider |
| `/api/extract` | `POST` | Bóc metadata và danh sách format, không tải file về VPS |
| `/api/stream?t=...` | `GET` | Stream video qua backend, hỗ trợ Range và tên file tải xuống |
| `/api/channel` | `POST` | Liệt kê video trong channel/playlist/profile bằng flat extraction |
| `https://download.meohd.io.vn/v1/{platform}/download` | `POST` | Alias backend theo platform |
| `https://download.meohd.io.vn/v1/extract` | `POST` | Contract backend chính; tự nhận diện platform |
| `https://download.meohd.io.vn/v1/stream?t=...` | `GET` | Stream token backend, hỗ trợ Range |
| `/api/v1/download` | `POST` | Alias deprecated cho client backend cũ |
| `https://download.meohd.io.vn/v1/channel` | `POST` | Backend API liệt kê video kênh |
| `https://download.meohd.io.vn/v1/batch-download` | `POST` | Backend API extract hàng loạt |
| `/v1/admin/api-keys` | `POST/GET` | Cấp và liệt kê API key động bằng khóa admin |
| `/v1/admin/api-keys/{key_id}` | `DELETE` | Thu hồi API key động |
| `/docs` | `GET` | Swagger UI tương tác trực tiếp |

### API nhẹ tương thích kiểu GenDownload

Các endpoint `/api/extract`, `/api/stream`, `/api/channel` và `/health`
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
attachment`. VPS không tải trước, không ghép FFmpeg và không lưu video.

Ví dụ response rút gọn:

```json
{
  "video_id": "123",
  "webpage_url": "https://www.tiktok.com/@creator/video/123",
  "source": "tiktok",
  "provider": "tikwm",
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
      "stream_url": "https://api.example/api/stream?t=..."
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
được gộp thành một lần gọi provider. Mặc định chỉ 4 extractor được chạy đồng thời và public
API giới hạn 60 request mỗi phút trên mỗi IP.

```ini
MAX_CONCURRENT_EXTRACTS=4
EXTRACT_CACHE_TTL_SECONDS=90
CHANNEL_CACHE_TTL_SECONDS=120
EXTRACT_CACHE_MAX_ITEMS=512
PUBLIC_RATE_LIMIT_PER_MINUTE=60
```

### Chạy với Docker Compose
 
Hệ thống sử dụng `Dockerfile` siêu nhẹ (Zero FFmpeg, ~120MB) và khởi chạy hoàn toàn tự động qua `docker-compose.yml`:
 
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

### Cấp và thu hồi API key động

Production lưu hash của key trong SQLite tại volume `state`; không lưu plaintext và không
dùng Redis. `ADMIN_API_KEY` chỉ dùng cho API quản trị và phải khác `API_KEY`.

Cấp key có thời hạn 90 ngày:

```bash
curl -X POST "https://download.meohd.io.vn/v1/admin/api-keys" \
  -H "X-API-Key: $ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"client_id":"service-a","description":"Backend service A","expires_in_days":90}'
```

Response trả trường `api_key` đúng một lần; cần lưu ngay vào secret manager của client.
Các lần liệt kê sau chỉ trả `key_id`, `key_prefix`, trạng thái và thời hạn:

```bash
curl "https://download.meohd.io.vn/v1/admin/api-keys" \
  -H "X-API-Key: $ADMIN_API_KEY"
```

Thu hồi key:

```bash
curl -X DELETE "https://download.meohd.io.vn/v1/admin/api-keys/<key_id>" \
  -H "X-API-Key: $ADMIN_API_KEY"
```

Endpoint khuyến nghị cho đối tác, chỉ `url` là bắt buộc:

```bash
curl -X POST "https://download.meohd.io.vn/v1/extract" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"url":"https://www.facebook.com/share/v/VIDEO_ID/","platform":"facebook"}'
```

`platform` là hint tùy chọn; bỏ trường này để backend tự nhận diện. Các platform hợp lệ:
`tiktok`, `facebook`, `youtube`, `douyin`, `generic`. Backend trả `422 platform_mismatch`
nếu hint hoặc platform trên alias path không khớp URL. Các route
`/v1/{platform}/download` trên API hostname là alias tiện dụng. Các route cũ được
giữ deprecated trong giai đoạn chuyển đổi.

Request download chỉ nhận `url`. Service không lưu hoặc upload file và luôn trả
`download_url` thuộc backend; URL provider chỉ tồn tại trong token TTL ở RAM.

Các giới hạn vận hành có thể cấu hình trong `.env`:

```ini
MAX_CONCURRENT_DOWNLOADS=4
DOWNLOAD_QUEUE_WAIT_SECONDS=30
MAX_VIDEO_SIZE_MB=1024
MAX_VIDEO_DURATION_SECONDS=0
YTDLP_RETRIES=3
YTDLP_FRAGMENT_RETRIES=3
PUBLIC_STREAM_RATE_LIMIT_PER_MINUTE=30
MAX_CONCURRENT_STREAMS=8
MAX_STREAM_REQUESTS_PER_TOKEN=8
MAX_STREAM_DURATION_SECONDS=900
MIN_STREAM_BYTES_PER_SECOND=1024
MAX_GLOBAL_BATCH_WORKERS=10
```

`MAX_VIDEO_DURATION_SECONDS=0` nghĩa là không giới hạn thời lượng. Không truyền `dest_dir` hoặc `custom_filename` qua API; service tự sinh tên file an toàn và không trùng nhau.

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

Service không yêu cầu Redis hoặc worker nền. Compose production luôn chạy một worker Uvicorn
để token stream, cache extract và rate limit dùng chung một vùng nhớ. Không tăng `--workers`
nếu chưa thay kiến trúc lưu trạng thái.

---

## Provider link tải

Provider mặc định được đăng ký theo thứ tự:

1. `ssstik` chỉ nhận URL TikTok và trả link video trực tiếp.
2. `tikwm` là fallback API thứ hai cho TikTok (hỗ trợ cả bóc video đơn lẫn quét toàn bộ profile/kênh qua API user/posts).
3. `yt-dlp` là fallback tổng quát cho TikTok và các nền tảng còn lại.

Có thể thêm một bên tích hợp mới bằng cách kế thừa `BaseLinkProvider` rồi gọi
`default_link_providers.register(...)`. API contract không đổi khi thay hoặc thêm provider.

```ini
ENABLE_SSSTIK_PROVIDER=true
TIKTOK_SSSTIK_API_URL=https://ssstik.io/abc?url=dl
ENABLE_TIKWM_PROVIDER=true
TIKTOK_TIKWM_API_URL=https://www.tikwm.com/api/
TIKTOK_TIKWM_USER_POSTS_API_URL=https://www.tikwm.com/api/user/posts
TIKTOK_PROVIDER_TIMEOUT_SECONDS=10
YTDLP_PROXY=
YOUTUBE_COOKIES_FILE=
```
