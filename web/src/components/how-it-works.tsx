import React from "react";

export function HowItWorks() {
  return (
    <section className="w-full max-w-[1140px] mx-auto px-6 py-16">
      <div className="bg-white rounded-3xl p-8 sm:p-12 border border-neutral-200/80 shadow-[0_2px_16px_rgba(0,0,0,0.03)]">
        <div className="text-center max-w-xl mx-auto mb-12">
          <span className="text-[11px] font-semibold uppercase tracking-widest text-neutral-400 block mb-2">
            QUY TRÌNH TINH GỌN
          </span>
          <h2 className="text-2xl sm:text-3xl font-semibold text-neutral-900">
            3 Bước Đơn Giản Để Tải Video
          </h2>
          <p className="text-[14px] text-neutral-500 mt-2">
            Không cần cài đặt, không cần đăng ký tài khoản.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
          {/* Step 1 */}
          <div className="flex flex-col items-center text-center p-4">
            <div className="w-10 h-10 rounded-full bg-black text-white flex items-center justify-center font-semibold text-[14px] mb-4 shadow-sm">
              1
            </div>
            <h3 className="font-semibold text-[16px] text-neutral-900 mb-2">
              Sao Chép Liên Kết
            </h3>
            <p className="text-[13px] text-neutral-500 leading-relaxed">
              Mở TikTok, YouTube hoặc Facebook. Nhấn nút <strong>Chia sẻ</strong> và chọn <strong>Sao chép liên kết</strong> của video bạn cần tải.
            </p>
          </div>

          {/* Step 2 */}
          <div className="flex flex-col items-center text-center p-4">
            <div className="w-10 h-10 rounded-full bg-black text-white flex items-center justify-center font-semibold text-[14px] mb-4 shadow-sm">
              2
            </div>
            <h3 className="font-semibold text-[16px] text-neutral-900 mb-2">
              Dán Vào VideoNhanh
            </h3>
            <p className="text-[13px] text-neutral-500 leading-relaxed">
              Dán đường dẫn vào ô tìm kiếm ở đầu trang rồi nhấn nút <strong>Tải Ngay</strong> để hệ thống trích xuất đường dẫn sạch.
            </p>
          </div>

          {/* Step 3 */}
          <div className="flex flex-col items-center text-center p-4">
            <div className="w-10 h-10 rounded-full bg-black text-white flex items-center justify-center font-semibold text-[14px] mb-4 shadow-sm">
              3
            </div>
            <h3 className="font-semibold text-[16px] text-neutral-900 mb-2">
              Lưu Về Thiết Bị
            </h3>
            <p className="text-[13px] text-neutral-500 leading-relaxed">
              Chọn định dạng phù hợp (Full HD, 4K, hoặc MP3) và lưu về máy. Toàn bộ tiến trình chỉ mất vỏn vẹn 3 giây.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
