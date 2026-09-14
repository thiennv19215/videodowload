"use client";

import React from "react";
import {
  Sparkles,
  ShieldCheck,
  Zap,
  Music,
  Video,
  Layers,
  CheckCircle2,
  Copy,
  MousePointerClick,
  Download,
  HelpCircle,
  AlertCircle,
} from "lucide-react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";

export function ContentSections() {
  const steps = [
    {
      num: "01",
      title: "Sao chép liên kết",
      desc: "Mở ứng dụng TikTok, Facebook Reels, Douyin hoặc trình duyệt, chọn 'Chia sẻ' và bấm 'Sao chép liên kết'.",
      icon: Copy,
    },
    {
      num: "02",
      title: "Dán link vào VideoNhanh",
      desc: "Dán đường link vào ô nhập liệu ở đầu trang và nhấn nút 'Tải Ngay'. Hệ thống sẽ nhận diện nền tảng tức thì.",
      icon: MousePointerClick,
    },
    {
      num: "03",
      title: "Lưu về thiết bị",
      desc: "Chọn độ phân giải mong muốn (1080p, 4K hoặc MP3 chất lượng cao) để lưu trực tiếp về điện thoại hay máy tính.",
      icon: Download,
    },
  ];

  const features = [
    {
      icon: Sparkles,
      title: "Xóa sạch Watermark",
      desc: "Tự động phát hiện và bóc tách phiên bản video gốc không chứa hình mờ (watermark) hoặc logo tài khoản, cho hình ảnh sạch đẹp nhất.",
    },
    {
      icon: Video,
      title: "Độ nét Full HD & 4K",
      desc: "Bảo toàn 100% bitrate và chất lượng video gốc từ máy chủ nội dung, hỗ trợ các định dạng 720p, 1080p đến 4K Ultra HD.",
    },
    {
      icon: Music,
      title: "Tách nhạc MP3 320kbps",
      desc: "Trích xuất bài hát xu hướng, nhạc nền hoặc podcast dạng file MP3 chất lượng cao Hi-Res chỉ với một cú nhấp chuột.",
    },
    {
      icon: ShieldCheck,
      title: "Bảo mật & Không lưu trữ",
      desc: "Kiến trúc Zero-Storage truyền tải trực tiếp qua RAM token ngắn hạn, cam kết không lưu giữ bất kỳ video hay dữ liệu cá nhân nào.",
    },
    {
      icon: Zap,
      title: "Tốc độ phản hồi cực nhanh",
      desc: "Tối ưu hóa proxy stream tốc độ cao giúp video được tải về mượt mà ngay cả khi kết nối mạng di động 4G/5G.",
    },
    {
      icon: Layers,
      title: "Đa nền tảng thông minh",
      desc: "Hỗ trợ tự động TikTok, Douyin, Facebook Watch/Reels, Instagram, CapCut và hàng loạt website chia sẻ video phổ biến.",
    },
  ];

  const faqs = [
    {
      q: "Dịch vụ tải video tại VideoNhanh có miễn phí không?",
      a: "Hoàn toàn miễn phí 100%. Bạn có thể tải video không giới hạn số lượt mỗi ngày mà không cần trả phí hay đăng ký tài khoản.",
    },
    {
      q: "Video tải về có dính logo mờ (watermark) không?",
      a: "Không. Hệ thống của VideoNhanh được thiết kế đặc biệt để bóc tách luồng video gốc trực tiếp từ máy chủ phân phối nội dung, đảm bảo không có logo TikTok hay Douyin chèn đè lên khung hình.",
    },
    {
      q: "VideoNhanh có lưu trữ bản sao video của tôi không?",
      a: "Không bao giờ. Chúng tôi tuân thủ nghiêm ngặt nguyên tắc Zero-Storage. Dữ liệu video chỉ được truyền luồng (stream proxy) tức thời từ máy chủ nội dung về thiết bị của bạn thông qua token bảo mật ngắn hạn trong bộ nhớ RAM và tự hủy ngay sau đó.",
    },
    {
      q: "Làm thế nào để tải video trên điện thoại iPhone hoặc iPad?",
      a: "Trên hệ điều hành iOS (iPhone/iPad), bạn chỉ cần mở trình duyệt Safari, dán link vào VideoNhanh và bấm Tải về. File video sẽ được lưu tự động vào mục Tải về (Files) hoặc Thư viện ảnh của thiết bị.",
    },
    {
      q: "Tôi có thể chuyển đổi video sang định dạng âm thanh MP3 không?",
      a: "Có. VideoNhanh hỗ trợ trích xuất luồng âm thanh độc lập với bitrate cao (lên đến 320kbps), giúp bạn dễ dàng lưu nhạc nền, bài giảng hoặc podcast về máy.",
    },
    {
      q: "Tại sao một số video Facebook Reels mất vài giây để chuẩn bị?",
      a: "Một số video chất lượng cao trên Facebook phân tách riêng biệt luồng hình ảnh HD và luồng âm thanh. Hệ thống sẽ tự động ghép nối hai luồng này trong tích tắc để cung cấp cho bạn tệp MP4 hoàn chỉnh có đầy đủ âm thanh và hình ảnh sắc nét.",
    },
  ];

  return (
    <div className="w-full max-w-[1140px] mx-auto px-4 sm:px-6 pt-12 sm:pt-20 pb-8 space-y-16 sm:space-y-24">
      {/* SECTION 1: 3-STEP WORKFLOW */}
      <section className="text-center">
        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-neutral-100 text-neutral-800 text-[11px] sm:text-[12px] font-medium mb-3">
          <Zap className="w-3.5 h-3.5 fill-neutral-800" />
          <span>Quy trình 3 bước siêu tốc</span>
        </div>
        <h2 className="text-2xl sm:text-3xl md:text-4xl font-semibold tracking-tight text-neutral-900 mb-3 sm:mb-4">
          Cách tải video về máy đơn giản
        </h2>
        <p className="text-neutral-500 text-sm sm:text-base max-w-xl mx-auto mb-10 sm:mb-12">
          Chỉ mất chưa đầy 5 giây để lưu trữ video yêu thích mà không cần cài đặt phần mềm phức tạp.
        </p>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 sm:gap-8 text-left">
          {steps.map((s, idx) => {
            const Icon = s.icon;
            return (
              <div
                key={idx}
                className="relative bg-white rounded-2xl p-6 sm:p-7 border border-neutral-200/80 shadow-[0_2px_12px_rgba(0,0,0,0.03)] hover:shadow-md transition-shadow"
              >
                <div className="flex items-center justify-between mb-4">
                  <div className="w-10 h-10 rounded-xl bg-neutral-100 flex items-center justify-center text-neutral-900">
                    <Icon className="w-5 h-5" />
                  </div>
                  <span className="font-mono text-xl font-bold text-neutral-300">
                    {s.num}
                  </span>
                </div>
                <h3 className="text-base sm:text-lg font-semibold text-neutral-900 mb-2">
                  {s.title}
                </h3>
                <p className="text-sm text-neutral-500 leading-relaxed">
                  {s.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* SECTION 2: FEATURES GRID */}
      <section>
        <div className="text-center max-w-2xl mx-auto mb-10 sm:mb-12">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-neutral-100 text-neutral-800 text-[11px] sm:text-[12px] font-medium mb-3">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
            <span>Tiện ích toàn diện</span>
          </div>
          <h2 className="text-2xl sm:text-3xl md:text-4xl font-semibold tracking-tight text-neutral-900 mb-3">
            Tại sao chọn VideoNhanh?
          </h2>
          <p className="text-neutral-500 text-sm sm:text-base">
            Công nghệ bóc tách dữ liệu hiện đại, đem lại trải nghiệm mượt mà, tiện lợi và tôn trọng quyền riêng tư.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5 sm:gap-6">
          {features.map((f, i) => {
            const Icon = f.icon;
            return (
              <div
                key={i}
                className="bg-white rounded-2xl p-6 border border-neutral-200/80 shadow-[0_2px_8px_rgba(0,0,0,0.02)] hover:border-neutral-300 transition-colors"
              >
                <div className="w-9 h-9 rounded-lg bg-neutral-100 flex items-center justify-center text-neutral-900 mb-4">
                  <Icon className="w-4 h-4" />
                </div>
                <h3 className="text-[15px] font-semibold text-neutral-900 mb-1.5">
                  {f.title}
                </h3>
                <p className="text-sm text-neutral-500 leading-relaxed">
                  {f.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* SECTION 3: FAQS ACCORDION */}
      <section className="bg-white rounded-3xl p-6 sm:p-10 border border-neutral-200/80 shadow-[0_4px_24px_rgba(0,0,0,0.03)]">
        <div className="max-w-2xl mb-8">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-neutral-100 text-neutral-800 text-[11px] sm:text-[12px] font-medium mb-2.5">
            <HelpCircle className="w-3.5 h-3.5" />
            <span>Giải đáp thắc mắc</span>
          </div>
          <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-neutral-900 mb-2">
            Câu hỏi thường gặp (FAQs)
          </h2>
          <p className="text-neutral-500 text-sm sm:text-base">
            Mọi thông tin bạn cần biết về định dạng, tốc độ tải và chính sách hoạt động của chúng tôi.
          </p>
        </div>

        <Accordion type="single" collapsible className="w-full">
          {faqs.map((faq, index) => (
            <AccordionItem key={index} value={`item-${index}`} className="border-b border-neutral-200/70">
              <AccordionTrigger className="text-[14px] sm:text-[15px] font-medium text-neutral-900 hover:text-black py-4">
                {faq.q}
              </AccordionTrigger>
              <AccordionContent className="text-[13px] sm:text-[14px] text-neutral-600 leading-relaxed pb-4">
                {faq.a}
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </section>

      {/* SECTION 4: DMCA & LEGAL DISCLAIMER */}
      <section className="rounded-2xl bg-neutral-100/70 border border-neutral-200 p-6 sm:p-8 text-neutral-600 text-xs sm:text-[13px] leading-relaxed">
        <div className="flex items-start gap-3.5">
          <AlertCircle className="w-5 h-5 text-neutral-700 shrink-0 mt-0.5" />
          <div className="space-y-2">
            <h4 className="font-semibold text-neutral-900 text-sm sm:text-base">
              Tuyên bố miễn trừ trách nhiệm & Bản quyền (DMCA / Fair Use)
            </h4>
            <p>
              <strong>VideoNhanh</strong> là dịch vụ trực tuyến độc lập cung cấp giải pháp bóc tách liên kết và hỗ trợ sao lưu dữ liệu cá nhân phục vụ mục đích học tập, tham khảo và nghiên cứu phi thương mại.
            </p>
            <p>
              Chúng tôi <strong>hoàn toàn không lưu trữ, phân phối hay nhân bản</strong> bất kỳ tệp tin phương tiện nào trên hệ thống máy chủ. Mọi video, hình ảnh và âm thanh thuộc về bản quyền hợp pháp của chủ sở hữu tác phẩm và các nền tảng mạng xã hội tương ứng (TikTok, Meta, ByteDance, v.v.). Người dùng chịu hoàn toàn trách nhiệm về mục đích sử dụng các tệp tin đã tải theo pháp luật hiện hành.
            </p>
            <p className="text-neutral-500 text-[12px]">
              Nếu bạn là chủ sở hữu quyền tác giả và phát hiện có nội dung vi phạm hoặc cần yêu cầu gỡ bỏ, vui lòng gửi thông báo kèm bằng chứng sở hữu đến bộ phận pháp lý của chúng tôi tại <span className="font-mono text-neutral-800 underline">contact@videonhanh.com</span>.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
