"use client";

import React from "react";
import { Zap } from "lucide-react";

export function Footer() {
  return (
    <footer className="w-full border-t border-neutral-200/80 bg-[#f9f9f9] py-6 sm:py-8 mt-auto">
      <div className="max-w-[1140px] mx-auto px-4 sm:px-6 flex flex-col sm:flex-row items-center justify-between gap-3 sm:gap-4 text-center sm:text-left text-[12px] sm:text-[13px] text-neutral-500">
        <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2">
          <div className="w-5 h-5 sm:w-6 sm:h-6 rounded-full bg-black flex items-center justify-center text-white text-xs shrink-0">
            <Zap className="w-3 h-3 sm:w-3.5 sm:h-3.5 fill-white" />
          </div>
          <span className="font-semibold text-neutral-900">VideoNhanh</span>
          <span className="text-neutral-400">© 2026 • Video Downloader Service</span>
        </div>
        <div className="flex items-center justify-center gap-4 text-[11px] sm:text-[12px] text-neutral-400">
          <span>Dịch vụ tải video trực tuyến chất lượng cao</span>
        </div>
      </div>
    </footer>
  );
}
