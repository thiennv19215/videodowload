import React from "react";
import Link from "next/link";
import { Header } from "@/components/header";
import { Footer } from "@/components/footer";
import { ArrowLeft, ShieldCheck, Lock } from "lucide-react";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Chính Sách Bảo Mật | VideoNhanh",
  description: "Chính sách bảo vệ dữ liệu và quyền riêng tư của người dùng tại VideoNhanh.",
};

export default function PrivacyPage() {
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
              <Lock className="w-3.5 h-3.5" />
              <span>Bảo vệ quyền riêng tư</span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-neutral-900 mb-2">
              Chính Sách Quyền Riêng Tư (Privacy Policy)
            </h1>
            <p className="text-neutral-400 text-xs sm:text-sm">
              Cập nhật lần cuối: Tháng 9, 2026
            </p>
          </div>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              1. Nguyên tắc cốt lõi: Bảo vệ thông tin tuyệt đối
            </h2>
            <p>
              VideoNhanh cam kết tôn trọng và bảo vệ tối đa quyền riêng tư của người sử dụng. Chúng tôi thiết kế hệ thống theo định hướng <strong>tối giản dữ liệu thu thập (Data Minimization)</strong>.
            </p>
          </section>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              2. Dữ liệu xử lý trong phiên làm việc
            </h2>
            <p>
              Khi bạn dán một liên kết video vào hệ thống:
            </p>
            <ul className="list-disc list-inside space-y-1 text-neutral-600 pl-2">
              <li>Đường dẫn URL chỉ được phân tích để nhận diện ID video và truy xuất định dạng nguồn.</li>
              <li>Tệp tin video được chuyển tiếp qua luồng dữ liệu RAM với token ngắn hạn và không lưu lại bất kỳ bản sao nào trên đĩa cứng máy chủ.</li>
              <li>Chúng tôi <strong>không yêu cầu đăng ký họ tên, email hay số điện thoại</strong> để sử dụng công cụ tải video cơ bản.</li>
            </ul>
          </section>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              3. Cookies và Dịch vụ Phân tích
            </h2>
            <p>
              Trang web có thể sử dụng các cookie kỹ thuật cần thiết để duy trì phiên làm việc và giao diện người dùng. Chúng tôi không sử dụng cookie theo dõi chéo nhằm mục đích xây dựng hồ sơ định danh cá nhân trái phép.
            </p>
          </section>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              4. Bảo mật truyền thông tin (SSL/TLS)
            </h2>
            <p>
              Mọi kết nối giữa trình duyệt của bạn và máy chủ VideoNhanh đều được mã hóa bằng giao thức bảo mật tiêu chuẩn ngành <strong>HTTPS (TLS/SSL)</strong>, giúp ngăn ngừa can thiệp từ bên thứ ba trên đường truyền mạng.
            </p>
          </section>

          <section className="space-y-3 text-sm text-neutral-600 leading-relaxed">
            <h2 className="text-base font-semibold text-neutral-900">
              5. Liên hệ với bộ phận phụ trách dữ liệu
            </h2>
            <p>
              Nếu bạn có bất kỳ câu hỏi nào liên quan đến cách thức xử lý dữ liệu hoặc quyền riêng tư, vui lòng gửi thư cho chúng tôi:
            </p>
            <div className="bg-neutral-50 p-3 rounded-xl border border-neutral-200/60 font-mono text-xs text-neutral-800">
              privacy@videonhanh.com
            </div>
          </section>
        </div>
      </main>

      <Footer />
    </div>
  );
}
