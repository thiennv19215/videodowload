"use client";

import React, { useState } from "react";
import Image from "next/image";
import {
  Download,
  Play,
  CheckCircle2,
  ExternalLink,
  Volume2,
  Video,
  Share2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { VideoExtractResult, MediaFormat } from "@/types/video";
import { formatBytes, formatDuration } from "@/lib/api-client";
import { toast } from "sonner";

interface ResultCardProps {
  result: VideoExtractResult;
}

export function ResultCard({ result }: ResultCardProps) {
  const [playingPreview, setPlayingPreview] = useState(false);

  const handleDownload = (format: MediaFormat) => {
    if (format.download_url && format.download_url !== "#") {
      toast.success(`Đang mở liên kết tải ${format.label || format.ext}`);
      window.open(format.download_url, "_blank");
    } else {
      toast.info(`Bản demo: Tải về format ${format.label || format.ext.toUpperCase()} thành công!`);
    }
  };

  const handleShare = () => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(result.webpage_url);
      toast.success("Đã sao chép liên kết video!");
    }
  };

  const videoFormats = result.formats.filter((f) => f.type === "video" || f.has_video);
  const audioFormats = result.formats.filter((f) => f.type === "audio" || (!f.has_video && f.has_audio));

  return (
    <section className="w-full max-w-[1140px] mx-auto px-6 pb-16">
      <div className="w-full bg-white rounded-2xl p-6 sm:p-8 shadow-[0_4px_30px_rgba(0,0,0,0.05)] border border-neutral-200/80 transition-all">
        {/* Card Top Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 pb-5 mb-6 border-b border-neutral-100">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
            <span className="text-[12px] font-medium uppercase tracking-wider text-neutral-700">
              Đã Phân Tích Dữ Liệu Thành Công
            </span>
          </div>
          <div className="flex items-center gap-3 text-[12px] font-mono text-neutral-400">
            <span>
              Mã: <strong className="text-neutral-800 font-medium">#{result.video_id || "VLX-8921"}</strong>
            </span>
            <span>•</span>
            <span>
              Thời gian: <strong className="text-neutral-800 font-medium">0.38s</strong>
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Thumbnail & Video Metadata */}
          <div className="lg:col-span-5 flex flex-col gap-4">
            <div className="relative rounded-xl overflow-hidden group bg-neutral-100 border border-neutral-200/70 aspect-[16/10]">
              {result.thumbnail ? (
                <img
                  src={result.thumbnail}
                  alt={result.title}
                  className="w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
                />
              ) : (
                <div className="w-full h-full flex items-center justify-center bg-neutral-200 text-neutral-500">
                  <Video className="w-12 h-12 stroke-[1.5]" />
                </div>
              )}

              <div
                onClick={() => setPlayingPreview(!playingPreview)}
                className="absolute inset-0 bg-black/20 group-hover:bg-black/10 transition-colors flex items-center justify-center cursor-pointer"
              >
                <div className="w-12 h-12 rounded-full bg-white/90 backdrop-blur-md flex items-center justify-center text-black shadow-md transition-transform group-hover:scale-110">
                  <Play className="w-5 h-5 fill-black translate-x-0.5" />
                </div>
              </div>

              <div className="absolute top-3 left-3 bg-black/70 backdrop-blur-md px-2.5 py-0.5 rounded-full text-[11px] font-medium text-white flex items-center gap-1">
                <span>1080p Original</span>
              </div>

              <div className="absolute bottom-3 right-3 bg-black/70 backdrop-blur-md px-2 py-0.5 rounded-full font-mono text-[11px] text-white">
                {formatDuration(result.duration)}
              </div>
            </div>

            <div className="flex flex-col gap-1.5 px-1">
              <h3 className="font-semibold text-[15px] sm:text-[16px] text-neutral-900 leading-snug">
                {result.title}
              </h3>
              <div className="flex flex-wrap items-center gap-2 text-neutral-500 text-[12px] pt-1">
                <span className="font-medium text-neutral-800">
                  {result.author || result.user?.display_name || "@creator"}
                </span>
                <span>•</span>
                <span>
                  {result.views ? `${(result.views / 1000000).toFixed(1)}M Lượt xem` : "Lượt xem cao"}
                </span>
                <span>•</span>
                <Badge variant="secondary" className="text-[10px] font-mono uppercase px-2 py-0">
                  {result.platform}
                </Badge>
              </div>

              <div className="flex items-center gap-2 pt-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleShare}
                  className="text-xs h-8 gap-1 rounded-lg"
                >
                  <Share2 className="w-3.5 h-3.5" />
                  <span>Chia sẻ link</span>
                </Button>
                {result.webpage_url && (
                  <Button
                    variant="ghost"
                    size="sm"
                    asChild
                    className="text-xs h-8 gap-1 rounded-lg text-neutral-600"
                  >
                    <a href={result.webpage_url} target="_blank" rel="noopener noreferrer">
                      <ExternalLink className="w-3.5 h-3.5" />
                      <span>Link gốc</span>
                    </a>
                  </Button>
                )}
              </div>
            </div>
          </div>

          {/* Download Options List */}
          <div className="lg:col-span-7 flex flex-col gap-3">
            <div className="flex items-center justify-between pb-1">
              <span className="font-semibold text-[14px] text-neutral-900">
                Tùy Chọn Tải Xuống Sẵn Có
              </span>
              <span className="text-[11px] font-mono text-neutral-500 bg-neutral-100 px-2 py-0.5 rounded-full">
                Máy chủ Tokyo-01
              </span>
            </div>

            {/* Video Formats */}
            {result.formats && result.formats.length > 0 ? (
              result.formats.map((format, index) => {
                const isPrimary = index === 0;
                const is4K = (format.height && format.height >= 2160) || format.label.includes("4K");
                const isAudio = format.type === "audio" || (!format.has_video && format.has_audio);

                return (
                  <div
                    key={index}
                    className="flex flex-col sm:flex-row sm:items-center justify-between p-3.5 rounded-xl bg-[#f9f9f9] border border-neutral-200/70 hover:border-neutral-300 transition-all gap-3"
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className={`w-9 h-9 rounded-lg flex items-center justify-center font-mono text-[12px] font-semibold ${
                          isPrimary
                            ? "bg-black text-white"
                            : "bg-white border border-neutral-200 text-neutral-800"
                        }`}
                      >
                        {isAudio ? "MP3" : is4K ? "4K" : "MP4"}
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-[14px] font-semibold text-neutral-900">
                            {format.label || (isAudio ? "Audio Track" : `${format.height || 1080}p Video`)}
                          </span>
                          <span className="bg-neutral-200 text-neutral-800 text-[10px] font-semibold px-2 py-0.5 rounded-full uppercase">
                            {isAudio ? "Lossless" : is4K ? "Sắc nét nhất" : "Không Logo"}
                          </span>
                        </div>
                        <span className="text-[12px] text-neutral-500">
                          {format.ext.toUpperCase()} • {formatBytes(format.filesize)} • Tốc độ cao
                        </span>
                      </div>
                    </div>

                    <Button
                      onClick={() => handleDownload(format)}
                      variant={isPrimary ? "default" : "outline"}
                      className={`gap-1.5 px-4 py-2 rounded-full text-[12px] font-medium shrink-0 h-9 ${
                        isPrimary
                          ? "bg-black hover:bg-neutral-800 text-white"
                          : "bg-white hover:bg-neutral-100 text-neutral-800"
                      }`}
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>{isAudio ? "Tải Âm Thanh" : is4K ? "Tải Bản 4K" : "Tải Bản HD"}</span>
                    </Button>
                  </div>
                );
              })
            ) : (
              <div className="p-8 text-center text-neutral-500 text-sm bg-neutral-50 rounded-xl">
                Không tìm thấy định dạng tải xuống phù hợp
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
