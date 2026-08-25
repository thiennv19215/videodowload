# 🚀 Centralized Video Downloader Service (Dịch vụ Tải Video Trung Tâm)

📘 Tài liệu REST API dành cho đối tác: [docs/API_INTEGRATION.md](docs/API_INTEGRATION.md)

Dịch vụ độc lập chuyên tải video sạch logo (No-watermark) từ **TikTok, Douyin, Facebook Reels/Watch, YouTube Shorts, v.v.** Cung cấp REST API chuẩn để tất cả các dự án khác (Bot Telegram, Tool Reup, Web App, Worker) có thể gọi dùng chung dễ dàng và tích hợp cơ chế **tự động xoay IP khi bị chặn (Rate Limit / 403 / Cloudflare)**.

---

## 🌟 Tính Năng Nổi Bật

1. **Kiến trúc Modular / Strategy Pattern:**
   * Luồng trả link dùng `LinkProviderRegistry`; mỗi bên tích hợp chỉ cần implement `BaseLinkProvider`.
   * TikTok chạy TikWM và SSSTik song song rồi fallback yt-dlp. Các nền tảng khác dùng provider yt-dlp tổng quát.
   * Luồng tải file legacy vẫn tách theo nền tảng trong thư mục `platforms/`.
2. **Đa tầng dự phòng (Multi-fallback):**
   * **TikTok:** SSSTik $\rightarrow$ TikWM API $\rightarrow$ yt-dlp $\rightarrow$ Tự động xoay IP VPS.
   * **Douyin:** TikWM unwatermarked $\rightarrow$ yt-dlp.
   * **Facebook:** Cào stream HD/SD $\rightarrow$ yt-dlp.
   * **YouTube:** Luồng riêng bằng yt-dlp, hỗ trợ watch, Shorts, live và youtu.be.
3. **Cơ Chế Xoay IP Đa Dạng (IP Rotator):**
   * **AWS EC2 Elastic IP:** Tự động cấp phát IP mới, gán vào VPS và giải phóng IP cũ trong 2 giây.
   * **Rotating Proxy Webhook:** Hỗ trợ gọi URL webhook để đổi IP proxy 4G/dân cư.
4. **Quét kênh (Channel Extractor) & Tải hàng loạt đa luồng (Batch Download)**.
5. **Sẵn sàng triển khai VPS:** Đi kèm `Dockerfile`, `docker-compose.yml`, `deploy.sh` và `video-downloader.service`.

---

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
| `https://api.meohd.io.vn/v1/{platform}/download` | `POST` | Alias backend theo platform |
| `https://api.meohd.io.vn/v1/extract` | `POST` | Contract backend chính; tự nhận diện platform |
| `https://api.meohd.io.vn/v1/stream?t=...` | `GET` | Stream token backend, hỗ trợ Range |
| `/api/v1/ip-status` | `GET` | Xem chi tiết IP hiện tại và cấu hình xoay IP |
| `/api/v1/rotate-ip` | `POST` | Kích hoạt đổi Public IP ngay lập tức |
| `/api/v1/download` | `POST` | Alias deprecated cho client backend cũ |
| `https://api.meohd.io.vn/v1/channel/videos` | `POST` | Backend API liệt kê video kênh |
| `https://api.meohd.io.vn/v1/batch-download` | `POST` | Backend API extract hàng loạt |
| `https://api.meohd.io.vn/v1/jobs` | `POST` | Backend API tạo job extract nền |
| `https://api.meohd.io.vn/v1/jobs/{job_id}` | `GET/DELETE` | Xem hoặc hủy job backend |
| `/docs` | `GET` | Swagger UI tương tác trực tiếp |

### API nhẹ tương thích kiểu GenDownload

Các endpoint `/api/extract`, `/api/stream`, `/api/channel` và `/health`
không yêu cầu API key. Backend khác gọi hostname riêng `api.meohd.io.vn` với prefix `/v1`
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

### Chạy chế độ Lite

Chế độ Lite chỉ chạy FastAPI + provider TikTok + yt-dlp fallback, không cài FFmpeg và không
khởi động Redis, worker và volume downloads:

```bash
docker compose -f docker-compose.lite.yml up -d --build
```

Chế độ đầy đủ cũ vẫn dùng `docker-compose.yml`. Lite phù hợp khi frontend chỉ cần metadata
và stream qua cùng process; không dùng Lite nếu cần các endpoint quản trị AWS hoặc job RQ cũ.

---

## Xác thực API

Các endpoint `https://api.meohd.io.vn/v1/*` (trừ URL stream có token) và `/files/*` yêu cầu API key.
Endpoint quản trị IP dùng khóa admin riêng.
Có thể cấu hình nhiều khóa backend bằng `BACKEND_API_KEYS_JSON`; quota được tính riêng theo
`client_id` và lưu trong Redis. `API_KEY` vẫn hoạt động như client `default` để tương thích cũ.

Tự động đổi Elastic IP mặc định bị tắt (`ENABLE_AUTO_IP_ROTATION=false`) để tránh làm thay đổi địa chỉ ingress của chính API. Chỉ bật khi service nằm sau một ingress ổn định hoặc dùng cơ chế egress phù hợp.

```ini
API_KEY=mot-chuoi-bi-mat-dai-va-ngau-nhien
ADMIN_API_KEY=mot-chuoi-quan-tri-khac
```

Client có thể gửi một trong hai header sau:

```http
X-API-Key: <API_KEY>
Authorization: Bearer <API_KEY>
```

Endpoint khuyến nghị cho đối tác, chỉ `url` là bắt buộc:

```bash
curl -X POST "https://api.meohd.io.vn/v1/extract" \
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
`download_url` thuộc backend; URL provider chỉ tồn tại trong token TTL ở Redis.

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
PUBLIC_BASE_URL=https://dowload.meohd.io.vn
BACKEND_API_BASE_URL=https://api.meohd.io.vn
CLOUDFLARE_TUNNEL_TOKEN=<tunnel-token>
```

Trong Cloudflare Dashboard, cấu hình Published application:

- Public hostname: `dowload.meohd.io.vn`
- Service type: `HTTP`
- Service URL: `video-downloader:8001`

Không dùng `localhost:8001` ở đây vì `cloudflared` chạy trong container riêng. Token là
secret, chỉ lưu trong `.env` mode `600` trên VPS và phải rotate nếu bị lộ.

### Tải nền bằng Redis/RQ

`POST https://api.meohd.io.vn/v1/extract` chỉ extract đồng bộ. Với tải nền, dùng job API
để đưa bước extract vào Redis/RQ:

```bash
curl -X POST "https://api.meohd.io.vn/v1/jobs" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"url":"https://www.youtube.com/watch?v=VIDEO_ID","idempotency_key":"request-123"}'
```

API trả HTTP 202 cùng `job_id`. Dùng endpoint sau để lấy trạng thái:

```bash
curl "https://api.meohd.io.vn/v1/jobs/<job_id>" \
  -H "X-API-Key: $API_KEY"
```

TikTok dùng queue/worker `tiktok` riêng, YouTube dùng queue/worker `youtube` riêng.
Facebook, Douyin và generic dùng worker nhanh chung. Vì vậy một provider chậm không chặn
toàn bộ nguồn còn lại. Có thể tăng worker bằng:

```bash
docker compose up -d --scale download-worker-tiktok=3 --scale download-worker-fast=3 --scale download-worker-youtube=2
```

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
```

---

### Test xoay IP thủ công qua cURL:
```bash
curl -X POST "http://localhost:8001/api/v1/rotate-ip?force=true" \
  -H "X-API-Key: $ADMIN_API_KEY"
```
Response:
```json
{
  "success": true,
  "old_ip": "54.255.80.16",
  "new_ip": "13.212.110.45",
  "new_allocation_id": "eipalloc-0abcd1234ef",
  "rotation_applied": true
}
```
