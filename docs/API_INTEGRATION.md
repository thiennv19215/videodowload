# GenDownload REST API – Tài liệu tích hợp đối tác

Tài liệu này mô tả contract dành cho Bot, Web App, Worker và hệ thống bên thứ ba cần lấy
metadata và tải video qua GenDownload.

## 1. Tổng quan

GenDownload không upload video lên R2 hoặc lưu media lâu dài. Luồng chuẩn:

1. Client gửi URL video tới API.
2. API bóc metadata và tạo `download_url` ngắn hạn thuộc backend GenDownload.
3. Client gọi `download_url` để nhận video dạng streaming.
4. Backend đọc dữ liệu từ provider/CDN và chuyển tiếp trực tiếp cho client.

URL media gốc của provider không xuất hiện trong response tích hợp.

## 2. Base URL và phiên bản

```text
https://dowload.meohd.io.vn
```

API dành cho backend đối tác sử dụng prefix `/api/partner/v1`. Ví dụ:

```text
https://dowload.meohd.io.vn/api/partner/v1/extract
```

Không nên phụ thuộc vào endpoint public không version như `/api/extract`; endpoint này chủ
yếu phục vụ frontend GenDownload.

## 3. Xác thực

Các endpoint extract/job/batch dưới `/api/partner/v1/*` yêu cầu API key riêng cho từng đối tác.
Riêng `GET /api/partner/v1/stream?t=...` dùng token tải ngắn hạn nằm trong URL response và không
yêu cầu gửi lại API key. Sử dụng một trong hai header sau khi gọi endpoint extract:

```http
X-API-Key: <API_KEY>
```

```http
Authorization: Bearer <API_KEY>
```

Không đặt API key trong query string hoặc source code frontend. Với ứng dụng web, frontend
nên gọi backend của đối tác; backend đó mới gọi GenDownload.

Quota mặc định là 120 request/phút cho mỗi đối tác và được chia sẻ giữa các instance qua
Redis. Riêng batch được giới hạn 10 request/phút/đối tác. Khi vượt quota, API trả `429`
cùng header `Retry-After`.

## 4. Extract một video

### Request

```http
POST /api/partner/v1/extract
Content-Type: application/json
X-API-Key: <API_KEY>
```

```json
{
  "platform": "tiktok",
  "url": "https://www.tiktok.com/@creator/video/123456789"
}
```

Chỉ `url` là bắt buộc. `platform` là hint tùy chọn; nếu bỏ trống backend tự nhận diện
từ hostname. Nếu truyền hint sai, API trả `422 platform_mismatch`.

### Response thành công

```json
{
  "success": true,
  "request_id": "req_example123",
  "expires_in": 900,
  "video_id": "123456789",
  "webpage_url": "https://www.tiktok.com/@creator/video/123456789",
  "title": "Tiêu đề hoặc caption video",
  "caption": "Nội dung đầy đủ #review @friend",
  "description": "Nội dung đầy đủ #review @friend",
  "content": "Nội dung đầy đủ #review @friend",
  "hashtags": ["#review"],
  "mentions": ["@friend"],
  "tags": [],
  "user": {
    "id": "user-id",
    "username": "creator",
    "display_name": "Creator Name",
    "avatar_url": "https://cdn.example/avatar.jpg",
    "profile_url": "https://www.tiktok.com/@creator",
    "bio": "",
    "verified": false,
    "followers": 1000,
    "following": 100,
    "total_likes": 50000
  },
  "thumbnail": "https://cdn.example/cover.jpg",
  "duration": 15,
  "published_at": "2026-08-24T10:00:00Z",
  "source": "tiktok",
  "platform": "tiktok",
  "provider": "tikwm",
  "author": "Creator Name",
  "views": 10000,
  "engagement": {
    "views": 10000,
    "likes": 500,
    "comments": 20,
    "shares": 15,
    "favorites": 30,
    "downloads": 5
  },
  "download_url": "https://dowload.meohd.io.vn/api/partner/v1/stream?t=TOKEN",
  "stream_url": "https://dowload.meohd.io.vn/api/partner/v1/stream?t=TOKEN",
  "formats": [
    {
      "label": "720p",
      "type": "video",
      "ext": "mp4",
      "filesize": 975031,
      "download_url": "https://dowload.meohd.io.vn/api/partner/v1/stream?t=TOKEN",
      "stream_url": "https://dowload.meohd.io.vn/api/partner/v1/stream?t=TOKEN",
      "format_id": "tikwm-hd",
      "height": 720,
      "has_video": true,
      "has_audio": true
    }
  ]
}
```

Provider có thể không cung cấp đủ mọi field. Khi đó API trả chuỗi rỗng, danh sách rỗng
hoặc `null`; client cần xử lý các field tùy chọn.

Các alias tiện dụng theo nền tảng:

| Platform | Endpoint |
|---|---|
| TikTok | `POST /api/partner/v1/tiktok/download` |
| Facebook | `POST /api/partner/v1/facebook/download` |
| YouTube | `POST /api/partner/v1/youtube/download` |
| Douyin | `POST /api/partner/v1/douyin/download` |
| Nền tảng khác | `POST /api/partner/v1/generic/download` |

Nếu platform trên path không khớp hostname URL, API trả `422` với
`detail.code=platform_mismatch`. Contract chính vẫn là `POST /api/partner/v1/extract` để
đối tác không cần đổi endpoint khi bổ sung nền tảng mới. Các route `/api/v1/*` cũ được
giữ deprecated trong giai đoạn chuyển đổi.

### Chọn format

- Dùng `download_url` top-level nếu chỉ cần file video mặc định.
- Dùng `formats` nếu cần chọn độ phân giải hoặc audio.
- Chọn format có `has_video=true` và `has_audio=true` nếu cần cả hình và tiếng.
- Format ghi `(video only)` hoặc `has_audio=false` không chứa âm thanh.

## 5. Extract nhiều video

### Request

```http
POST /api/partner/v1/batch-download
Content-Type: application/json
X-API-Key: <API_KEY>
```

```json
{
  "urls": [
    "https://www.tiktok.com/@creator/video/123",
    "https://youtu.be/VIDEO_ID",
    "https://www.facebook.com/reel/456"
  ],
  "max_workers": 3
}
```

Giới hạn:

- Từ 1 đến 50 URL/request.
- `max_workers` từ 1 đến 10; khuyến nghị `3` hoặc `4`.

### Response

```json
{
  "success": true,
  "total_requested": 3,
  "total_downloaded": 2,
  "total_failed": 1,
  "downloaded": [
    {
      "success": true,
      "source_url": "https://www.tiktok.com/@creator/video/123",
      "video_id": "123",
      "title": "Video title",
      "download_url": "https://dowload.meohd.io.vn/api/partner/v1/stream?t=TOKEN",
      "formats": []
    }
  ],
  "failed": [
    {
      "url": "https://www.facebook.com/reel/456",
      "error": "Không thể bóc dữ liệu từ URL này"
    }
  ]
}
```

Mỗi phần tử `downloaded` có đầy đủ schema giống endpoint một video. Kết quả được xử lý
song song nên thứ tự không được đảm bảo giống request; dùng `source_url` để ánh xạ.

`success=true` nghĩa là có ít nhất một URL thành công. Luôn kiểm tra `failed`.

## 6. Job API bất đồng bộ

Dùng job API khi không muốn giữ HTTP request trong lúc extract.

### Tạo job

```http
POST /api/partner/v1/jobs
Content-Type: application/json
X-API-Key: <API_KEY>
```

```json
{
  "url": "https://www.tiktok.com/@creator/video/123",
  "idempotency_key": "order-123-video-1"
}
```

Response HTTP `202`:

```json
{
  "job_id": "job-id",
  "status": "queued",
  "platform": "tiktok",
  "stage": "queued",
  "status_url": "/api/partner/v1/jobs/job-id"
}
```

`idempotency_key` nên là định danh ổn định của request bên đối tác để tránh job trùng.

### Lấy trạng thái

```http
GET /api/partner/v1/jobs/{job_id}
X-API-Key: <API_KEY>
```

Các trạng thái phổ biến:

- `queued`: đang chờ worker.
- `running`: worker đang extract.
- `completed`: hoàn tất; đọc `result`.
- `failed`: thất bại; đọc `error`.
- `canceled`: job đã bị hủy.

Poll khuyến nghị: 2 giây trong 30 giây đầu, sau đó tăng lên 5 giây.

### Hủy job

```http
DELETE /api/partner/v1/jobs/{job_id}
X-API-Key: <API_KEY>
```

Job đang chạy có thể không hủy được và API sẽ trả `409`.

## 7. Tải video bằng streaming

`download_url` là bearer URL ngắn hạn. Request tải không cần gửi lại API key:

```http
GET /api/partner/v1/stream?t=TOKEN
```

```bash
curl -L "https://dowload.meohd.io.vn/api/partner/v1/stream?t=TOKEN" --output video.mp4
```

Các response header quan trọng:

```http
Content-Type: video/mp4
Content-Disposition: attachment; filename="video.mp4"; filename*=UTF-8''video.mp4
Accept-Ranges: bytes
Content-Length: 975031
Cache-Control: private, no-store
```

### Range và resume

```bash
curl -L \
  -H "Range: bytes=0-1048575" \
  "https://dowload.meohd.io.vn/api/partner/v1/stream?t=TOKEN" \
  --output first-megabyte.bin
```

Nếu upstream hỗ trợ Range, API trả HTTP `206` cùng `Content-Range`. Nếu không, API có thể
trả toàn bộ file với HTTP `200`.

### Thời hạn và giới hạn mặc định

- TTL token: 900 giây.
- Tối đa 8 request/token, bao gồm Range/resume.
- Tối đa 8 stream đồng thời trên một instance API.
- Tối đa 30 request stream/phút/IP.

Khi token hết hạn, extract lại để nhận token mới. Không lưu `download_url` như một URL
media vĩnh viễn. Đối tác nên giới hạn 4–8 download đồng thời và dùng queue khi tải lớn.

## 8. Mã lỗi

| HTTP | Ý nghĩa | Cách xử lý đề xuất |
|---:|---|---|
| `400` | URL/provider không xử lý được hoặc Range sai | Kiểm tra URL; không retry liên tục |
| `401` | API key thiếu hoặc sai | Kiểm tra header xác thực |
| `404` | Job/token không tồn tại hoặc token hết hạn | Extract lại hoặc kiểm tra `job_id` |
| `409` | Trạng thái job không cho phép thao tác | Đọc lại trạng thái job |
| `413` | Video vượt giới hạn dung lượng | Chọn format nhỏ hơn nếu có |
| `422` | JSON request không đúng schema | Sửa request theo field `detail` |
| `429` | Rate limit, queue đầy hoặc token quá số lượt | Chờ theo `Retry-After`, dùng backoff |
| `502` | Provider/CDN từ chối hoặc kết nối lỗi | Retry có backoff rồi extract lại |
| `503` | Redis/worker/stream capacity không sẵn sàng | Retry sau vài giây |

Retry đề xuất cho `429`, `502`, `503`: exponential backoff có jitter, ví dụ 2s, 5s, 10s;
tối đa 3 lần. Không tự retry `400`, `401`, `413`, `422`.

Error response thông thường:

```json
{
  "detail": "Nội dung mô tả lỗi"
}
```

Với lỗi validation Pydantic `422`, `detail` là danh sách object. Với platform không khớp,
`detail` là object có `code`, `requested_platform` và `detected_platform`.

## 9. Ví dụ JavaScript/TypeScript

Chạy ở backend Node.js, không đặt API key trong browser:

```javascript
const response = await fetch("https://dowload.meohd.io.vn/api/partner/v1/extract", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-API-Key": process.env.GENDOWNLOAD_API_KEY,
  },
  body: JSON.stringify({ url: sourceUrl, platform: platformHint }),
});

const data = await response.json();
if (!response.ok) {
  throw new Error(typeof data.detail === "string" ? data.detail : "Extract failed");
}

console.log(data.title, data.download_url);
```

Stream về file trong Node.js:

```javascript
import { createWriteStream } from "node:fs";
import { Readable } from "node:stream";

const media = await fetch(data.download_url);
if (!media.ok || !media.body) throw new Error(`Download failed: ${media.status}`);

await new Promise((resolve, reject) => {
  const output = createWriteStream("video.mp4");
  Readable.fromWeb(media.body).pipe(output).on("finish", resolve).on("error", reject);
});
```

## 10. Ví dụ Python

```python
import os
import requests

base_url = "https://dowload.meohd.io.vn"
headers = {"X-API-Key": os.environ["GENDOWNLOAD_API_KEY"]}

extract_response = requests.post(
    f"{base_url}/api/partner/v1/extract",
    headers=headers,
    json={"url": "https://www.tiktok.com/@creator/video/123", "platform": "tiktok"},
    timeout=60,
)
extract_response.raise_for_status()
video = extract_response.json()

with requests.get(video["download_url"], stream=True, timeout=(10, 60)) as media:
    media.raise_for_status()
    with open("video.mp4", "wb") as output:
        for chunk in media.iter_content(chunk_size=256 * 1024):
            if chunk:
                output.write(chunk)
```

## 11. CORS và frontend

CORS mặc định chỉ cho phép same-origin. Server-to-server không chịu ảnh hưởng bởi CORS.
Nếu đối tác cần gọi trực tiếp từ browser, origin phải được thêm vào
`CORS_ALLOWED_ORIGINS`.

Không khuyến nghị gửi `API_KEY` xuống frontend vì người dùng có thể đọc khóa trong
Developer Tools. Hãy đặt backend/BFF của đối tác ở giữa.

## 12. Checklist production

- Dùng endpoint `/api/partner/v1/*`, không phụ thuộc endpoint frontend public.
- Lưu API key trong secret manager hoặc environment variable.
- Đặt timeout extract tối thiểu 60 giây.
- Dùng `source_url` để ánh xạ response batch.
- Giới hạn download đồng thời ở mức 4–8.
- Hỗ trợ HTTP `206`, `429`, `502`, `503` và `Retry-After`.
- Extract lại khi token hết hạn; không coi `download_url` là URL vĩnh viễn.
- Không log toàn bộ query string của `download_url` vì query chứa bearer token.
- Theo dõi `failed` trong batch ngay cả khi `success=true`.
- Kiểm thử URL thật của từng nền tảng trước khi mở traffic production.

Swagger/OpenAPI:

```text
https://dowload.meohd.io.vn/docs
https://dowload.meohd.io.vn/openapi.json
```
