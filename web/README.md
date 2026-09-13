# ⚡ VideoNhanh (VeloxVideo) Web - Next.js + Tailwind CSS + shadcn/ui

Dự án frontend hiện đại bám sát thiết kế **VeloxVideo (Acoustic Minimal)** từ Stitch, chạy song song cùng backend [video_downloader_service](../video_downloader_service).

## 🚀 Công Nghệ Sử Dụng

- **Next.js 16 (App Router)** với TypeScript
- **Tailwind CSS v4** với Design Tokens Acoustic Minimal
- **shadcn/ui** (Radix UI primitives: Button, Input, Badge, Card, Tabs, Accordion, Sonner)
- **Lucide React** Icons
- Quản lý gói bằng **pnpm**

---

## 🛠️ Hướng Dẫn Khởi Chạy

### 1. Cài đặt dependencies (nếu clone mới)
```bash
pnpm install
```

### 2. Khởi chạy môi trường phát triển (Dev)
```bash
pnpm dev
```
Ứng dụng sẽ chạy tại địa chỉ: [http://localhost:3000](http://localhost:3000)

### 3. Kết nối với Backend FastAPI
Khởi chạy song song backend FastAPI tại thư mục `video_downloader_service`:
```bash
# Ở thư mục video_downloader_service
uvicorn main:app --reload --port 8001
```
Cấu hình URL kết nối trong file `.env.local`:
```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8001
BACKEND_API_URL=http://localhost:8001
```

*(Lưu ý: Nếu backend chưa bật, ứng dụng tự động hiển thị dữ liệu preview demo trực quan để kiểm thử giao diện).*

### 4. Build sản phẩm (Production)
```bash
pnpm build
pnpm start
```

---

## 🌟 Tính Năng Đã Triển Khai

1. **Header / Navbar**: Logo thương hiệu tia sét, liên kết nhanh các nền tảng (TikTok, Facebook, YouTube, Instagram), nút tải ứng dụng.
2. **Hero & Downloader Input**:
   - Announcement pill badge v2.4
   - Ô nhập link kèm nút **Dán link** (tự động đọc clipboard) và nút **Tải Ngay**
   - Tự động nhận diện nền tảng theo URL
   - Nút chuyển đổi định dạng: `MP4 HD/4K`, `MP3 320kbps`, `Tách nhạc`
   - Chỉ báo thời gian phản hồi máy chủ
3. **Interactive Video Result Card**:
   - Preview thumbnail video, huy hiệu 1080p, thời lượng video
   - Tên video, kênh tác giả, lượt xem, nhãn nền tảng
   - Nút chia sẻ liên kết và nút xem link gốc
   - Danh sách tùy chọn tải xuống: **1080p Full HD** (không logo), **2160p 4K UHD** (sắc nét nhất), **Âm Thanh Hi-Res 320kbps** (MP3 lossless), **720p HD**
4. **Trust Strip**: Huy hiệu tin dùng từ các nhà sáng tạo nội dung.
5. **Features Grid**: Bóc tách thông minh, xóa sạch watermark, trích xuất âm thanh, CDN đa điểm.
6. **Platforms Grid**: Hỗ trợ TikTok, Facebook, YouTube, Instagram, X/Twitter, Threads, CapCut, v.v.
7. **3-Step Workflow**: Hướng dẫn 3 bước sao chép liên kết, dán link và lưu về máy.
8. **FAQs Accordion**: Trả lời các thắc mắc thường gặp bằng Radix Accordion.
9. **Footer & Bottom CTA**: Điều hướng chân trang và form đăng ký nhận bản tin.
