"use client";

import React from "react";
import { Zap } from "lucide-react";

export function Footer() {
  return (
    <footer className="w-full border-t border-neutral-200/80 bg-[#f9f9f9] py-8 mt-auto">
      <div className="max-w-[1140px] mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-[13px] text-neutral-500">
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 rounded-full bg-black flex items-center justify-center text-white text-xs">
            <Zap className="w-3.5 h-3.5 fill-white" />
          </div>
          <span className="font-semibold text-neutral-900">VideoNhanh</span>
          <span className="text-neutral-400">© 2026 • Video Downloader Service</span>
        </div>
        <div className="flex items-center gap-6 text-[12px] text-neutral-500">
          <a
            href="/docs"
            target="_blank"
            rel="noopener noreferrer"
            className="hover:text-neutral-900 transition-colors"
          >
            API Swagger
          </a>
          <a
            href="/health"
            target="_blank"
            rel="noopener noreferrer"
            className="hover:text-neutral-900 transition-colors"
          >
            Trạng thái hệ thống
          </a>
        </div>
      </div>
    </footer>
  );
}
