# 🚀 Centralized Video Downloader Service (Dịch vụ Tải Video Trung Tâm)

Dịch vụ độc lập chuyên tải video sạch logo (No-watermark) từ **TikTok, Douyin, Facebook Reels/Watch, YouTube Shorts, v.v.** Cung cấp REST API chuẩn để tất cả các dự án khác (Bot Telegram, Tool Reup, Web App, Worker) có thể gọi dùng chung dễ dàng.

---

## 🌟 Tính Năng Nổi Bật

1. **Kiến trúc Modular / Strategy Pattern:**
   * Mỗi nền tảng nằm trong thư mục `platforms/` (`tiktok.py`, `douyin.py`, `facebook.py`, `generic.py`).
   * Thêm nền tảng mới (Douyin, Kuaishou, Instagram...) chỉ cần tạo 1 file kế thừa `BaseDownloader` mà **không ảnh hưởng đến code cũ**.
2. **Đa tầng dự phòng (Multi-fallback):**
   * **TikTok:** SSSTik (Ưu tiên TikTok Shop/Affiliate) $\rightarrow$ TikWM API $\rightarrow$ yt-dlp $\rightarrow$ Xoay IP AWS.
   * **Douyin:** TikWM unwatermarked $\rightarrow$ yt-dlp.
   * **Facebook:** Cào trực tiếp stream HD/SD $\rightarrow$ yt-dlp (+ hỗ trợ cookies).
3. **Quét kênh (Channel Extractor):** Lấy danh sách video mới nhất từ profile kênh tác giả.
4. **Tải hàng loạt đa luồng (Batch Download):** Xử lý song song với `ThreadPoolExecutor`.
5. **Bảo mật & Ổn định:** Chống tấn công SSRF, tự ngắt tiến trình con khi timeout, chống tràn bộ nhớ.

---

## 🛠️ Cài Đặt & Khởi Chạy

### 1. Cài đặt thư viện:
```bash
pip install -r requirements.txt
```

### 2. Khởi chạy Server (Port 8001):
* **Trên Windows:** Nhấp đúp vào file `run.bat` hoặc chạy:
```bash
python main.py
```
* API Docs tự động (Swagger UI): **`http://localhost:8001/docs`**

---

## 📡 Tài Liệu REST API

### 1. Tải 1 Video Đơn Lẻ (`POST /api/v1/download`)
* **Request Body:**
```json
{
  "url": "https://vt.tiktok.com/ZSVf9cXvW/",
  "custom_filename": "video_test.mp4"
}
```
* **Response:**
```json
{
  "success": true,
  "platform": "tiktok",
  "video_id": "7345678901234567890",
  "file_path": "C:\\path\\to\\downloads\\video_test.mp4",
  "download_url": "/files/video_test.mp4",
  "title": "Tên video gốc...",
  "author": "Thu Review",
  "author_username": "thureview99",
  "engine": "ssstik"
}
```

---

### 2. Lấy Danh Sách Video Mới Từ Kênh (`POST /api/v1/channel/videos`)
* **Request Body:**
```json
{
  "username_or_url": "@thureview99",
  "limit": 10
}
```
* **Response:**
```json
{
  "success": true,
  "username_or_url": "@thureview99",
  "count": 10,
  "video_urls": [
    "https://www.tiktok.com/@thureview99/video/7345678901234567890",
    "https://www.tiktok.com/@thureview99/video/7345678901234567891"
  ]
}
```

---

### 3. Tải Hàng Loạt Đa Luồng (`POST /api/v1/batch-download`)
* **Request Body:**
```json
{
  "urls": [
    "https://vt.tiktok.com/link1",
    "https://www.facebook.com/reel/123456",
    "https://v.douyin.com/abcxyz"
  ],
  "max_workers": 3
}
```

---

## 💻 Mẫu Gọi Từ Các Dự Án Khác

### Python (Chỉ 3 dòng code):
```python
import requests

res = requests.post("http://localhost:8001/api/v1/download", json={
    "url": "https://vt.tiktok.com/ZSVf9cXvW/"
}).json()

if res["success"]:
    print("Đường dẫn file video:", res["file_path"])
    print("Tiêu đề:", res["title"])
```

### Node.js / JavaScript (Fetch):
```javascript
const res = await fetch("http://localhost:8001/api/v1/download", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ url: "https://vt.tiktok.com/ZSVf9cXvW/" })
});
const data = await res.json();
console.log(data.file_path);
```

### cURL:
```bash
curl -X POST "http://localhost:8001/api/v1/download" \
     -H "Content-Type: application/json" \
     -d '{"url": "https://vt.tiktok.com/ZSVf9cXvW/"}'
```
