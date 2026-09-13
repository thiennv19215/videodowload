"use client";

import React, { useState } from "react";
import { Header } from "@/components/header";
import { HeroDownloader, FormatFilterType } from "@/components/hero-downloader";
import { ResultCard } from "@/components/result-card";
import { TrustStrip } from "@/components/trust-strip";
import { FeaturesGrid } from "@/components/features-grid";
import { PlatformsGrid } from "@/components/platforms-grid";
import { HowItWorks } from "@/components/how-it-works";
import { FaqSection } from "@/components/faq-section";
import { BottomCta } from "@/components/bottom-cta";
import { Footer } from "@/components/footer";
import { Toaster, toast } from "sonner";
import { extractVideo } from "@/lib/api-client";
import { VideoExtractResult } from "@/types/video";

export default function Home() {
  const [result, setResult] = useState<VideoExtractResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [activeFilter, setActiveFilter] = useState<FormatFilterType>("all");

  const handleExtract = async (url: string) => {
    setLoading(true);
    try {
      toast.loading("Đang kết nối bóc tách dữ liệu...", { id: "extract" });
      const data = await extractVideo(url);
      setResult(data);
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
      <main className="w-full flex-1 pt-20">
        {/* Hero & Downloader Input */}
        <HeroDownloader
          onExtract={handleExtract}
          isLoading={loading}
          activeFilter={activeFilter}
          onFilterChange={setActiveFilter}
        />

        {/* Video Result Card */}
        {result && <ResultCard result={result} initialFilter={activeFilter} />}

        {/* Trust Badges */}
        <TrustStrip />

        {/* Smart Technology Features */}
        <FeaturesGrid />

        {/* Supported Platforms */}
        <PlatformsGrid />

        {/* 3-Step Guide */}
        <HowItWorks />

        {/* FAQs Accordion */}
        <FaqSection />

        {/* Bottom Call to Action */}
        <BottomCta />
      </main>

      {/* Footer */}
      <Footer />
    </div>
  );
}
