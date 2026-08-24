# 🚀 Centralized Video Downloader Service (Dịch vụ Tải Video Trung Tâm)

Dịch vụ độc lập chuyên tải video sạch logo (No-watermark) từ **TikTok, Douyin, Facebook Reels/Watch, YouTube Shorts, v.v.** Cung cấp REST API chuẩn để tất cả các dự án khác (Bot Telegram, Tool Reup, Web App, Worker) có thể gọi dùng chung dễ dàng và tích hợp cơ chế **tự động xoay IP khi bị chặn (Rate Limit / 403 / Cloudflare)**.

---

## 🌟 Tính Năng Nổi Bật

1. **Kiến trúc Modular / Strategy Pattern:**
   * Mỗi nền tảng nằm trong thư mục `platforms/` (`tiktok.py`, `douyin.py`, `facebook.py`, `generic.py`).
   * Thêm nền tảng mới chỉ cần tạo file kế thừa `BaseDownloader`.
2. **Đa tầng dự phòng (Multi-fallback):**
   * **TikTok:** SSSTik $\rightarrow$ TikWM API $\rightarrow$ yt-dlp $\rightarrow$ Tự động xoay IP VPS.
   * **Douyin:** TikWM unwatermarked $\rightarrow$ yt-dlp.
   * **Facebook:** Cào stream HD/SD $\rightarrow$ yt-dlp.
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
AWS_INSTANCE_ID=i-078f9fb37bcb05f75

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
docker-compose up -d --build
```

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
| `/health` | `GET` | Kiểm tra trạng thái server, Public IP & Cloudflare R2 |
| `/api/v1/ip-status` | `GET` | Xem chi tiết IP hiện tại và cấu hình xoay IP |
| `/api/v1/storage/status`| `GET` | Xem trạng thái cấu hình Cloudflare R2 Storage |
| `/api/v1/rotate-ip` | `POST` | Kích hoạt đổi Public IP ngay lập tức |
| `/api/v1/download` | `POST` | Tải 1 video đơn lẻ (Hỗ trợ upload R2 & xóa local) |
| `/api/v1/channel/videos` | `POST` | Cào danh sách video từ kênh Profile |
| `/api/v1/batch-download` | `POST` | Tải hàng loạt đa luồng (Hỗ trợ upload R2) |
| `/docs` | `GET` | Swagger UI tương tác trực tiếp |

---

## ☁️ CẤU HÌNH CLOUDFLARE R2 (TỰ ĐỘNG UPLOAD VIDEO)

Tích hợp Cloudflare R2 giúp dịch vụ lưu trữ video không giới hạn, **miễn phí 100% băng thông tải ra (Egress)** và tự động dọn dẹp ổ cứng VPS.

### 1. Lấy thông tin kết nối từ Cloudflare:
1. Vào **Cloudflare Dashboard** $\rightarrow$ **R2 Object Storage** $\rightarrow$ **Create bucket** (ví dụ: `video-downloader`).
2. Vào **Manage R2 API Tokens** $\rightarrow$ **Create API Token** (chọn quyền `Object Read & Write`).
3. Copy **Account ID**, **Access Key ID**, **Secret Access Key**.
4. Vào bucket vừa tạo $\rightarrow$ **Settings** $\rightarrow$ **Public Access** $\rightarrow$ Bật `R2.dev subdomain` hoặc gán **Custom Domain** (ví dụ: `https://pub-xxxx.r2.dev` hoặc `https://cdn.yourdomain.com`).

### 2. Điền vào `.env`:
```ini
ENABLE_R2_STORAGE=true
R2_ACCOUNT_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
R2_ACCESS_KEY_ID=xxxxxxxxxxxxxxxxxxxxxxxx
R2_SECRET_ACCESS_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
R2_BUCKET_NAME=video-downloader
R2_PUBLIC_DOMAIN=https://pub-xxxxxxxx.r2.dev
R2_AUTO_DELETE_LOCAL=true
```

Khi bật `ENABLE_R2_STORAGE=true`:
- Khi gọi `POST /api/v1/download`, video sau khi tải về VPS sẽ tự động được đẩy lên R2.
- `download_url` và `r2_url` sẽ trả về link R2 trực tiếp cho client tải.
- File local trên VPS sẽ được xóa ngay lập tức để giữ VPS luôn nhẹ (`R2_AUTO_DELETE_LOCAL=true`).

---

### Test xoay IP thủ công qua cURL:
```bash
curl -X POST "http://localhost:8001/api/v1/rotate-ip?force=true"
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


