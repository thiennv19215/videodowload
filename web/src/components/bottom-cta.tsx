"use client";

import React from "react";
import { ArrowUp } from "lucide-react";
import { Button } from "@/components/ui/button";

export function BottomCta() {
  const scrollToTop = () => {
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0, behavior: "smooth" });
      const input = document.getElementById("downloader");
      if (input) {
        input.scrollIntoView({ behavior: "smooth" });
      }
    }
  };

  return (
    <section className="w-full max-w-[1140px] mx-auto px-6 pb-20">
      <div className="w-full bg-[#f3f3f4] rounded-3xl p-8 sm:p-12 text-center flex flex-col items-center justify-center border border-neutral-200/80">
        <h3 className="text-2xl sm:text-3xl font-semibold text-neutral-900 mb-3 tracking-tight">
          Sẵn Sàng Lưu Giữ Video Đẹp Nhất?
        </h3>
        <p className="text-[15px] text-neutral-500 max-w-md mb-6">
          Dán link ngay để trải nghiệm tốc độ tải 4K siêu tốc và sự tiện lợi tuyệt đối.
        </p>
        <Button
          variant="pill"
          size="lg"
          onClick={scrollToTop}
          className="text-[13px] font-medium h-11 px-6 gap-1.5"
        >
          <ArrowUp className="w-4 h-4" />
          <span>Lên Đầu Trang Tải Ngay</span>
        </Button>
      </div>
    </section>
  );
}
