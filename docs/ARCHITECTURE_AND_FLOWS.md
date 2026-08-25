# 🏗️ Kiến Trúc Hệ Thống & Các Luồng Hoạt Động (Architecture & Operational Flows)

Tài liệu kỹ thuật chi tiết về kiến trúc hệ thống, nguyên lý hoạt động, sơ đồ tuần tự và cơ chế bảo mật của **Video Downloader Service**.

---

## 1. Tổng Quan Kiến Trúc (High-Level Architecture)

Hệ thống được thiết kế theo kiến trúc **Stateless Microservice**, hoạt động như một cầu nối trung gian hiệu năng cao giữa ứng dụng của bạn (Web, App, Bot Telegram, Reup Tools) và các nền tảng mạng xã hội (TikTok, YouTube, Facebook, Douyin, Instagram...).

```mermaid
graph TB
    subgraph Clients["Phía Ứng Dụng Gọi Đến (Clients)"]
        WebApp["🌐 Web App / Frontend"]
        Bot["🤖 Telegram / Zalo Bot"]
        Worker["⚙️ Background Worker / Auto Reup"]
        ThirdParty["🔌 External API Clients"]
    end

    subgraph Gateway["Cổng Kết Nối & Bảo Mật (Gateway Layer)"]
        CF["☁️ Cloudflare Tunnel / Reverse Proxy"]
        RateLimit["🛡️ Rate Limiter (Token Bucket / Redis)"]
        SSRFGuard["🔒 SSRF & DNS Safety Validator"]
    end

    subgraph CoreService["Video Downloader Core (FastAPI App)"]
        Router["🧭 API Router (/v1/*, /api/*)"]
        
        subgraph ChannelEngine["Channel & Profile Scanner Engine"]
            UARotator["🎲 Mobile User-Agent Rotation Pool"]
            ChannelExtractor["📑 Flat Playlist Extractor"]
        end

        subgraph ExtractEngine["Single Video Extraction Engine (Multi-Tier)"]
            Registry["LinkProviderRegistry"]
            Tier1["Tier 1: TikWM Provider"]
            Tier2["Tier 2: SSSTik Provider"]
            Tier3["Tier 3: yt-dlp Extractor"]
        end

        subgraph StreamEngine["Secure Stream & Delivery Proxy"]
            TokenStore["⏱️ Expiring Token Store (TTL RAM/Redis)"]
            ProxyStreamer["⚡ HTTP Chunk & Byte-Range Streamer"]
        end
    end

    subgraph UpstreamPlatforms["Các Nền Tảng Mạng Xã Hội (Upstream Platforms)"]
        TikTok["🎵 TikTok Official Servers"]
        YouTube["▶️ YouTube Servers"]
        Facebook["👥 Facebook / Meta CDN"]
        Douyin["🇨🇳 Douyin / ByteDance CDN"]
    end

    Clients --> CF --> RateLimit --> SSRFGuard --> Router
    Router --> ChannelEngine
    Router --> ExtractEngine
    Router --> StreamEngine

    ChannelEngine -->|Mobile Header Rotation| TikTok
    ChannelEngine -->|Desktop Header| YouTube
    ExtractEngine -->|Tier 1 / Tier 2 / Tier 3| TikTok
    ExtractEngine --> YouTube
    ExtractEngine --> Facebook
    StreamEngine -->|Stream Chunks| Clients
```

---

## 2. Chi Tiết Các Luồng Hoạt Động (Detailed Operational Flows)

### 📌 Luồng 1: Quét Kênh / Profile Lấy Video Mới (`POST /api/channel`)

Luồng này phục vụ việc **kiểm tra kênh, phát hiện video mới đăng, trích xuất toàn bộ caption gốc, hashtags, tên kênh và số liệu tương tác**.

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Ứng dụng Phía Bạn (Client)
    participant API as Video Downloader API
    participant Rotator as User-Agent Pool
    participant YTDLP as yt-dlp Engine
    participant Target as Máy Chủ Mạng Xã Hội (TikTok / YouTube)

    Caller->>API: POST /api/channel { url, limit }
    API->>API: Xác thực URL an toàn (Chống SSRF / IP nội bộ)
    
    alt Nền tảng là TikTok
        API->>Rotator: Lấy ngẫu nhiên 1 Mobile User-Agent (iOS 18/17, Galaxy S24...)
        Rotator-->>API: Trả về Mobile Headers
        API->>YTDLP: Khởi tạo cào playlist với Mobile Headers
    else Nền tảng là YouTube / Facebook
        API->>YTDLP: Khởi tạo cào playlist với Desktop Headers chuẩn
    end

    YTDLP->>Target: Gửi request lấy feed kênh (flat-playlist)
    Target-->>YTDLP: Trả về JSON / Webpage cấu trúc
    YTDLP-->>API: Trả về danh sách entries thô

    API->>API: Chuẩn hóa & Làm giàu dữ liệu (Enrich Metadata):<br/>- Tách Full Caption gốc<br/>- Parse mảng Hashtags (#vtv24, #news...)<br/>- Trích xuất Channel Name, Username, Avatar<br/>- Parse Views, Likes, Comments, Published_at (ISO)
    API-->>Caller: Trả về JSON chuẩn HTTP 200 OK
```

---

### 📌 Luồng 2: Bóc Tách Video Đơn Không Logo (`POST /api/extract` & `/v1/{platform}/download`)

Luồng này áp dụng mô hình **3 Tầng Dự Phòng Tự Động (Multi-Tier Fallback)** để đảm bảo tỷ lệ tải thành công tối đa.

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Ứng dụng Phía Bạn (Client)
    participant API as Video Downloader API
    participant Registry as LinkProviderRegistry
    participant TikWM as Tầng 1: TikWM
    participant SSSTik as Tầng 2: SSSTik
    participant YTDLP as Tầng 3: yt-dlp
    participant TokenStore as Token Store (TTL 15m)

    Caller->>API: POST /v1/tiktok/download { url }
    API->>Registry: Yêu cầu bóc link video

    rect rgb(240, 248, 255)
        note right of Registry: Tầng 1: Thử nghiệm bóc siêu nhanh qua TikWM
        Registry->>TikWM: POST /api/ { url }
        alt TikWM thành công
            TikWM-->>Registry: Trả về CDN direct link No-watermark
        else TikWM lỗi / timeout
            note right of Registry: Tầng 2: Tự động fallback sang SSSTik
            Registry->>SSSTik: POST /abc { url }
            alt SSSTik thành công
                SSSTik-->>Registry: Trả về CDN direct link No-watermark
            else SSSTik lỗi
                note right of Registry: Tầng 3: Tự động fallback sang yt-dlp gốc
                Registry->>YTDLP: Chạy yt-dlp engine trích xuất định dạng gốc
                YTDLP-->>Registry: Trả về luồng media gốc
            end
        end
    end

    Registry-->>API: Dữ liệu video hoàn chỉnh
    API->>TokenStore: Cấp phát Token ký danh (Kèm CDN link gốc, TTL 15 phút)
    TokenStore-->>API: Token ID
    API-->>Caller: HTTP 200 OK { metadata, download_url: ".../api/stream?t=TOKEN" }
```

---

### 📌 Luồng 3: Tải & Stream Video Qua Proxy Bảo Vệ (`GET /api/stream`)

Bảo vệ URL CDN gốc không bị lộ ra ngoài, hỗ trợ **tua video (Byte-Range requests)** và chống treo socket.

```mermaid
sequenceDiagram
    autonumber
    actor User as Trình Duyệt / Media Player
    participant Proxy as Stream Proxy (/api/stream)
    participant TokenStore as Token Store
    participant CDN as CDN Gốc (TikTok/YouTube/FB)

    User->>Proxy: GET /api/stream?t=TOKEN (Header: Range: bytes=0-1048575)
    Proxy->>TokenStore: Xác thực Token hợp lệ & Kiểm tra số lượt tải
    alt Token hợp lệ & còn hạn
        TokenStore-->>Proxy: Trả về URL CDN gốc & Headers gốc
        Proxy->>CDN: Mở kết nối Range Request tới CDN gốc
        CDN-->>Proxy: HTTP 206 Partial Content (Truyền Chunks nhị phân)
        Proxy-->>User: HTTP 206 Stream trực tiếp về Client (Chunked transfer)
    else Token hết hạn hoặc vượt quá giới hạn lượt tải
        TokenStore-->>Proxy: Lỗi Token
        Proxy-->>User: HTTP 400 Bad Request (Token không tồn tại hoặc hết hạn)
    end
```

---

### 📌 Luồng 4: Tải Hàng Loạt Đa Luồng (`POST /v1/batch`)

Xử lý cào cùng lúc tối đa **50 video** với cơ chế `ThreadPoolExecutor` song song mà không nghẽn tài nguyên.

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Ứng dụng Phía Bạn (Client)
    participant API as Batch Endpoint (/v1/batch)
    participant Pool as ThreadPoolExecutor (Workers)
    participant Extractor as Extraction Core

    Caller->>API: POST /v1/batch { urls: [url1, url2, ... urlN], max_workers: 5 }
    API->>API: Lọc trùng lặp & Validate toàn bộ danh sách URLs
    API->>Pool: Phân phối danh sách URLs vào hàng đợi worker
    
    par Worker 1 xử lý URL 1
        Pool->>Extractor: Bóc tách Video 1
        Extractor-->>Pool: Kết quả Video 1
    and Worker 2 xử lý URL 2
        Pool->>Extractor: Bóc tách Video 2
        Extractor-->>Pool: Kết quả Video 2
    and Worker N xử lý URL N
        Pool->>Extractor: Bóc tách Video N
        Extractor-->>Pool: Kết quả Video N
    end

    Pool-->>API: Thu thập tổng hợp (Thành công & Thất bại)
    API-->>Caller: HTTP 200 OK { total_downloaded, downloaded: [...], failed: [...] }
```

---

## 3. Các Cơ Chế Bảo Mật & Phòng Thủ Chống Chặn

### 🛡️ 1. Cơ Chế Xoay Vòng Vân Tay Di Động (Mobile User-Agent Rotation Pool)
* **Vấn đề**: Các máy chủ đám mây (AWS, DigitalOcean, Hetzner) thường bị TikTok nhận diện là Datacenter và chặn khi sử dụng định danh Desktop.
* **Giải pháp**: Module `core/user_agents.py` duy trì danh sách hơn 15 định danh di động hiện đại (iOS 18/17 Safari, Samsung Galaxy S24, Google Pixel 8). Mỗi request quét kênh tự động chọn ngẫu nhiên 1 mẫu thiết bị khác nhau, giúp request trông như một người dùng lướt điện thoại thông thường.

### 🔒 2. Bảo Vệ An Toàn SSRF (Server-Side Request Forgery)
* Toàn bộ URL đầu vào đều đi qua bộ lọc `validate_public_http_url`:
  * Bắt buộc giao thức `http` hoặc `https`.
  * Phân giải DNS thực tế trước khi gửi request.
  * Chặn tuyệt đối toàn bộ dải IP riêng tư / nội bộ: `127.0.0.1`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.169.254` (AWS metadata).

### ⚡ 3. Quản Lý Tài Nguyên & Giới Hạn Tải (Rate Limiter & Stream Slots)
* **In-memory / Redis Rate Limiter**: Giới hạn số lượng request trên từng IP/Client ID để chống tấn công DDoS.
* **Stream Bounded Semaphore**: Giới hạn số lượng luồng stream video trực tiếp đồng thời (`MAX_CONCURRENT_STREAMS=30`), tự động giải phóng slot khi client ngắt kết nối.
* **Deadline & Rate Grace**: Tự động ngắt các kết nối stream bị treo hoặc quá hạn (`MAX_STREAM_DURATION_SECONDS=900`).

---

## 4. Bảng Tra Cứu Các Endpoint Chính

| Endpoint | Method | Chức năng chính | Output tiêu biểu |
| :--- | :---: | :--- | :--- |
| **`/api/channel`** | `POST` | Quét kênh/Profile lấy N video mới nhất | Danh sách video kèm Full Caption, Hashtags, Tên kênh, Stats |
| **`/v1/{platform}/download`** | `POST` | Bóc tách video No-watermark theo nền tảng | Link stream ký danh + Metadata + Full Formats |
| **`/v1/batch`** | `POST` | Bóc tách hàng loạt đa luồng (tối đa 50 video) | Mảng kết quả các video đã bóc tách thành công |
| **`/api/stream`** | `GET` | Stream / Tải file video trực tiếp qua proxy | Binary stream nhị phân (hỗ trợ HTTP 206 Range) |
| **`/health`** | `GET` | Kiểm tra tình trạng sức khỏe hệ thống | Status `healthy`, bộ đếm cache, trạng thái providers |
