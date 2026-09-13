import type { Metadata } from "next";
import { Geist, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "VideoNhanh | Nền Tảng Tải Video Nhanh Không Watermark",
  description:
    "Hỗ trợ tải video chất lượng gốc 4K, Full HD từ TikTok, Facebook Reels, YouTube, Instagram và hơn 50+ nền tảng khác. Hoàn toàn miễn phí và tốc độ cao.",
  keywords: [
    "tải video tiktok",
    "download tiktok no watermark",
    "tải video facebook",
    "tải video youtube 4k",
    "video downloader",
    "videonhanh",
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="vi"
      className={`${geistSans.variable} ${jetbrainsMono.variable} scroll-smooth`}
    >
      <body className="min-h-screen bg-[#f9f9f9] text-[#09090b] font-sans antialiased">
        {children}
      </body>
    </html>
  );
}
