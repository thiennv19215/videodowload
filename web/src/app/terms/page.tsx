import React from "react";
import Link from "next/link";
import { Header } from "@/components/header";
import { Footer } from "@/components/footer";
import { ArrowLeft, ShieldCheck, FileText } from "lucide-react";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Điều Khoản Dịch Vụ | VideoNhanh",
  description: "Điều khoản sử dụng dịch vụ bóc tách và hỗ trợ tải video VideoNhanh.",
};

export default function TermsPage() {
  return (
    <div className="min-h-screen flex flex-col bg-[#f9f9f9] text-[#09090b] font-sans antialiased selection:bg-neutral-900 selection:text-white">
      <Header />

      <main className="w-full flex-1 max-w-[860px] mx-auto px-4 sm:px-6 pt-24 sm:pt-28 pb-16">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs sm:text-[13px] font-medium text-neutral-500 hover:text-black mb-6 transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Quay lại trang chủ</span>
        </Link>

        <div className="bg-white rounded-3xl p-6 sm:p-10 border border-neutral-200/80 shadow-[0_4px_24px_rgba(0,0,0,0.03)] space-y-8">
          <div className="border-b border-neutral-100 pb-6">
            <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-neutral-100 text-neutral-800 text-xs font-medium mb-3">
              <FileText className="w-3.5 h-3.5" />
              <span>Chính sách sử dụng</span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-neutral-900 mb-2">
              Điều Khoản Dịch Vụ (Terms of Service)
            </h1>
            <p className="text-neutral-400 text-xs sm:text-sm">
              Cập nhật lần cuối: Tháng 9, 2026
            </p>
          </div>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              1. Chấp thuận các điều khoản
            </h2>
            <p>
              Khi truy cập và sử dụng dịch vụ tại <strong>VideoNhanh</strong>, bạn xác nhận đã đọc, hiểu rõ và đồng ý tuân thủ toàn bộ các quy định tại văn bản này. Nếu không đồng ý với bất kỳ điều khoản nào, vui lòng ngừng sử dụng dịch vụ ngay lập tức.
            </p>
          </section>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              2. Bản chất dịch vụ & Giới hạn trách nhiệm
            </h2>
            <p>
              VideoNhanh là một công cụ tiện ích trực tuyến độc lập, hỗ trợ phân tích liên kết và dẫn nguồn tệp tin đa phương tiện công khai trực tiếp từ các nền tảng mạng xã hội (TikTok, Douyin, Facebook, Instagram...).
            </p>
            <p>
              Dịch vụ được cung cấp nhằm mục đích phục vụ nhu cầu <strong>học tập, nghiên cứu và sao lưu dữ liệu cá nhân phi thương mại (Fair Use)</strong>. Bạn cam kết không sử dụng dịch vụ vào các hành vi vi phạm pháp luật hoặc xâm phạm quyền lợi hợp pháp của bên thứ ba.
            </p>
          </section>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              3. Quyền sở hữu trí tuệ & Nguyên tắc Zero-Storage
            </h2>
            <p>
              VideoNhanh <strong>hoàn toàn không sở hữu, không lưu trữ và không lưu trữ bản sao</strong> của bất kỳ nội dung nào trên hệ thống máy chủ. Mọi video, hình ảnh và âm thanh đều thuộc về bản quyền của tác giả gốc và nền tảng nguồn tương ứng.
            </p>
            <p>
              Người dùng tự chịu trách nhiệm pháp lý cao nhất đối với việc sử dụng, chia sẻ hay xuất bản lại các tệp tin đã tải về máy cá nhân.
            </p>
          </section>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              4. Quy trình xử lý vi phạm bản quyền (DMCA Notice)
            </h2>
            <p>
              Chúng tôi luôn tôn trọng luật bản quyền số DMCA và quyền tác giả. Nếu phát hiện liên kết trên hệ thống liên quan đến tác phẩm của bạn và có yêu cầu chặn bóc tách, vui lòng gửi email tới:
            </p>
            <div className="bg-neutral-50 p-3 rounded-xl border border-neutral-200/60 font-mono text-xs text-neutral-800">
              contact@videonhanh.com
            </div>
            <p className="text-xs text-neutral-500">
              Yêu cầu hợp lệ cần có đường dẫn cụ thể, bằng chứng chứng minh quyền sở hữu và chữ ký điện tử xác nhận.
            </p>
          </section>
        </div>
      </main>

      <Footer />
    </div>
  );
}
