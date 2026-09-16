# Video Downloader API - Tài liệu tích hợp

Contract này khớp với FastAPI app phiên bản `2.0.0` trong `main.py`.

## 1. Base URL và xác thực

- Base URL production: `https://download.meohd.io.vn`
- Swagger UI: `https://download.meohd.io.vn/docs`
- OpenAPI schema: `https://download.meohd.io.vn/openapi.json`
- Request body: `Content-Type: application/json`

Các route backend `/v1/download`, `/v1/extract`, `/v1/{platform}/*`, `/v1/channel`,
`/v1/batch` và `/v1/batch-download` cần một trong hai header:

```http
X-API-Key: <API_KEY>
Authorization: Bearer <API_KEY>
```

Các ngoại lệ:

- `/v1/stream` dùng delivery token `t`, không dùng API key.
- `/v1/telegram/webhook` dùng `X-Telegram-Bot-Api-Secret-Token`.
- `/api/extract`, `/api/channel` và `/api/batch` là route public, bị rate limit theo IP.

Phiên bản hiện tại không có endpoint HTTP quản trị API key. Backend key được
cấu hình bằng `API_KEY`, `BACKEND_API_KEYS_JSON`, `BACKEND_API_KEYS` hoặc có sẵn trong
SQLite tại `API_KEY_DB_PATH`.

## 2. Danh sách endpoint

| Method | Endpoint | Auth | Mô tả |
| :---: | :--- | :---: | :--- |
| `POST` | `/v1/download`, `/v1/extract` | API key | Extract một URL, tự nhận diện platform |
| `POST` | `/v1/{platform}/download`, `/v1/{platform}/extract` | API key | Extract và kiểm tra platform trên path |
| `POST` | `/v1/batch`, `/v1/batch-download` | API key | Extract 1–50 URL |
| `POST` | `/v1/channel` | API key | Liệt kê channel/profile/playlist |
| `GET` | `/v1/stream?t={token}` | Token | Stream media, hỗ trợ Range |
| `POST` | `/api/extract`, `/api/batch`, `/api/channel` | Public | Contract public tương ứng |
| `GET` | `/api/stream?t={token}` | Token | Stream path được trả mặc định trong response |

`platform` trên path chỉ nhận `tiktok`, `facebook`, `youtube`, `douyin`, `generic`.
Batch bị giới hạn theo số URL duy nhất mỗi phút qua `PUBLIC_BATCH_URLS_PER_MINUTE`
hoặc `BACKEND_BATCH_URLS_PER_MINUTE`. `/api/channel` nhận tối đa 30 mục và
`/v1/channel` nhận tối đa 1.000 mục.

## 3. Extract một video

### Request tự nhận diện

```bash
curl -X POST "https://download.meohd.io.vn/v1/extract" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"url":"https://www.youtube.com/watch?v=VIDEO_ID"}'
```

Body của `/v1/extract` và `/v1/download` chỉ có `url`. Field thừa, bao gồm `platform`,
bị Pydantic từ chối với `422`.

### Request theo platform

```bash
curl -X POST "https://download.meohd.io.vn/v1/tiktok/download" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"url":"https://www.tiktok.com/@creator/video/1234567890"}'
```

Nếu URL không khớp platform trên path:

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

### Response `200`

```json
{
  "video_id": "1234567890",
  "webpage_url": "https://www.tiktok.com/@creator/video/1234567890",
  "title": "Tiêu đề video",
  "caption": "Nội dung bài đăng #review",
  "description": "Nội dung bài đăng #review",
  "content": "Nội dung bài đăng #review",
  "hashtags": ["#review"],
  "mentions": [],
  "tags": [],
  "user": {
    "id": "creator-id",
    "username": "creator",
    "display_name": "Creator",
    "avatar_url": "https://cdn.example/avatar.jpg",
    "profile_url": "https://www.tiktok.com/@creator",
    "bio": "",
    "verified": null,
    "followers": null,
    "following": null,
    "total_likes": null
  },
  "thumbnail": "https://cdn.example/cover.jpg",
  "duration": 30,
  "published_at": null,
  "source": "tiktok",
  "platform": "tiktok",
  "provider": "tiktok",
  "author": "Creator",
  "views": null,
  "engagement": {
    "views": null,
    "likes": null,
    "comments": null,
    "shares": null,
    "favorites": null,
    "downloads": null
  },
  "download_url": "https://download.meohd.io.vn/api/stream?t=TOKEN",
  "stream_url": "https://download.meohd.io.vn/api/stream?t=TOKEN",
  "formats": [
    {
      "label": "No watermark",
      "type": "video",
      "ext": "mp4",
      "filesize": null,
      "download_url": "https://download.meohd.io.vn/api/stream?t=TOKEN",
      "stream_url": "https://download.meohd.io.vn/api/stream?t=TOKEN",
      "format_id": "tiktok-1",
      "height": null,
      "has_video": true,
      "has_audio": true
    }
  ]
}
```

`provider` phản ánh provider thực sự thành công (`tiktok`, `douyin`, `facebook`, `youtube`
hoặc `generic`). `source` là extractor key do provider/yt-dlp trả về. Các trường
metadata không có ở upstream sẽ là chuỗi rỗng, mảng rỗng hoặc `null` tùy schema.

## 4. Stream media

Dùng nguyên `download_url` hoặc `stream_url` trong response:

```bash
curl -L "https://download.meohd.io.vn/api/stream?t=TOKEN" -o video.mp4
```

Resume/seek bằng Range:

```bash
curl -L -H "Range: bytes=1048576-" \
  "https://download.meohd.io.vn/api/stream?t=TOKEN" \
  -o video.part
```

Mỗi request Range cũng tính là một lần dùng token. Token hết hạn/không tồn tại trả
`404`; vượt `MAX_STREAM_REQUESTS_PER_TOKEN` trả `429`; upstream quá lớn trả `413`.

## 5. Batch

```bash
curl -X POST "https://download.meohd.io.vn/v1/batch" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{
    "urls": [
      "https://www.tiktok.com/@creator/video/111",
      "https://www.youtube.com/watch?v=222",
      "https://www.facebook.com/reel/333"
    ],
    "max_workers": 3
  }'
```

- `urls`: 1–50 phần tử.
- `max_workers`: 1–10, mặc định 3.
- URL trùng được loại trước khi xử lý.

Response:

```json
{
  "success": true,
  "total_requested": 3,
  "total_downloaded": 2,
  "total_failed": 1,
  "downloaded": [
    {
      "success": true,
      "source_url": "https://www.youtube.com/watch?v=222",
      "video_id": "222"
    }
  ],
  "failed": [
    {
      "url": "https://www.facebook.com/reel/333",
      "error": "Không thể bóc link tải"
    }
  ]
}
```

Mỗi phần tử trong `downloaded` còn chứa đầy đủ các field của response extract.

## 6. Channel/profile/playlist

```bash
curl -X POST "https://download.meohd.io.vn/v1/channel" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"url":"https://www.youtube.com/@CHANNEL/videos","limit":30}'
```

- `limit`: 1–1000, mặc định 30.
- Channel response không cấp token tải cho từng item. Client gọi lại endpoint extract
  với `items[].url` khi cần danh sách format/download URL.
- Nếu kênh không có video công khai, API trả `404` với `detail.code=channel_empty`.
- Nếu extractor trả entries nhưng không tạo được URL video hợp lệ, API trả `502`
  với `detail.code=invalid_channel_response`. Service không dùng HTTP `200` với
  danh sách rỗng để biểu thị hai lỗi trên; các lỗi này luôn được chuẩn hóa thành
  lỗi HTTP có cấu trúc.

```json
{
  "source": "youtube",
  "channel_title": "Channel Name",
  "channel_url": "https://www.youtube.com/@CHANNEL/videos",
  "count": 1,
  "items": [
    {
      "id": "VIDEO_ID",
      "url": "https://www.youtube.com/watch?v=VIDEO_ID",
      "title": "Tiêu đề video",
      "caption": "Tiêu đề video",
      "description": "",
      "hashtags": [],
      "author": "Channel Name",
      "author_username": "channel-handle",
      "channel": "Channel Name",
      "thumbnail": "https://cdn.example/thumbnail.jpg",
      "duration": 60,
      "views": null,
      "likes": null,
      "comments": null,
      "shares": null,
      "published_at": null
    }
  ]
}
```

## 7. Ví dụ client Python

```python
from pathlib import Path

import requests

BASE_URL = "https://download.meohd.io.vn"
API_KEY = "replace-with-backend-api-key"


def download_video(video_url: str, output_path: str) -> None:
    response = requests.post(
        f"{BASE_URL}/v1/extract",
        json={"url": video_url},
        headers={"X-API-Key": API_KEY},
        timeout=30,
    )
    response.raise_for_status()
    media_url = response.json()["download_url"]

    with requests.get(media_url, stream=True, timeout=60) as media:
        media.raise_for_status()
        with Path(output_path).open("wb") as destination:
            for chunk in media.iter_content(chunk_size=512 * 1024):
                if chunk:
                    destination.write(chunk)
```

## 8. Contract lỗi thống nhất

Các lỗi HTTP từ API đều trả cùng cấu trúc `detail`, để client có thể hiển thị thông báo
thân thiện mà không phải đoán theo chuỗi lỗi kỹ thuật:

```json
{
  "detail": {
    "code": "validation_error",
    "message": "Dữ liệu gửi lên chưa hợp lệ",
    "fields": [
      {"field": "url", "message": "Value error, URL phải là HTTP(S)"}
    ],
    "request_id": "req_abc123"
  }
}
```

- `code`: mã ổn định dành cho logic client.
- `message`: thông báo an toàn để hiển thị cho người dùng.
- `fields`: chỉ xuất hiện khi lỗi validation `422`; dùng để hiển thị lỗi theo trường.
- `request_id`: mã truy vết, đồng thời được trả trong header `X-Request-ID`; gửi mã này
  khi cần hỗ trợ chẩn đoán lỗi.
- Lỗi giới hạn tần suất `429` vẫn trả header `Retry-After` (số giây cần chờ).

## 9. Mã lỗi thường gặp

| HTTP | Trường hợp |
| :---: | :--- |
| `400` | Header `Range` sai cú pháp |
| `401` | API key hoặc Telegram webhook secret sai |
| `404` | Delivery token không tồn tại/hết hạn |
| `413` | Media upstream vượt `MAX_DOWNLOAD_MB` |
| `416` | Upstream từ chối khoảng byte được yêu cầu |
| `422` | Schema sai, field thừa, URL sai hoặc `platform_mismatch` |
| `429` | Vượt rate limit hoặc số lượt dùng token |
| `502` | Provider/upstream không extract hoặc stream được |
| `503` | Thiếu cấu hình auth, store lỗi hoặc hết slot/tài nguyên |
