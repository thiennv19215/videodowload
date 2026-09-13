import React from "react";
import {
  PlayCircle,
  Globe,
  Tv,
  Camera,
  Hash,
  MessageSquare,
  Scissors,
  LayoutGrid,
} from "lucide-react";

export function PlatformsGrid() {
  const platforms = [
    {
      title: "TikTok & Douyin",
      desc: "Xóa logo, tải nguyên nhạc và album ảnh.",
      badge: "Tự động bóc watermark",
      icon: PlayCircle,
    },
    {
      title: "Facebook Video",
      desc: "Reels, Watch, Story 24h chất lượng Full HD.",
      badge: "Chất lượng Full HD",
      icon: Globe,
    },
    {
      title: "YouTube 4K & Shorts",
      desc: "Clip Shorts, video 4K 60fps và file MP3.",
      badge: "Hỗ trợ 4K UHD 60FPS",
      icon: Tv,
    },
    {
      title: "Instagram Reels",
      desc: "Tải Carousel nhiều video, Stories và Audio.",
      badge: "Giữ bitrate gốc",
      icon: Camera,
    },
    {
      title: "X (Twitter) Video",
      desc: "Trích xuất video và chuyển GIF sang MP4.",
      badge: "Tốc độ tức thì",
      icon: Hash,
    },
    {
      title: "Threads Meta",
      desc: "Lưu video thảo luận ngắn và hình ảnh với 1 click.",
      badge: "Không quảng cáo",
      icon: MessageSquare,
    },
    {
      title: "CapCut Mẫu Template",
      desc: "Tải video mẫu dựng sẵn không dính watermark.",
      badge: "Tách nhãn CapCut",
      icon: Scissors,
    },
    {
      title: "50+ Nền Tảng Khác",
      desc: "Pinterest, Vimeo, Bilibili, Dailymotion, Reddit.",
      badge: "Cập nhật liên tục",
      icon: LayoutGrid,
    },
  ];

  return (
    <section className="w-full max-w-[1140px] mx-auto px-6 py-12">
      <div className="text-center max-w-xl mx-auto mb-10">
        <span className="text-[11px] font-semibold uppercase tracking-widest text-neutral-400 block mb-2">
          TƯƠNG THÍCH TOÀN DIỆN
        </span>
        <h2 className="text-2xl sm:text-3xl font-semibold text-neutral-900">
          Hỗ Trợ Mọi Nền Tảng Video
        </h2>
        <p className="text-[14px] text-neutral-500 mt-2">
          Tự động nhận diện liên kết và lấy video gốc tức thì.
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {platforms.map((p, i) => {
          const IconComp = p.icon;
          return (
            <div
              key={i}
              className="bg-white p-5 rounded-2xl border border-neutral-200/80 hover:border-neutral-300 transition-all group hover:shadow-[0_2px_12px_rgba(0,0,0,0.04)]"
            >
              <div className="w-10 h-10 rounded-xl bg-[#f3f3f4] flex items-center justify-center text-black mb-3 transition-colors group-hover:bg-black group-hover:text-white">
                <IconComp className="w-5 h-5" />
              </div>
              <h4 className="font-semibold text-[15px] text-neutral-900 mb-1">
                {p.title}
              </h4>
              <p className="text-[12px] text-neutral-500 leading-relaxed">
                {p.desc}
              </p>
              <span className="inline-block mt-3 text-[11px] font-medium text-neutral-700 bg-neutral-50 px-2 py-0.5 rounded border border-neutral-100">
                {p.badge}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}
