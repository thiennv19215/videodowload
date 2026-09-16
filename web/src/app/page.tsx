"use client";

import React, { useRef, useState } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { Header } from "@/components/header";
import { HeroDownloader, FormatFilterType } from "@/components/hero-downloader";
import { ResultCard } from "@/components/result-card";
import { ContentSections } from "@/components/content-sections";
import { Footer } from "@/components/footer";
import { Button } from "@/components/ui/button";
import { Toaster, toast } from "sonner";
import { ApiError, extractVideo } from "@/lib/api-client";
import { VideoExtractResult } from "@/types/video";

export default function Home() {
  const [result, setResult] = useState<VideoExtractResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [activeFilter, setActiveFilter] = useState<FormatFilterType>("all");
  const [lastExtractedUrl, setLastExtractedUrl] = useState("");
  const [lastAttemptedUrl, setLastAttemptedUrl] = useState("");
  const lastExtractTimeRef = useRef(0);

  const handleExtract = async (url: string, options: { bypassCooldown?: boolean } = {}) => {
    const trimmedUrl = url.trim();
    if (!trimmedUrl) return;

    if (result && lastExtractedUrl === trimmedUrl) {
      toast.info("Video này đã được bóc tách bên dưới!", {
        description: "Bạn có thể chọn định dạng tải ngay mà không cần gửi lại yêu cầu.",
      });
      document.getElementById("result-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }

    const now = Date.now();
    const timeSinceLast = now - lastExtractTimeRef.current;
    if (!options.bypassCooldown && timeSinceLast < 2500) {
      const waitSec = Math.ceil((2500 - timeSinceLast) / 1000);
      toast.warning(`Thao tác quá nhanh! Vui lòng đợi ${waitSec} giây trước khi gửi tiếp.`);
      return;
    }

    if (loading) return;

    lastExtractTimeRef.current = now;
    setLastAttemptedUrl(trimmedUrl);
    setError(null);
    setResult(null);
    setLastExtractedUrl("");
    setLoading(true);

    try {
      toast.loading("Đang kết nối bóc tách dữ liệu...", { id: "extract" });
      const data = await extractVideo(trimmedUrl);
      setResult(data);
      setLastExtractedUrl(trimmedUrl);
      toast.success("Bóc tách video thành công!", { id: "extract" });
      setTimeout(() => {
        document.getElementById("result-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 150);
    } catch (err: unknown) {
      const nextError = err instanceof ApiError
        ? err
        : new ApiError("Có lỗi xảy ra khi bóc tách video. Vui lòng thử lại sau.");
      setError(nextError);
      toast.error(nextError.message, {
        id: "extract",
        description: nextError.requestId ? `Mã yêu cầu: ${nextError.requestId}` : undefined,
      });
      setTimeout(() => {
        document.getElementById("extract-error")?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 50);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#f9f9f9] text-[#09090b] font-sans antialiased selection:bg-neutral-900 selection:text-white">
      <Toaster position="top-center" richColors />
      <Header />

      <main className="w-full flex-1 pt-14 sm:pt-20 pb-12 sm:pb-16">
        <HeroDownloader
          onExtract={handleExtract}
          isLoading={loading}
          activeFilter={activeFilter}
          onFilterChange={setActiveFilter}
        />

        {error && (
          <section
            id="extract-error"
            role="alert"
            aria-live="assertive"
            className="w-full max-w-3xl mx-auto px-4 sm:px-6 pb-6"
          >
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 rounded-2xl border border-red-200 bg-red-50 px-4 py-4 sm:px-5 shadow-[0_4px_18px_rgba(127,29,29,0.06)]">
              <div className="flex items-start gap-3 min-w-0">
                <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-red-950">Không thể tải video</p>
                  <p className="mt-1 text-sm leading-relaxed text-red-800">{error.message}</p>
                  {error.fields.length > 0 && (
                    <ul className="mt-2 space-y-1 text-xs text-red-800" aria-label="Chi tiết dữ liệu chưa hợp lệ">
                      {error.fields.map((field, index) => (
                        <li key={`${field.field}-${index}`}>
                          <span className="font-medium">{field.field}:</span> {field.message}
                        </li>
                      ))}
                    </ul>
                  )}
                  <p className="mt-1 text-xs text-red-700/80">
                    {error.retryAfter
                      ? `Bạn có thể thử lại sau khoảng ${error.retryAfter} giây.`
                      : "Hãy kiểm tra lại link hoặc thử lại sau ít phút."}
                    {error.requestId ? ` Mã yêu cầu: ${error.requestId}` : ""}
                  </p>
                </div>
              </div>
              <Button
                type="button"
                variant="outline"
                disabled={loading || !lastAttemptedUrl}
                onClick={() => void handleExtract(lastAttemptedUrl, { bypassCooldown: true })}
                className="w-full sm:w-auto shrink-0 gap-2 border-red-200 bg-white text-red-900 hover:bg-red-100"
              >
                <RefreshCw className="w-4 h-4" aria-hidden="true" />
                Thử lại
              </Button>
            </div>
          </section>
        )}

        {result && (
          <ResultCard
            key={`${result.video_id}:${result.webpage_url}`}
            result={result}
            activeFilter={activeFilter}
            onFilterChange={setActiveFilter}
          />
        )}
        <ContentSections />
      </main>

      <Footer />
    </div>
  );
}
