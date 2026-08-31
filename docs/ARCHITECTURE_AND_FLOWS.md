# Kiến trúc và luồng hoạt động

Tài liệu này mô tả cấu trúc đang được triển khai trong `main.py` và thư mục `core/`.

## 1. Các thành phần chính

```mermaid
flowchart TB
    Client[Web / Bot / Backend]
    Proxy[Cloudflare Tunnel hoặc reverse proxy]

    subgraph App[FastAPI - main.py]
        Middleware[CORS / access log / rate limit]
        PublicRoutes[Public routes: /api/*]
        BackendRoutes[Authenticated routes: /v1/*]
        TelegramRoute[/v1/telegram/webhook]
    end

    subgraph Core[Core service]
        Coordinator[ExtractCoordinator<br/>TTL cache + singleflight + semaphore]
        Registry[ProviderRegistry]
        Normalizer[Chuẩn hóa metadata và formats]
        TokenStore[Delivery token store trong RAM]
        Streamer[Stream proxy + Range]
    end

    subgraph Providers[Providers]
        TikTok[TikTokProvider / SSSTik]
        Douyin[DouyinProvider]
        Facebook[FacebookProvider / yt-dlp]
        YouTube[YouTubeProvider / yt-dlp]
        Generic[GenericProvider / yt-dlp]
    end

    SQLite[(SQLite API keys<br/>tùy chọn)]
    Upstream[Website / CDN upstream]

    Client --> Proxy --> Middleware
    Middleware --> PublicRoutes
    Middleware --> BackendRoutes
    Middleware --> TelegramRoute
    BackendRoutes --> SQLite
    PublicRoutes --> Coordinator
    BackendRoutes --> Coordinator
    Coordinator --> Registry
    Registry --> TikTok
    Registry --> Douyin
    Registry --> Facebook
    Registry --> YouTube
    Registry --> Generic
    TikTok --> Upstream
    Douyin --> Upstream
    Facebook --> Upstream
    YouTube --> Upstream
    Generic --> Upstream
    Registry --> Normalizer --> TokenStore
    Client --> Streamer
    Streamer --> TokenStore
    Streamer <--> Upstream
```

### Trạng thái

- Token giao media, cache extract, singleflight và rate limiter nằm trong RAM của process.
- API key động có thể nằm trong SQLite khi cấu hình `API_KEY_DB_PATH`.
- Service không lưu file video; thư mục `state/` chỉ dùng cho SQLite.
- Production chạy một Uvicorn worker. Không tăng `--workers` nếu chưa chuyển các thành phần RAM sang shared store.

## 2. Route và xác thực

| Nhóm | Route | Xác thực |
| :--- | :--- | :--- |
| Public | `/`, `/health`, `/api/extract`, `/api/channel`, `/api/batch` | Không dùng API key; các route `/api/*` bị rate limit theo IP |
| Backend | `/v1/download`, `/v1/extract`, `/v1/{platform}/download`, `/v1/{platform}/extract`, `/v1/channel`, `/v1/batch`, `/v1/batch-download` | `X-API-Key` hoặc Bearer token |
| Stream | `/api/stream`, `/api/v1/stream`, `/v1/stream` | Delivery token `t`; không dùng API key |
| Telegram | `/v1/telegram/webhook` | `X-Telegram-Bot-Api-Secret-Token` khi bot chạy webhook mode |
| Tương thích | `/api/v1/download`, `/api/v1/extract` | API key |

`/v1/{platform}/*` chỉ nhận `tiktok`, `facebook`, `youtube`, `douyin` hoặc `generic`.
Với bốn platform chuyên biệt, hostname trong URL phải khớp platform trên path; nếu
không, API trả `422 platform_mismatch`. Route `generic` chấp nhận mọi URL HTTP(S) công khai.

## 3. Luồng extract một video

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant API as FastAPI route
    participant Coord as ExtractCoordinator
    participant Registry as ProviderRegistry
    participant Provider as Provider phù hợp
    participant Store as Delivery token store

    Client->>API: POST {url}
    API->>API: Kiểm tra schema, auth/rate limit và URL
    API->>Coord: extract(url)
    Coord->>Coord: Đọc cache hoặc gộp request cùng URL
    Coord->>Registry: extract(url)
    Registry->>Provider: extract metadata và formats
    Provider-->>Registry: Thông tin yt-dlp/provider
    Registry-->>Coord: Kết quả thô
    Coord-->>API: Kết quả đã cache
    API->>Store: Lưu URL media + headers, cấp token TTL
    Store-->>API: Token không chứa URL media
    API-->>Client: ExtractResponse + download_url + formats
```

Trước khi gọi upstream, hostname được phân giải DNS và kiểm tra không trỏ vào
loopback, private network, link-local hoặc hostname nội bộ. Redirect của provider và stream
cũng được kiểm tra lại.

## 4. Thứ tự provider và fallback

`ProviderRegistry` đăng ký theo thứ tự sau:

1. `TikTokProvider`: URL TikTok, gọi SSSTik cho video đơn.
2. `DouyinProvider`: URL Douyin, gọi endpoint chi tiết Douyin.
3. `FacebookProvider`: URL Facebook, dùng yt-dlp.
4. `YouTubeProvider`: URL YouTube, dùng yt-dlp.
5. `GenericProvider`: nhận mọi URL và dùng yt-dlp.

Provider chuyên biệt được thử trước; nếu thất bại, registry tiếp tục sang
`GenericProvider`. `YTDLP_PROXY`, `YTDLP_COOKIES_FILE` và `YOUTUBE_COOKIES_FILE` là các
tùy chọn truy cập upstream; proxy nếu có được cấu hình tĩnh từ môi trường.

## 5. Luồng channel/profile

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant API
    participant Coord as ExtractCoordinator
    participant Registry as ProviderRegistry
    participant Provider

    Client->>API: POST /api/channel hoặc /v1/channel {url, limit}
    API->>Coord: extract channel với cache key riêng
    Coord->>Registry: extract_channel(url, limit)
    Registry->>Provider: Provider chuyên biệt hoặc GenericProvider
    Provider-->>Registry: Flat playlist entries
    Registry-->>API: Metadata kênh và danh sách item
    API-->>Client: source, channel_title, count, items hoặc lỗi có cấu trúc
```

Route public `/api/channel` nhận `limit` 1–30; route backend `/v1/channel` nhận
`limit` 1–1000. Với URL TikTok, User-Agent mobile ngẫu nhiên và các tùy chọn
proxy/cookie dùng chung được áp dụng cho cả provider channel và nhánh yt-dlp
fallback. Nếu extractor không trả video công khai, API trả `404` với mã
`channel_empty`; nếu entries có nhưng không tạo được URL hợp lệ, API trả `502`
với mã `invalid_channel_response`. Không trả HTTP `200` với `items` rỗng cho
hai trường hợp lỗi này.

## 6. Luồng batch

- Request nhận 1–50 URL và `max_workers` từ 1–10.
- URL được xử lý qua cùng extract coordinator, cache và stream-token flow như video đơn.
- `MAX_GLOBAL_BATCH_WORKERS` giới hạn thread pool dùng chung giữa các request batch.
- Response tách `downloaded` và `failed`; lỗi của một URL không làm hủy các URL còn lại.

## 7. Luồng stream proxy

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant API as Stream route
    participant Store as Delivery token store
    participant CDN as Upstream CDN
    participant FFmpeg as FFmpeg (Facebook tách luồng)

    Client->>API: GET /v1/stream?t=TOKEN + Range tùy chọn
    API->>Store: Lấy URL + headers, ghi nhận lượt dùng
    Store-->>API: Media descriptor
    alt Format trực tiếp đã có tiếng
        API->>CDN: GET, chuyển tiếp Range
        CDN-->>API: 200 hoặc 206
        API-->>Client: StreamingResponse + Content-Disposition
    else Facebook có video/audio rời
        API->>CDN: Tải video và audio vào vùng tạm có giới hạn
        API->>FFmpeg: Ghép thành MP4
        FFmpeg-->>API: File có cả hình và tiếng
        API-->>Client: StreamingResponse và xóa file tạm khi đóng
    end
```

Stream proxy có các lớp giới hạn:

- `MAX_DOWNLOAD_MB`: kích thước upstream tối đa.
- `MAX_CONCURRENT_STREAMS` và `STREAM_QUEUE_WAIT_SECONDS`: số stream đồng thời.
- `MAX_STREAM_REQUESTS_PER_TOKEN`: số lần token được dùng, bao gồm request Range/resume.
- `MAX_STREAM_DURATION_SECONDS`, `MIN_STREAM_BYTES_PER_SECOND` và `STREAM_RATE_GRACE_SECONDS`: ngắt stream treo/quá chậm.
- `PUBLIC_BATCH_URLS_PER_MINUTE`, `BACKEND_BATCH_URLS_PER_MINUTE`: quota batch tính theo số URL duy nhất.

Token không tồn tại hoặc hết hạn trả `404`; vượt số lượt dùng trả `429`; media
vượt kích thước trả `413`; hết stream slot trả `503`.

## 8. Triển khai production

`docker-compose.yml` chạy hai service:

- `video-downloader`: FastAPI/Uvicorn, non-root, read-only root filesystem, SQLite mount tại `/app/state`.
- `cloudflared`: Cloudflare Tunnel trỏ tới `video-downloader:8001` trong Docker network.

Các thành phần token, cache và rate limit nằm trong RAM process, vì vậy mọi cấu hình
Uvicorn của service phải chạy đúng một worker cho tới khi chuyển trạng thái sang shared store.

Port host chỉ bind `127.0.0.1:8001`. `deploy_to_vps.py` dùng EC2 Instance Connect để
gửi release và rollback nếu health check thất bại; script deploy không thay đổi Elastic IP của VPS.
