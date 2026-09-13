"use client";

import React, { useState } from "react";
import {
  Zap,
  Link as LinkIcon,
  ClipboardPaste,
  ArrowRight,
  Video,
  Music,
  Activity,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { detectPlatform } from "@/lib/api-client";
import { toast } from "sonner";

export type FormatFilterType = "all" | "video" | "audio";

interface HeroDownloaderProps {
  onExtract: (url: string) => Promise<void>;
  isLoading: boolean;
  activeFilter: FormatFilterType;
  onFilterChange: (filter: FormatFilterType) => void;
}

export function HeroDownloader({
  onExtract,
  isLoading,
  activeFilter,
  onFilterChange,
}: HeroDownloaderProps) {
  const [url, setUrl] = useState("");

  const detected = detectPlatform(url);

  const handlePaste = async () => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        const text = await navigator.clipboard.readText();
        if (text) {
          setUrl(text.trim());
          toast.success("Đã dán liên kết từ bộ nhớ tạm");
          return;
        }
      }
    } catch {
      toast.info("Vui lòng cấp quyền truy cập clipboard hoặc dán thủ công (Ctrl+V)");
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim()) {
      toast.error("Vui lòng nhập đường link video cần tải");
      return;
    }
    onExtract(url.trim());
  };

  return (
    <section className="w-full max-w-[1140px] mx-auto px-6 pt-16 pb-12 flex flex-col items-center text-center">
      {/* Announcement Pill Badge */}
      <a
        href="#downloader"
        className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full bg-white border border-neutral-200 text-neutral-800 text-[12px] font-medium mb-8 shadow-[0_1px_2px_rgba(0,0,0,0.04)] hover:border-neutral-300 transition-colors"
      >
        <span className="px-1.5 py-0.5 rounded-full bg-black text-white text-[10px] font-semibold tracking-wider uppercase">
          MỚI
        </span>
        <span className="text-neutral-600">
          VideoNhanh v2.4 ra mắt: Hỗ trợ 4K &amp; âm thanh 320kbps
        </span>
        <ArrowRight className="w-3.5 h-3.5 text-neutral-400" />
      </a>

      {/* Bold Minimal Headline */}
      <h1 className="text-4xl sm:text-6xl md:text-[68px] font-semibold tracking-[-0.04em] text-[#09090b] leading-[1.08] max-w-4xl mb-6">
        Tải Video Đa Nền Tảng<br className="hidden sm:inline" /> Không Watermark Trong 3 Giây
      </h1>

      {/* Subtitle */}
      <p className="text-[16px] sm:text-[17px] text-[#71717a] max-w-2xl mb-9 leading-relaxed font-normal">
        Hỗ trợ tải video chất lượng gốc 4K, Full HD từ TikTok, Facebook Reels, YouTube, Instagram và hơn 50+ nền tảng khác. Hoàn toàn miễn phí và tốc độ cao.
      </p>

      {/* Dual Action Buttons */}
      <div className="flex flex-wrap items-center justify-center gap-3 mb-12">
        <Button
          variant="pill"
          size="lg"
          className="text-[13px] font-medium px-6 h-11"
          asChild
        >
          <a href="#downloader">Bắt Đầu Tải Ngay</a>
        </Button>
        <Button
          variant="pill-outline"
          size="lg"
          className="text-[13px] font-medium px-6 h-11"
          asChild
        >
          <a href="#tinh-nang">Khám Phá Tính Năng</a>
        </Button>
      </div>

      {/* Core URL Input Floating Card */}
      <div
        id="downloader"
        className="w-full max-w-3xl bg-white rounded-2xl p-3 shadow-[0_4px_24px_rgba(0,0,0,0.06)] border border-neutral-200/80 transition-all duration-300"
      >
        <form onSubmit={handleSubmit} className="flex flex-col gap-2.5">
          <div className="flex flex-col sm:flex-row items-stretch gap-2 bg-[#f9f9f9] rounded-xl p-1.5 border border-neutral-200/60 focus-within:border-neutral-400 focus-within:ring-1 focus-within:ring-neutral-400/20 transition-all">
            <div className="flex items-center pl-3 text-neutral-400">
              <LinkIcon className="w-5 h-5 text-neutral-500" />
            </div>

            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="Dán link video TikTok, Facebook, YouTube, Instagram..."
              className="w-full bg-transparent font-mono text-[13px] text-neutral-900 placeholder:text-neutral-400 focus:outline-none py-2.5 px-2.5"
              required
            />

            <button
              type="button"
              onClick={handlePaste}
              className="hidden sm:inline-flex items-center gap-1.5 text-[12px] font-medium text-neutral-700 bg-white border border-neutral-200 px-3 py-1.5 rounded-lg hover:bg-neutral-50 transition-colors cursor-pointer shrink-0 shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
            >
              <ClipboardPaste className="w-3.5 h-3.5 text-neutral-500" />
              <span>Dán link</span>
            </button>

            <Button
              type="submit"
              disabled={isLoading}
              className="inline-flex items-center justify-center gap-1.5 bg-black text-white font-medium text-[13px] px-6 py-2.5 rounded-xl hover:bg-neutral-800 active:scale-[0.98] transition-all cursor-pointer shrink-0 shadow-sm h-auto"
            >
              {isLoading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Đang xử lý...</span>
                </>
              ) : (
                <>
                  <Zap className="w-4 h-4 fill-white" />
                  <span>Tải Ngay</span>
                </>
              )}
            </Button>
          </div>

          {/* Format Options Strip & Status */}
          <div className="flex flex-wrap items-center justify-between px-3 pt-2 pb-1 gap-2 text-[12px] text-neutral-500">
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-neutral-400 mr-1">Bộ lọc:</span>
              <button
                type="button"
                onClick={() => onFilterChange("all")}
                className={`px-3 py-1 rounded-full text-[11px] font-medium flex items-center gap-1 transition-all cursor-pointer ${
                  activeFilter === "all"
                    ? "bg-black text-white shadow-sm"
                    : "bg-[#f3f3f4] text-neutral-700 hover:bg-neutral-200/80"
                }`}
              >
                Tất cả định dạng
              </button>

              <button
                type="button"
                onClick={() => onFilterChange("video")}
                className={`px-3 py-1 rounded-full text-[11px] font-medium flex items-center gap-1 transition-all cursor-pointer ${
                  activeFilter === "video"
                    ? "bg-black text-white shadow-sm"
                    : "bg-[#f3f3f4] text-neutral-700 hover:bg-neutral-200/80"
                }`}
              >
                <Video className="w-3 h-3" /> Chỉ Video (MP4)
              </button>

              <button
                type="button"
                onClick={() => onFilterChange("audio")}
                className={`px-3 py-1 rounded-full text-[11px] font-medium flex items-center gap-1 transition-all cursor-pointer ${
                  activeFilter === "audio"
                    ? "bg-black text-white shadow-sm"
                    : "bg-[#f3f3f4] text-neutral-700 hover:bg-neutral-200/80"
                }`}
              >
                <Music className="w-3 h-3" /> Chỉ Âm thanh (MP3)
              </button>
            </div>

            <div className="flex items-center gap-2 text-[11px] text-neutral-500">
              <span className="uppercase font-mono font-medium px-2 py-0.5 rounded bg-neutral-100 text-neutral-700">
                {detected}
              </span>
              <span className="flex items-center gap-1.5 text-neutral-600 font-medium">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
                Hệ thống trực tuyến
              </span>
            </div>
          </div>
        </form>
      </div>
    </section>
  );
}
