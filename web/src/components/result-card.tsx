"use client";

import React, { useState } from "react";
import {
  Download,
  Play,
  ExternalLink,
  Video,
  Share2,
  X,
  Music,
  CheckCircle2,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { VideoExtractResult, MediaFormat } from "@/types/video";
import { formatBytes, formatDuration } from "@/lib/api-client";
import { toast } from "sonner";
import { FormatFilterType } from "@/components/hero-downloader";

interface ResultCardProps {
  result: VideoExtractResult;
  activeFilter?: FormatFilterType;
  onFilterChange?: (filter: FormatFilterType) => void;
}

class DownloadHttpError extends Error {
  readonly status: number;
  readonly requestId?: string;

  constructor(status: number, requestId?: string) {
    super(`Download failed with HTTP ${status}`);
    this.name = "DownloadHttpError";
    this.status = status;
    this.requestId = requestId;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function getRequestIdFromPayload(payload: unknown): string | undefined {
  if (!isRecord(payload)) return undefined;
  if (typeof payload.request_id === "string" && payload.request_id.trim()) {
    return payload.request_id.trim();
  }
  return isRecord(payload.detail) ? getRequestIdFromPayload(payload.detail) : undefined;
}

async function readDownloadErrorPayload(response: Response): Promise<unknown> {
  try {
    const text = await response.text();
    return text ? JSON.parse(text) : undefined;
  } catch {
    return undefined;
  }
}

function getDownloadErrorMessage(status: number): string {
  switch (status) {
    case 404:
      return "Liên kết tải đã hết hạn hoặc không còn tồn tại. Vui lòng phân tích lại video.";
    case 413:
      return "File quá lớn để tải qua dịch vụ. Vui lòng chọn định dạng nhỏ hơn.";
    case 429:
      return "Bạn đang tải quá nhanh. Vui lòng chờ một chút rồi thử lại.";
    case 502:
    case 503:
      return "Máy chủ nguồn video đang tạm thời không phản hồi. Vui lòng thử lại sau.";
    default:
      return `Không thể tải file (mã lỗi ${status}). Vui lòng thử lại sau.`;
  }
}

function getFormatDownloadKey(format: MediaFormat): string {
  return format.format_id || format.download_url || format.direct_url || format.ext;
}

function getDownloadFilename(format: MediaFormat, response: Response): string {
  const contentDisposition = response.headers.get("Content-Disposition") || "";
  const filenameMatch = /filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i.exec(contentDisposition);
  let filename = filenameMatch?.[1] || filenameMatch?.[2];

  if (filenameMatch?.[1]) {
    try {
      filename = decodeURIComponent(filenameMatch[1]);
    } catch {
      filename = filenameMatch[1];
    }
  }

  const fallbackName = (format.label || "video")
    .trim()
    .replace(/[<>:"/\\|?*\u0000-\u001F]/g, "-")
    .replace(/\s+/g, " ") || "video";
  const extension = (format.ext || "mp4").replace(/^\./, "");
  const safeResponseFilename = filename
    ?.trim()
    .replace(/[<>:"/\\|?*\u0000-\u001F]/g, "-")
    .replace(/\s+/g, " ");
  return safeResponseFilename || `${fallbackName}.${extension}`;
}

export function ResultCard({ result, activeFilter = "all", onFilterChange }: ResultCardProps) {
  const [playingPreview, setPlayingPreview] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const videoFormats = (result.formats || []).filter((f) => f.type === "video" || f.has_video);
  const audioFormats = (result.formats || []).filter((f) => f.type === "audio" || (!f.has_video && f.has_audio));

  // Determine highest resolution available
  const maxResolutionFormat = videoFormats.reduce<MediaFormat | null>((prev, curr) => {
    if (!prev) return curr;
    return (curr.height || 0) > (prev.height || 0) ? curr : prev;
  }, null);

  const resolutionBadge = maxResolutionFormat?.height
    ? maxResolutionFormat.height >= 2160
      ? "4K UHD"
      : maxResolutionFormat.height >= 1080
      ? "1080p Full HD"
      : `${maxResolutionFormat.height}p HD`
    : videoFormats.length > 0
    ? "Video Gốc"
    : "Chỉ Âm Thanh";

  // Filtered formats based on active tab
  const displayedFormats = (result.formats || []).filter((f) => {
    const isAudio = f.type === "audio" || (!f.has_video && f.has_audio);
    if (activeFilter === "video") return !isAudio;
    if (activeFilter === "audio") return isAudio;
    return true;
  });

  const handleDownload = async (format: MediaFormat) => {
    const key = getFormatDownloadKey(format);
    if (downloadingId === key) {
      toast.info("Đang xử lý tải định dạng này, vui lòng chờ trong giây lát...");
      return;
    }
    const downloadUrl = format.download_url?.trim();
    const directUrl = format.direct_url?.trim();
    const targetUrl = downloadUrl && downloadUrl !== "#"
      ? downloadUrl
      : directUrl && directUrl !== "#"
      ? directUrl
      : "";

    if (!targetUrl) {
      toast.error(`Liên kết tải ${format.label || format.ext.toUpperCase()} không khả dụng`);
      return;
    }

    const toastId = `download-${key}`;
    const isDirectFallback = !downloadUrl && Boolean(directUrl);
    let objectUrl: string | null = null;
    setDownloadingId(key);

    try {
      toast.loading(`Đang chuẩn bị tải ${format.label || format.ext}...`, { id: toastId });
      const response = await fetch(targetUrl);
      if (!response.ok) {
        const payload = await readDownloadErrorPayload(response);
        const requestId = response.headers.get("X-Request-ID") || getRequestIdFromPayload(payload);
        throw new DownloadHttpError(response.status, requestId || undefined);
      }

      const blob = await response.blob();
      if (!blob.size) {
        throw new Error("empty_download");
      }

      objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = getDownloadFilename(format, response);
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();

      toast.success(`Đã bắt đầu tải ${format.label || format.ext}.`, {
        id: toastId,
        description: isDirectFallback ? "Đã sử dụng liên kết CDN dự phòng." : undefined,
      });
    } catch (error: unknown) {
      const isHttpError = error instanceof DownloadHttpError;
      const message = isHttpError
        ? getDownloadErrorMessage(error.status)
        : error instanceof Error && error.message === "empty_download"
        ? "Máy chủ trả về file rỗng. Vui lòng thử lại sau."
        : "Không thể kết nối đến máy chủ tải xuống. Vui lòng kiểm tra mạng và thử lại.";
      const requestId = isHttpError ? error.requestId : undefined;
      toast.error(message, {
        id: toastId,
        description: requestId ? `Mã yêu cầu: ${requestId}` : undefined,
      });
    } finally {
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
      setDownloadingId(null);
    }
  };

  const handleShare = async () => {
    if (typeof navigator === "undefined" || !navigator.clipboard) {
      toast.info("Trình duyệt không hỗ trợ sao chép tự động. Bạn hãy sao chép link thủ công.");
      return;
    }
    try {
      await navigator.clipboard.writeText(result.webpage_url);
      toast.success("Đã sao chép liên kết video!");
    } catch {
      toast.error("Không thể sao chép link. Vui lòng thử lại hoặc sao chép thủ công.");
    }
  };

  const durationSec = result.execution_time_ms
    ? `${(result.execution_time_ms / 1000).toFixed(2)}s`
    : "< 1s";

  return (
    <section id="result-section" className="w-full max-w-[1140px] mx-auto px-4 sm:px-6 pb-12 sm:pb-16">
      <div className="w-full bg-white rounded-2xl p-4 sm:p-6 md:p-8 shadow-[0_4px_30px_rgba(0,0,0,0.05)] border border-neutral-200/80 transition-all">
        {/* Card Top Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 sm:gap-3 pb-3 sm:pb-5 mb-4 sm:mb-6 border-b border-neutral-100">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
            <span className="text-[11px] sm:text-[12px] font-medium uppercase tracking-wider text-neutral-700">
              Đã Phân Tích Dữ Liệu Thành Công
            </span>
          </div>
          <div className="flex items-center gap-2 sm:gap-3 text-[11px] sm:text-[12px] font-mono text-neutral-500">
            {result.video_id && (
              <>
                <span>
                  ID: <strong className="text-neutral-800 font-medium">#{result.video_id}</strong>
                </span>
                <span>•</span>
              </>
            )}
            <span>
              Thời gian xử lý: <strong className="text-neutral-800 font-medium">{durationSec}</strong>
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 sm:gap-8 items-start">
          {/* Thumbnail & Video Metadata */}
          <div className="lg:col-span-5 flex flex-col gap-4">
            {playingPreview ? (
              <div className="relative rounded-xl overflow-hidden bg-black aspect-[16/10] flex items-center justify-center shadow-inner border border-neutral-800">
                <video
                  controls
                  autoPlay
                  playsInline
                  src={result.stream_url}
                  onError={() => setPreviewError("Không thể phát xem trước video. Bạn vẫn có thể thử tải file bên phải.")}
                  className="w-full h-full object-contain"
                >
                  Trình duyệt không hỗ trợ xem trước video.
                </video>
                {previewError && (
                  <p role="alert" className="absolute inset-x-4 bottom-4 rounded-lg bg-red-950/85 px-3 py-2 text-center text-xs text-white">
                    {previewError}
                  </p>
                )}
                <button
                  type="button"
                  onClick={() => setPlayingPreview(false)}
                  className="absolute top-2 right-2 bg-black/80 hover:bg-black text-white rounded-full p-1.5 backdrop-blur-md transition-all shadow-md z-10 cursor-pointer"
                  title="Đóng phát thử"
                  aria-label="Đóng phát thử"
                >
                  <X className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>
            ) : (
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

                {/* Play Preview Overlay Button */}
                {result.stream_url && (
                  <button
                    type="button"
                    onClick={() => {
                      setPreviewError("");
                      setPlayingPreview(true);
                    }}
                    className="absolute inset-0 bg-black/20 group-hover:bg-black/10 transition-colors flex items-center justify-center cursor-pointer"
                    title="Bấm để phát xem trước"
                    aria-label="Phát xem trước video"
                  >
                    <div className="w-12 h-12 rounded-full bg-white/95 backdrop-blur-md flex items-center justify-center text-black shadow-lg transition-transform group-hover:scale-110">
                      <Play className="w-5 h-5 fill-black translate-x-0.5" aria-hidden="true" />
                    </div>
                  </button>
                )}

                <div className="absolute top-3 left-3 bg-black/75 backdrop-blur-md px-2.5 py-0.5 rounded-full text-[11px] font-medium text-white flex items-center gap-1 shadow-sm">
                  <span>{resolutionBadge}</span>
                </div>

                {result.duration ? (
                  <div className="absolute bottom-3 right-3 bg-black/75 backdrop-blur-md px-2 py-0.5 rounded-full font-mono text-[11px] text-white shadow-sm">
                    {formatDuration(result.duration)}
                  </div>
                ) : null}
              </div>
            )}

            <div className="flex flex-col gap-1.5 px-1">
              <h3 className="font-semibold text-[15px] sm:text-[16px] text-neutral-900 leading-snug">
                {result.title || "Video không có tiêu đề"}
              </h3>
              <div className="flex flex-wrap items-center gap-2 text-neutral-500 text-[12px] pt-1">
                {(result.author || result.user?.display_name) && (
                  <>
                    <span className="font-medium text-neutral-800">
                      {result.author || result.user?.display_name}
                    </span>
                    <span>•</span>
                  </>
                )}
                {result.views !== undefined && result.views !== null && (
                  <>
                    <span>
                      {result.views >= 1000000
                        ? `${(result.views / 1000000).toFixed(1)}M lượt xem`
                        : result.views >= 1000
                        ? `${(result.views / 1000).toFixed(1)}K lượt xem`
                        : `${result.views} lượt xem`}
                    </span>
                    <span>•</span>
                  </>
                )}
                <Badge variant="secondary" className="text-[10px] font-mono uppercase px-2 py-0">
                  {result.platform}
                </Badge>
              </div>

              <div className="flex items-center gap-2 pt-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void handleShare()}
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
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-1">
              <div className="flex items-center gap-1.5">
                <span className="font-semibold text-[13px] sm:text-[14px] text-neutral-900">
                  Tùy Chọn Tải Xuống
                </span>
                <span className="text-[11px] text-neutral-400">
                  ({displayedFormats.length} định dạng)
                </span>
              </div>

              {/* Format Filter Tabs inside Result Card */}
              <div className="flex items-center gap-1 bg-neutral-100 p-0.5 rounded-lg text-[11px] font-medium overflow-x-auto no-scrollbar w-full sm:w-auto py-0.5">
                <button
                  type="button"
                  onClick={() => onFilterChange?.("all")}
                  className={`px-2.5 py-1 rounded-md transition-all cursor-pointer shrink-0 ${
                    activeFilter === "all"
                      ? "bg-white text-neutral-900 shadow-sm"
                      : "text-neutral-600 hover:text-neutral-900"
                  }`}
                >
                  Tất cả
                </button>
                <button
                  type="button"
                  onClick={() => onFilterChange?.("video")}
                  className={`px-2.5 py-1 rounded-md transition-all cursor-pointer flex items-center gap-1 shrink-0 ${
                    activeFilter === "video"
                      ? "bg-white text-neutral-900 shadow-sm"
                      : "text-neutral-600 hover:text-neutral-900"
                  }`}
                >
                  <Video className="w-3 h-3" /> Video ({videoFormats.length})
                </button>
                <button
                  type="button"
                  onClick={() => onFilterChange?.("audio")}
                  className={`px-2.5 py-1 rounded-md transition-all cursor-pointer flex items-center gap-1 shrink-0 ${
                    activeFilter === "audio"
                      ? "bg-white text-neutral-900 shadow-sm"
                      : "text-neutral-600 hover:text-neutral-900"
                  }`}
                >
                  <Music className="w-3 h-3" /> Âm thanh ({audioFormats.length})
                </button>
              </div>
            </div>

            {/* Video Formats List */}
            {displayedFormats.length > 0 ? (
              displayedFormats.map((format, index) => {
                const isPrimary = index === 0;
                const is4K = (format.height && format.height >= 2160) || (format.label || "").includes("4K");
                const isAudio = format.type === "audio" || (!format.has_video && format.has_audio);
                const formatKey = getFormatDownloadKey(format);
                const isDownloading = downloadingId === formatKey;

                return (
                  <div
                    key={format.format_id || index}
                    className="flex flex-col sm:flex-row sm:items-center justify-between p-3 sm:p-3.5 rounded-xl bg-[#f9f9f9] border border-neutral-200/70 hover:border-neutral-300 transition-all gap-2.5 sm:gap-3"
                  >
                    <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
                      <div
                        className={`w-8 h-8 sm:w-9 sm:h-9 rounded-lg flex items-center justify-center font-mono text-[11px] sm:text-[12px] font-semibold shrink-0 ${
                          isPrimary
                            ? "bg-black text-white"
                            : "bg-white border border-neutral-200 text-neutral-800"
                        }`}
                      >
                        {isAudio ? "MP3" : is4K ? "4K" : "MP4"}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                          <span className="text-[13px] sm:text-[14px] font-semibold text-neutral-900 truncate">
                            {format.label || (isAudio ? "Audio Track" : `${format.height || 1080}p Video`)}
                          </span>
                          {format.direct_url && (!format.download_url || format.download_url === "#") ? (
                            <span className="bg-emerald-50 text-emerald-700 border border-emerald-200/80 text-[9px] sm:text-[10px] font-semibold px-2 py-0.5 rounded-full flex items-center gap-1 shrink-0">
                              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                              Siêu Tốc CDN
                            </span>
                          ) : null}
                          <span className="bg-neutral-200 text-neutral-800 text-[9px] sm:text-[10px] font-semibold px-2 py-0.5 rounded-full uppercase shrink-0">
                            {isAudio ? "Âm Thanh" : is4K ? "4K UHD" : format.has_audio ? "Hình & Tiếng" : "Chỉ Video"}
                          </span>
                        </div>
                        <span className="text-[11px] sm:text-[12px] text-neutral-500 block pt-0.5">
                          {format.ext.toUpperCase()} • {formatBytes(format.filesize)}
                        </span>
                      </div>
                    </div>

                    <Button
                      onClick={() => void handleDownload(format)}
                      disabled={isDownloading}
                      variant={isPrimary ? "default" : "outline"}
                      className={`w-full sm:w-auto gap-1.5 px-4 py-2 rounded-full text-[12px] font-medium shrink-0 h-9 cursor-pointer transition-all ${
                        isPrimary
                          ? "bg-black hover:bg-neutral-800 text-white shadow-sm"
                          : "bg-white hover:bg-neutral-100 text-neutral-800"
                      }`}
                    >
                      {isDownloading ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Download className="w-3.5 h-3.5" />
                      )}
                      <span>{isDownloading ? "Đang tải..." : isAudio ? "Tải Âm Thanh" : is4K ? "Tải Bản 4K" : "Tải Video"}</span>
                    </Button>
                  </div>
                );
              })
            ) : (
              <div className="p-8 text-center text-neutral-500 text-sm bg-neutral-50 rounded-xl border border-dashed border-neutral-200">
                Không tìm thấy định dạng phù hợp với bộ lọc &quot;{activeFilter}&quot;
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
