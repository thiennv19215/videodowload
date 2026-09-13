import React from "react";
import { Wand2, AudioWaveform, Zap, ArrowRight } from "lucide-react";

export function FeaturesGrid() {
  return (
    <section className="w-full max-w-[1140px] mx-auto px-6 py-20" id="tinh-nang">
      <div className="text-center max-w-xl mx-auto mb-14">
        <h2 className="text-3xl sm:text-4xl font-semibold text-[#09090b] tracking-tight mb-3">
          Công Nghệ Bóc Tách Thông Minh
        </h2>
        <p className="text-[15px] text-neutral-500 leading-relaxed">
          Xử lý mượt mà và chuyển đổi siêu tốc với chuẩn mã hóa gốc từ các nền tảng mạng xã hội hàng đầu.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Card 1 */}
        <div className="bg-white rounded-2xl p-6 border border-neutral-200/80 shadow-[0_2px_12px_rgba(0,0,0,0.03)] hover:border-neutral-300 transition-all flex flex-col justify-between">
          <div>
            <div className="w-full aspect-[16/9] rounded-xl bg-[#f3f3f4] flex items-center justify-center text-neutral-800 mb-6">
              <Wand2 className="w-9 h-9 stroke-[1.5]" />
            </div>
            <h3 className="text-[17px] font-semibold text-neutral-900 mb-2">
              Xóa Sạch Watermark
            </h3>
            <p className="text-[14px] text-neutral-500 leading-relaxed mb-6">
              Trích xuất luồng video gốc trước khi hệ thống ứng dụng gắn watermark và ID người dùng. Giữ trọn độ nét ban đầu.
            </p>
          </div>
          <a
            href="#downloader"
            className="inline-flex items-center gap-1.5 text-[13px] font-medium text-neutral-900 hover:text-neutral-600 transition-colors"
          >
            <span>Bắt đầu thử</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </a>
        </div>

        {/* Card 2 */}
        <div className="bg-white rounded-2xl p-6 border border-neutral-200/80 shadow-[0_2px_12px_rgba(0,0,0,0.03)] hover:border-neutral-300 transition-all flex flex-col justify-between">
          <div>
            <div className="w-full aspect-[16/9] rounded-xl bg-[#f3f3f4] flex items-center justify-center text-neutral-800 mb-6">
              <AudioWaveform className="w-9 h-9 stroke-[1.5]" />
            </div>
            <h3 className="text-[17px] font-semibold text-neutral-900 mb-2">
              Trích Xuất Âm Thanh Hi-Res
            </h3>
            <p className="text-[14px] text-neutral-500 leading-relaxed mb-6">
              Chuyển đổi video clip thành tập tin MP3 chất lượng 320kbps sắc sảo, tách lọc riêng âm thanh không bị suy hao bit rate.
            </p>
          </div>
          <a
            href="#downloader"
            className="inline-flex items-center gap-1.5 text-[13px] font-medium text-neutral-900 hover:text-neutral-600 transition-colors"
          >
            <span>Bắt đầu thử</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </a>
        </div>

        {/* Card 3 */}
        <div className="bg-white rounded-2xl p-6 border border-neutral-200/80 shadow-[0_2px_12px_rgba(0,0,0,0.03)] hover:border-neutral-300 transition-all flex flex-col justify-between">
          <div>
            <div className="w-full aspect-[16/9] rounded-xl bg-[#f3f3f4] flex items-center justify-center text-neutral-800 mb-6">
              <Zap className="w-9 h-9 stroke-[1.5]" />
            </div>
            <h3 className="text-[17px] font-semibold text-neutral-900 mb-2">
              Tốc Độ CDN Đa Điểm
            </h3>
            <p className="text-[14px] text-neutral-500 leading-relaxed mb-6">
              Định tuyến băng thông đa luồng tải trực tiếp từ máy chủ khu vực Tokyo và Singapore giúp rút ngắn thời gian chỉ trong vài giây.
            </p>
          </div>
          <a
            href="#downloader"
            className="inline-flex items-center gap-1.5 text-[13px] font-medium text-neutral-900 hover:text-neutral-600 transition-colors"
          >
            <span>Bắt đầu thử</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </a>
        </div>
      </div>
    </section>
  );
}
