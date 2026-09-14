"use client";

import React, { useState, useRef } from "react";
import { Header } from "@/components/header";
import { HeroDownloader, FormatFilterType } from "@/components/hero-downloader";
import { ResultCard } from "@/components/result-card";
import { ContentSections } from "@/components/content-sections";
import { Footer } from "@/components/footer";
import { Toaster, toast } from "sonner";
import { extractVideo } from "@/lib/api-client";
import { VideoExtractResult } from "@/types/video";

export default function Home() {
  const [result, setResult] = useState<VideoExtractResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [activeFilter, setActiveFilter] = useState<FormatFilterType>("all");
  const [lastExtractedUrl, setLastExtractedUrl] = useState<string>("");
  const lastExtractTimeRef = useRef<number>(0);

  const handleExtract = async (url: string) => {
    const trimmedUrl = url.trim();
    if (!trimmedUrl) return;

    // 1. Chống spam cùng 1 link đã bóc tách thành công trước đó
    if (result && lastExtractedUrl === trimmedUrl) {
      toast.info("Video này đã được bóc tách bên dưới!", {
        description: "Bạn có thể chọn định dạng tải ngay mà không cần gửi lại yêu cầu.",
      });
      document.getElementById("result-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }

    // 2. Chống spam click liên tục (cooldown 2.5 giây)
    const now = Date.now();
    const timeSinceLast = now - lastExtractTimeRef.current;
    if (timeSinceLast < 2500) {
      const waitSec = Math.ceil((2500 - timeSinceLast) / 1000);
      toast.warning(`Thao tác quá nhanh! Vui lòng đợi ${waitSec} giây trước khi gửi tiếp.`);
      return;
    }

    if (loading) return;

    lastExtractTimeRef.current = now;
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
      const msg = err instanceof Error ? err.message : "Có lỗi xảy ra khi bóc tách video";
      toast.error(msg, { id: "extract" });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#f9f9f9] text-[#09090b] font-sans antialiased selection:bg-neutral-900 selection:text-white">
      <Toaster position="top-center" richColors />
      
      {/* Header / Navbar */}
      <Header />

      {/* Main Content */}
      <main className="w-full flex-1 pt-14 sm:pt-20 pb-12 sm:pb-16">
        {/* Hero & Downloader Input */}
        <HeroDownloader
          onExtract={handleExtract}
          isLoading={loading}
          activeFilter={activeFilter}
          onFilterChange={setActiveFilter}
        />

        {/* Video Result Card */}
        {result && <ResultCard result={result} initialFilter={activeFilter} />}

        {/* SEO, Value Proposition, FAQs & DMCA Disclaimer */}
        <ContentSections />
      </main>

      {/* Footer */}
      <Footer />
    </div>
  );
}
