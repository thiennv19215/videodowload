"use client";

import React from "react";
import Link from "next/link";
import { Zap, ShieldCheck } from "lucide-react";

export function Footer() {
  return (
    <footer className="w-full border-t border-neutral-200/80 bg-[#f9f9f9] pt-10 pb-8 mt-auto">
      <div className="max-w-[1140px] mx-auto px-4 sm:px-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-8 mb-10 text-neutral-600 text-xs sm:text-[13px]">
          {/* Brand & Mission */}
          <div className="space-y-3 sm:col-span-2 md:col-span-1">
            <div className="flex items-center gap-2">
              <div className="w-6 h-6 rounded-full bg-black flex items-center justify-center text-white shrink-0 shadow-sm">
                <Zap className="w-3.5 h-3.5 fill-white" />
              </div>
              <span className="font-semibold text-neutral-900 text-sm tracking-tight">
                VideoNhanh
              </span>
            </div>
            <p className="text-neutral-500 leading-relaxed text-xs">
              Công cụ hỗ trợ bóc tách và sao lưu video chất lượng cao từ các nền tảng mạng xã hội. Nhanh chóng, an toàn và hoàn toàn miễn phí.
            </p>
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-neutral-200/60 text-neutral-700 text-[11px] font-medium">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span>Kiến trúc Zero-Storage an toàn</span>
            </div>
          </div>

          {/* Platforms */}
          <div>
            <h4 className="font-semibold text-neutral-900 mb-3 text-xs uppercase tracking-wider">
              Nền tảng hỗ trợ
            </h4>
            <ul className="space-y-2 text-neutral-500">
              <li>
                <span className="hover:text-black transition-colors cursor-pointer">
                  Tải video TikTok không logo
                </span>
              </li>
              <li>
                <span className="hover:text-black transition-colors cursor-pointer">
                  Tải video Douyin HD
                </span>
              </li>
              <li>
                <span className="hover:text-black transition-colors cursor-pointer">
                  Tải Facebook Reels & Watch
                </span>
              </li>
              <li>
                <span className="hover:text-black transition-colors cursor-pointer">
                  Tách âm thanh MP3 320kbps
                </span>
              </li>
            </ul>
          </div>

          {/* Legal / Policy (Google AdSense compliance) */}
          <div>
            <h4 className="font-semibold text-neutral-900 mb-3 text-xs uppercase tracking-wider">
              Pháp lý & Chính sách
            </h4>
            <ul className="space-y-2 text-neutral-500">
              <li>
                <Link href="/terms" className="hover:text-black transition-colors">
                  Điều khoản dịch vụ (Terms)
                </Link>
              </li>
              <li>
                <Link href="/privacy" className="hover:text-black transition-colors">
                  Chính sách bảo mật (Privacy)
                </Link>
              </li>
              <li>
                <Link href="/terms" className="hover:text-black transition-colors">
                  Tuyên bố bản quyền (DMCA)
                </Link>
              </li>
              <li>
                <Link href="/terms" className="hover:text-black transition-colors">
                  Chính sách hợp lý (Fair Use)
                </Link>
              </li>
            </ul>
          </div>

          {/* Contact & Support */}
          <div>
            <h4 className="font-semibold text-neutral-900 mb-3 text-xs uppercase tracking-wider">
              Liên hệ & Trợ giúp
            </h4>
            <ul className="space-y-2 text-neutral-500">
              <li>
                <span className="hover:text-black transition-colors cursor-pointer">
                  Hướng dẫn sử dụng
                </span>
              </li>
              <li>
                <span className="hover:text-black transition-colors cursor-pointer">
                  Báo cáo nội dung vi phạm
                </span>
              </li>
              <li>
                <span className="hover:text-black transition-colors cursor-pointer">
                  API cho nhà phát triển
                </span>
              </li>
              <li className="pt-1">
                <span className="text-neutral-400 text-[11px] block">Email hỗ trợ:</span>
                <span className="font-mono text-neutral-700 text-xs">contact@videonhanh.com</span>
              </li>
            </ul>
          </div>
        </div>

        {/* Bottom bar */}
        <div className="border-t border-neutral-200/80 pt-6 flex flex-col sm:flex-row items-center justify-between gap-3 text-center sm:text-left text-[12px] text-neutral-400">
          <div>
            © 2026 VideoNhanh (VeloxVideo). All rights reserved.
          </div>
          <div>
            Dịch vụ bóc tách luồng trực tuyến • Không lưu trữ tệp trên máy chủ
          </div>
        </div>
      </div>
    </footer>
  );
}
