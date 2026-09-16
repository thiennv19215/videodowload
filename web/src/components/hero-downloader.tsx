"use client";

import React, { useState } from "react";
import {
  Zap,
  Link as LinkIcon,
  ClipboardPaste,
  Video,
  Music,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { detectPlatform, isValidHttpUrl } from "@/lib/api-client";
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
  const [inputError, setInputError] = useState("");

  const detected = detectPlatform(url);

  const handlePaste = async () => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        const text = await navigator.clipboard.readText();
        if (text) {
          setUrl(text.trim());
          setInputError("");
          toast.success("Đã dán liên kết từ bộ nhớ tạm");
          return;
        }
        toast.info("Bộ nhớ tạm đang trống. Vui lòng dán link thủ công.");
        return;
      }
      toast.info("Vui lòng cấp quyền truy cập clipboard hoặc dán thủ công (Ctrl+V)");
    } catch {
      toast.info("Vui lòng cấp quyền truy cập clipboard hoặc dán thủ công (Ctrl+V)");
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (isLoading) return;
    const cleanUrl = url.trim();
    if (!cleanUrl) {
      setInputError("Vui lòng nhập đường link video cần tải.");
      toast.error("Vui lòng nhập đường link video cần tải");
      return;
    }
    if (!isValidHttpUrl(cleanUrl)) {
      setInputError("Link phải bắt đầu bằng http:// hoặc https://. Vui lòng kiểm tra lại.");
      toast.error("Đường link chưa đúng định dạng");
      return;
    }
    setInputError("");
    void onExtract(cleanUrl);
  };

  return (
    <section className="w-full max-w-[1140px] mx-auto px-4 sm:px-6 pt-6 sm:pt-14 pb-6 sm:pb-10 flex flex-col items-center text-center">
      {/* Bold Minimal Headline */}
      <h1 className="text-[26px] xs:text-[30px] sm:text-5xl md:text-[64px] font-semibold tracking-[-0.03em] sm:tracking-[-0.04em] text-[#09090b] leading-[1.18] sm:leading-[1.08] max-w-4xl mb-3 sm:mb-5">
        Tải Video Đa Nền Tảng<br className="hidden sm:inline" /> Không Watermark Trong 3 Giây
      </h1>

      {/* Subtitle */}
      <p className="text-[13px] sm:text-[16px] text-[#71717a] max-w-sm sm:max-w-2xl mb-6 sm:mb-9 leading-relaxed font-normal px-1">
        Hỗ trợ tải video chất lượng gốc 4K, Full HD từ TikTok, Facebook Reels, YouTube, Instagram và hơn 50+ nền tảng khác. Hoàn toàn miễn phí và tốc độ cao.
      </p>

      {/* Core URL Input Floating Card */}
      <div
        id="downloader"
        className="w-full max-w-3xl bg-white rounded-2xl p-2.5 sm:p-3 shadow-[0_4px_24px_rgba(0,0,0,0.06)] border border-neutral-200/80 transition-all duration-300"
      >
        <form onSubmit={handleSubmit} className="flex flex-col gap-2">
          <div className="flex flex-col sm:flex-row items-stretch gap-2 bg-[#f9f9f9] rounded-xl p-1.5 sm:p-2 border border-neutral-200/60 focus-within:border-neutral-400 focus-within:ring-1 focus-within:ring-neutral-400/20 transition-all">
            <div className="flex items-center gap-1.5 flex-1 min-w-0">
              <div className="flex items-center pl-2 text-neutral-400 shrink-0">
                <LinkIcon className="w-4 h-4 sm:w-5 sm:h-5 text-neutral-500" />
              </div>

              <input
                id="video-url"
                type="text"
                inputMode="url"
                value={url}
                onChange={(e) => {
                  setUrl(e.target.value);
                  if (inputError) setInputError("");
                }}
                placeholder="Dán link video TikTok, Facebook, YouTube..."
                className={`w-full bg-transparent font-mono text-[12px] sm:text-[13px] text-neutral-900 placeholder:text-neutral-400 focus:outline-none py-2 px-1.5 truncate ${inputError ? "text-red-900" : ""}`}
                aria-label="Đường link video cần tải"
                aria-invalid={Boolean(inputError)}
                aria-describedby={inputError ? "video-url-error" : undefined}
              />

              <button
                type="button"
                onClick={handlePaste}
                className="inline-flex items-center gap-1 text-[11px] sm:text-[12px] font-medium text-neutral-700 bg-white border border-neutral-200 px-2.5 py-1.5 rounded-lg hover:bg-neutral-50 active:bg-neutral-100 transition-colors cursor-pointer shrink-0 shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
                title="Dán liên kết từ clipboard"
              >
                <ClipboardPaste className="w-3.5 h-3.5 text-neutral-500" />
                <span className="hidden xs:inline">Dán link</span>
              </button>
            </div>

            <Button
              type="submit"
              disabled={isLoading}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 bg-black text-white font-medium text-[13px] px-6 py-2.5 rounded-xl hover:bg-neutral-800 active:scale-[0.98] transition-all cursor-pointer shrink-0 shadow-sm h-10 sm:h-auto"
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

          {inputError && (
            <p id="video-url-error" role="alert" className="px-2 text-left text-xs font-medium text-red-600">
              {inputError}
            </p>
          )}

          {/* Format Options Strip & Status */}
          <div className="flex flex-col sm:flex-row items-center justify-between px-2 pt-2 pb-0.5 gap-2 text-[12px] text-neutral-500">
            <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar w-full sm:w-auto py-0.5">
              <span className="text-neutral-400 text-[11px] mr-0.5 shrink-0">Lọc:</span>
              <button
                type="button"
                onClick={() => onFilterChange("all")}
                className={`px-2.5 sm:px-3 py-1 rounded-full text-[11px] font-medium flex items-center gap-1 transition-all cursor-pointer shrink-0 ${
                  activeFilter === "all"
                    ? "bg-black text-white shadow-sm"
                    : "bg-[#f3f3f4] text-neutral-700 hover:bg-neutral-200/80"
                }`}
              >
                Tất cả
              </button>

              <button
                type="button"
                onClick={() => onFilterChange("video")}
                className={`px-2.5 sm:px-3 py-1 rounded-full text-[11px] font-medium flex items-center gap-1 transition-all cursor-pointer shrink-0 ${
                  activeFilter === "video"
                    ? "bg-black text-white shadow-sm"
                    : "bg-[#f3f3f4] text-neutral-700 hover:bg-neutral-200/80"
                }`}
              >
                <Video className="w-3 h-3" /> Video (MP4)
              </button>

              <button
                type="button"
                onClick={() => onFilterChange("audio")}
                className={`px-2.5 sm:px-3 py-1 rounded-full text-[11px] font-medium flex items-center gap-1 transition-all cursor-pointer shrink-0 ${
                  activeFilter === "audio"
                    ? "bg-black text-white shadow-sm"
                    : "bg-[#f3f3f4] text-neutral-700 hover:bg-neutral-200/80"
                }`}
              >
                <Music className="w-3 h-3" /> Âm thanh (MP3)
              </button>
            </div>

            <div className="flex items-center justify-between sm:justify-end w-full sm:w-auto gap-2 text-[11px] text-neutral-500 shrink-0 pt-1 sm:pt-0 border-t sm:border-t-0 border-neutral-100">
              <span className="uppercase font-mono font-medium px-2 py-0.5 rounded bg-neutral-100 text-neutral-700 text-[10px]">
                {detected}
              </span>
              <span className="flex items-center gap-1.5 text-neutral-600 font-medium text-[11px]">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
                Sẵn sàng nhận link
              </span>
            </div>
          </div>
        </form>
      </div>
    </section>
  );
}
