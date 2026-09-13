"use client";

import React from "react";
import Link from "next/link";
import { Zap, Download } from "lucide-react";
import { Button } from "@/components/ui/button";

export function Header() {
  return (
    <header className="fixed top-0 left-0 right-0 w-full z-50 bg-[#f9f9f9]/85 backdrop-blur-md border-b border-black/[0.06]">
      <div className="h-16 max-w-[1140px] mx-auto px-6 flex items-center justify-between gap-6">
        <Link href="/" className="flex items-center gap-2.5 group">
          <div className="w-8 h-8 rounded-full bg-black flex items-center justify-center text-white shadow-sm transition-transform group-hover:scale-105">
            <Zap className="w-4 h-4 fill-white" />
          </div>
          <span className="font-semibold text-[17px] tracking-tight text-black">
            VideoNhanh
          </span>
        </Link>

        <nav className="hidden md:flex items-center gap-7">
          <a
            href="#downloader"
            className="text-[13px] font-medium text-neutral-600 hover:text-black transition-colors"
          >
            TikTok
          </a>
          <a
            href="#downloader"
            className="text-[13px] font-medium text-neutral-600 hover:text-black transition-colors"
          >
            Facebook
          </a>
          <a
            href="#downloader"
            className="text-[13px] font-medium text-neutral-600 hover:text-black transition-colors"
          >
            YouTube 4K
          </a>
          <a
            href="#downloader"
            className="text-[13px] font-medium text-neutral-600 hover:text-black transition-colors"
          >
            Instagram
          </a>
          <a
            href="#downloader"
            className="text-[13px] font-medium text-neutral-600 hover:text-black transition-colors"
          >
            Công cụ MP3
          </a>
          <a
            href="#tinh-nang"
            className="text-[13px] font-medium text-neutral-600 hover:text-black transition-colors"
          >
            Tính Năng
          </a>
        </nav>

        <div className="flex items-center gap-3">
          <Button
            variant="pill"
            size="sm"
            className="text-[13px] font-medium h-8 px-4"
            asChild
          >
            <a href="#downloader" className="flex items-center gap-1.5">
              <Download className="w-3.5 h-3.5" />
              <span>Tải Ứng Dụng</span>
            </a>
          </Button>
        </div>
      </div>
    </header>
  );
}
