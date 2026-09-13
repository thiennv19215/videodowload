import React from "react";
import { Film, Radio, Tv, Megaphone, GraduationCap } from "lucide-react";

export function TrustStrip() {
  return (
    <section className="w-full border-t border-b border-neutral-200/70 py-10 bg-white">
      <div className="max-w-[1140px] mx-auto px-6 text-center">
        <span className="text-[11px] font-semibold tracking-widest uppercase text-neutral-400 block mb-6">
          ĐƯỢC TIN DÙNG BỞI CỘNG ĐỒNG SÁNG TẠO NỘI DUNG
        </span>
        <div className="flex flex-wrap items-center justify-center gap-8 sm:gap-14 opacity-70">
          <div className="flex items-center gap-2 text-neutral-700 font-semibold text-sm">
            <Film className="w-4 h-4 text-neutral-500" />
            <span>TikTok Creators</span>
          </div>
          <div className="flex items-center gap-2 text-neutral-700 font-semibold text-sm">
            <Radio className="w-4 h-4 text-neutral-500" />
            <span>Podcast Studios</span>
          </div>
          <div className="flex items-center gap-2 text-neutral-700 font-semibold text-sm">
            <Tv className="w-4 h-4 text-neutral-500" />
            <span>YouTube Editors</span>
          </div>
          <div className="flex items-center gap-2 text-neutral-700 font-semibold text-sm">
            <Megaphone className="w-4 h-4 text-neutral-500" />
            <span>Media Agencies</span>
          </div>
          <div className="flex items-center gap-2 text-neutral-700 font-semibold text-sm">
            <GraduationCap className="w-4 h-4 text-neutral-500" />
            <span>Education Hub</span>
          </div>
        </div>
      </div>
    </section>
  );
}
