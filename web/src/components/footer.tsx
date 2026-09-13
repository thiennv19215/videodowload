"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

export function Footer() {
  const [email, setEmail] = useState("");

  const handleSubscribe = (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !email.includes("@")) {
      toast.error("Vui lòng nhập địa chỉ email hợp lệ");
      return;
    }
    toast.success("Cảm ơn bạn đã đăng ký nhận tin cập nhật!");
    setEmail("");
  };

  return (
    <footer className="w-full border-t border-neutral-200/80 bg-[#f9f9f9] pt-14 pb-12">
      <div className="max-w-[1140px] mx-auto px-6">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-10 mb-12">
          {/* Brand & Newsletter in Footer */}
          <div className="lg:col-span-2 flex flex-col gap-4 pr-6">
            <Link href="/" className="flex items-center gap-2">
              <div className="w-6 h-6 rounded-full bg-black flex items-center justify-center text-white text-xs">
                <Zap className="w-3.5 h-3.5 fill-white" />
              </div>
              <span className="font-semibold text-[16px] text-black">VideoNhanh</span>
            </Link>

            <p className="text-[13px] text-neutral-500 leading-relaxed max-w-sm">
              Giải pháp trích xuất và tải video trực tuyến chất lượng cao từ đa nền tảng mạng xã hội. Không lưu trữ bản ghi, an toàn tuyệt đối.
            </p>

            <div className="mt-2">
              <span className="text-[12px] font-medium text-neutral-800 block mb-2">
                Đăng ký nhận cập nhật
              </span>
              <form onSubmit={handleSubscribe} className="flex items-center max-w-xs bg-white rounded-lg border border-neutral-200 p-1">
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="Địa chỉ email của bạn..."
                  className="w-full bg-transparent text-[12px] px-2.5 text-neutral-800 placeholder:text-neutral-400 focus:outline-none"
                />
                <Button
                  type="submit"
                  size="sm"
                  className="px-3 py-1.5 h-auto text-[11px] font-medium rounded-md"
                >
                  Gửi
                </Button>
              </form>
            </div>
          </div>

          {/* Links 1 */}
          <div className="flex flex-col gap-2.5">
            <span className="text-[12px] font-semibold text-neutral-900 mb-1">Tính Năng</span>
            <ul className="flex flex-col gap-2 text-[13px] text-neutral-500">
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  Tách Watermark
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  Tách Âm Thanh MP3
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  Tải Danh Sách Phát
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  Tốc Độ Đa Luồng
                </a>
              </li>
            </ul>
          </div>

          {/* Platform Links */}
          <div className="flex flex-col gap-2.5">
            <span className="text-[12px] font-semibold text-neutral-900 mb-1">Nền Tảng</span>
            <ul className="flex flex-col gap-2 text-[13px] text-neutral-500">
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  TikTok Downloader
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  Facebook Reels
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  YouTube 4K AV1
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#downloader">
                  Instagram Story
                </a>
              </li>
            </ul>
          </div>

          {/* Legal Links */}
          <div className="flex flex-col gap-2.5">
            <span className="text-[12px] font-semibold text-neutral-900 mb-1">Pháp Lý</span>
            <ul className="flex flex-col gap-2 text-[13px] text-neutral-500">
              <li>
                <a className="hover:text-black transition-colors" href="#">
                  Chính Sách Bảo Mật
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#">
                  Điều Khoản Dịch Vụ
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#">
                  Báo Cáo DMCA
                </a>
              </li>
              <li>
                <a className="hover:text-black transition-colors" href="#">
                  Liên Hệ Kỹ Thuật
                </a>
              </li>
            </ul>
          </div>
        </div>

        {/* Bottom Bar */}
        <div className="pt-8 border-t border-neutral-200/60 flex flex-col sm:flex-row items-center justify-between gap-4 text-[12px] text-neutral-400">
          <p>© 2026 VideoNhanh Engine. Tất cả các quyền được bảo lưu.</p>
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
              Velox Engine v2.4 Online
            </span>
            <span>•</span>
            <span>Tokyo / Singapore Clusters</span>
          </div>
        </div>
      </div>
    </footer>
  );
}
