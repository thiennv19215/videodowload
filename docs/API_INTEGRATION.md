# Video Downloader API – Tài liệu Tích hợp Hệ thống (Standard API Contract)

Tài liệu này hướng dẫn chi tiết cách tích hợp vào hệ thống Video Downloader Service thông qua các endpoint chuẩn hoá theo từng nền tảng (`/v1/{platform}/download`).

---

## 1. Tổng quan kiến trúc & Luồng hoạt động

```mermaid
sequenceDiagram
    autonumber
    actor Client as Ứng dụng / Bot / Backend
    participant API as Video Downloader API
    participant CDN as Mạng xã hội / CDN Gốc

    Client->>API: POST /v1/{platform}/download + X-API-Key { url }
    API->>API: Phân tích link, tạo Token ngắn hạn (TTL 15m)
    API-->>Client: Trả về Metadata + download_url + formats

    Client->>API: GET /v1/stream?t=TOKEN (Kèm Range byte nếu cần)
    API->>CDN: Mở Stream proxy trực tiếp
    CDN-->>API: Stream chunks
    API-->>Client: Stream video trực tiếp về Client (hỗ trợ tua/resume)
```

---

## 2. Base URL & Tài liệu tương tác

- **Base URL**: `https://download.meohd.io.vn`
- **Interactive Swagger UI**: [https://download.meohd.io.vn/docs](https://download.meohd.io.vn/docs)
- **OpenAPI JSON Schema**: `https://download.meohd.io.vn/openapi.json`
- **Content-Type**: `application/json`

Mọi request `/v1/*` phải gửi một trong hai header sau, ngoại trừ URL `/v1/stream`
đã có token ngắn hạn:

```http
X-API-Key: <API_KEY>
Authorization: Bearer <API_KEY>
```

Key tích hợp có thể được cấp và thu hồi động qua nhóm endpoint `/v1/admin/api-keys`.
Các endpoint quản trị này dùng `ADMIN_API_KEY` riêng; plaintext của key mới chỉ được trả
một lần khi cấp.

---

## 3. Danh sách Endpoints Chuẩn hoá theo Platform

| Nền tảng | Endpoint Khuyên dùng | Mô tả |
| :--- | :--- | :--- |
| **TikTok** | `POST /v1/tiktok/download` | Lấy link tải video TikTok (No Watermark) |
| **Facebook** | `POST /v1/facebook/download` | Lấy link tải Facebook Reels / Video |
| **YouTube** | `POST /v1/youtube/download` | Lấy link tải YouTube Video / Shorts / Audio |
| **Douyin** | `POST /v1/douyin/download` | Lấy link tải video Douyin không logo |
| **Khác** | `POST /v1/generic/download` | Instagram, Threads, Twitter/X, Vimeo, v.v. |
| **Tự nhận diện** | `POST /v1/download` | Tự động phân tích và nhận diện platform từ URL |
| **Nhiều link** | `POST /v1/batch` | Bóc tách đồng thời tối đa 50 video |
| **Kênh/Profile** | `POST /v1/channel` | Lấy danh sách video mới nhất từ Channel/User |
| **Stream proxy** | `GET /v1/stream?t={token}` | Tải/Stream video trực tiếp qua proxy |

---

## 4. Chi tiết Request & Response

### 4.1. Lấy link tải video theo Platform (`POST /v1/{platform}/download`)

#### 📥 Request Body
```json
{
  "url": "https://www.tiktok.com/@creator/video/1234567890"
}
```


#### 🛡️ Cơ chế Validation Platform:
Nếu gọi `/v1/tiktok/download` nhưng truyền URL của Facebook, hệ thống sẽ trả lỗi `422 Unprocessable Entity`:
```json
{
  "detail": {
    "code": "platform_mismatch",
    "message": "URL không khớp với platform 'tiktok' đã chỉ định",
    "requested_platform": "tiktok",
    "detected_platform": "facebook"
  }
}
```

#### 📤 Response Thành Công (`200 OK`)
```json
{
  "platform": "tiktok",
  "video_id": "1234567890",
  "webpage_url": "https://www.tiktok.com/@creator/video/1234567890",
  "title": "Tiêu đề video",
  "caption": "Mô tả đầy đủ bài đăng #review",
  "thumbnail": "https://p16-sign.tiktokcdn.com/cover.jpeg",
  "duration": 30,
  "user": {
    "id": "7123456",
    "username": "creator",
    "display_name": "Tên Hiển Thị",
    "avatar_url": "https://p16-sign.tiktokcdn.com/avatar.jpeg",
    "followers": 120000
  },
  "engagement": {
    "views": 500000,
    "likes": 25000,
    "comments": 450,
    "shares": 1500
  },
  "download_url": "https://download.meohd.io.vn/v1/stream?t=eyJhbGciOi...",
  "formats": [
    {
      "label": "1080p (HD No Watermark)",
      "type": "video",
      "ext": "mp4",
      "filesize": 15728640,
      "download_url": "https://download.meohd.io.vn/v1/stream?t=TOKEN_HD...",
      "has_video": true,
      "has_audio": true
    },
    {
      "label": "Audio Only (MP3)",
      "type": "audio",
      "ext": "mp3",
      "download_url": "https://download.meohd.io.vn/v1/stream?t=TOKEN_AUDIO...",
      "has_video": false,
      "has_audio": true
    }
  ]
}
```

---

### 4.2. Tải / Stream Video (`GET /v1/stream`)

Gọi `download_url` nhận được từ response ở trên:

```bash
curl -L "https://download.meohd.io.vn/v1/stream?t=TOKEN" -o video.mp4
```

Hỗ trợ header `Range: bytes=0-1048575` để stream từng đoạn hoặc tiếp tục tải (resume).

---

### 4.3. Bóc tách nhiều video đồng thời (`POST /v1/batch`)

#### 📥 Request:
```json
{
  "urls": [
    "https://www.tiktok.com/@creator/video/111",
    "https://www.youtube.com/watch?v=222",
    "https://www.facebook.com/reel/333"
  ],
  "max_workers": 3
}
```

---

## 5. Mã nguồn tích hợp mẫu

### 🐍 Python (Requests)
```python
import requests

BASE_URL = "https://download.meohd.io.vn"
API_KEY = "replace-with-backend-api-key"

def download_tiktok_video(tiktok_url: str, output_path: str = "tiktok.mp4"):
    # 1. Gọi endpoint chuyên biệt cho TikTok
    res = requests.post(
        f"{BASE_URL}/v1/tiktok/download",
        json={"url": tiktok_url},
        headers={"X-API-Key": API_KEY},
        timeout=30,
    )
    res.raise_for_status()
    data = res.json()
    
    print(f"🎬 Tải video: {data['title']}")
    print(f"👤 Kênh: {data['user']['display_name']}")
    
    # 2. Stream dữ liệu về file
    stream_url = data["download_url"]
    with requests.get(stream_url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(output_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=512 * 1024):
                if chunk:
                    f.write(chunk)
                    
    print(f"✅ Đã lưu video vào {output_path}")

download_tiktok_video("https://www.tiktok.com/@creator/video/1234567890")
```

### ⚡ Node.js / TypeScript
```typescript
import fs from "node:fs";
import { Readable } from "node:stream";

const BASE_URL = "https://download.meohd.io.vn";
const API_KEY = "replace-with-backend-api-key";

async function downloadFacebookVideo(fbUrl: string, outputPath = "facebook.mp4") {
  // 1. Lấy link tải từ route Facebook
  const res = await fetch(`${BASE_URL}/v1/facebook/download`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": API_KEY,
    },
    body: JSON.stringify({ url: fbUrl }),
  });
  
  if (!res.ok) {
    const errorData = await res.json();
    throw new Error(`Lỗi: ${JSON.stringify(errorData)}`);
  }
  
  const videoData = await res.json();
  console.log(`🎬 Video: ${videoData.title}`);

  // 2. Stream về file
  const mediaRes = await fetch(videoData.download_url);
  if (!mediaRes.ok || !mediaRes.body) {
    throw new Error(`Lỗi tải stream: ${mediaRes.statusText}`);
  }

  const fileStream = fs.createWriteStream(outputPath);
  // @ts-ignore
  await Readable.fromWeb(mediaRes.body).pipe(fileStream);
  console.log(`✅ Tải thành công: ${outputPath}`);
}
```

---

## 5. Quét Kênh & Profile (`POST /api/channel` hoặc `/v1/channel`)

Dùng để lấy danh sách N video mới nhất từ Channel/Profile (hỗ trợ TikTok, YouTube, v.v.), tự động xoay User-Agent Mobile để tránh bị chặn.

### 📥 Request Body
```json
{
  "url": "https://www.tiktok.com/@vtv24news",
  "limit": 3
}
```

### 📤 Response Thành Công (`200 OK`)
```json
{
  "source": "tiktokuser",
  "channel_title": "vtv24news",
  "channel_url": "https://www.tiktok.com/@vtv24news",
  "count": 3,
  "items": [
    {
      "id": "7677784638051421461",
      "url": "https://www.tiktok.com/@vtv24news/video/7677784638051421461",
      "title": "Tiêu đề video...",
      "caption": "Toàn bộ nội dung caption đầy đủ...",
      "description": "Nội dung miêu tả...",
      "hashtags": ["#vtv24", "#tiktoknews", "#VTV"],
      "author": "VTV24",
      "author_username": "vtv24news",
      "channel": "VTV24",
      "thumbnail": "https://p16-common-sign.tiktokcdn.com/...",
      "duration": 47,
      "views": 15900,
      "likes": 312,
      "comments": 0,
      "shares": 1,
      "published_at": "2026-08-25T03:30:00Z"
    }
  ]
}
```
