"use client";

import React from "react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";

export function FaqSection() {
  return (
    <section className="w-full max-w-[800px] mx-auto px-6 py-14">
      <div className="text-center mb-10">
        <span className="text-[11px] font-semibold uppercase tracking-widest text-neutral-400 block mb-2">
          HỖ TRỢ NGƯỜI DÙNG
        </span>
        <h2 className="text-2xl sm:text-3xl font-semibold text-neutral-900">
          Câu Hỏi Thường Gặp (FAQs)
        </h2>
      </div>

      <Accordion type="single" collapsible className="w-full flex flex-col gap-3">
        <AccordionItem
          value="item-1"
          className="bg-white rounded-xl border border-neutral-200/80 px-5 overflow-hidden"
        >
          <AccordionTrigger className="text-[15px] font-medium text-neutral-900 hover:no-underline">
            Tải video TikTok tại VideoNhanh có bị dính ID hay logo người dùng không?
          </AccordionTrigger>
          <AccordionContent className="text-neutral-500 text-[14px] leading-relaxed pt-1">
            Hoàn toàn <strong>KHÔNG</strong>. Công cụ của chúng tôi trích xuất trực tiếp bản ghi nguyên bản từ máy chủ CDN, cho phép lấy video sạch 100% trước khi hệ thống ứng dụng gắn watermark và ID người sáng tạo.
          </AccordionContent>
        </AccordionItem>

        <AccordionItem
          value="item-2"
          className="bg-white rounded-xl border border-neutral-200/80 px-5 overflow-hidden"
        >
          <AccordionTrigger className="text-[15px] font-medium text-neutral-900 hover:no-underline">
            Làm thế nào để tải video Facebook ở chế độ riêng tư (Private Group)?
          </AccordionTrigger>
          <AccordionContent className="text-neutral-500 text-[14px] leading-relaxed pt-1">
            Với video Facebook riêng tư, bạn mở trang video trên trình duyệt máy tính, nhấn <code className="bg-neutral-100 px-1.5 py-0.5 rounded text-neutral-800 font-mono text-xs">Ctrl + U</code> (hoặc <code className="bg-neutral-100 px-1.5 py-0.5 rounded text-neutral-800 font-mono text-xs">Cmd + Option + U</code> trên Mac) để xem mã nguồn trang, sau đó sao chép toàn bộ mã nguồn dán vào tính năng hỗ trợ tải Facebook riêng tư của chúng tôi.
          </AccordionContent>
        </AccordionItem>

        <AccordionItem
          value="item-3"
          className="bg-white rounded-xl border border-neutral-200/80 px-5 overflow-hidden"
        >
          <AccordionTrigger className="text-[15px] font-medium text-neutral-900 hover:no-underline">
            Có giới hạn số lượng video tải mỗi ngày không? Có mất phí không?
          </AccordionTrigger>
          <AccordionContent className="text-neutral-500 text-[14px] leading-relaxed pt-1">
            VeloxVideo hoàn toàn <strong>miễn phí 100%</strong> và <strong>không giới hạn số lượt tải</strong>. Bạn có thể sử dụng bất kỳ lúc nào với tốc độ tối đa của đường truyền Internet mà không phải đăng ký gói trả phí nào.
          </AccordionContent>
        </AccordionItem>

        <AccordionItem
          value="item-4"
          className="bg-white rounded-xl border border-neutral-200/80 px-5 overflow-hidden"
        >
          <AccordionTrigger className="text-[15px] font-medium text-neutral-900 hover:no-underline">
            Có sử dụng được mượt mà trên iPhone (iOS) và Android không?
          </AccordionTrigger>
          <AccordionContent className="text-neutral-500 text-[14px] leading-relaxed pt-1">
            Có, giao diện tương thích hoàn hảo cho điện thoại di động. Trên iPhone (Safari), video tải về sẽ lưu trong ứng dụng Tệp (Files) hoặc cuộn Camera (Photos). Trên thiết bị Android, video sẽ nằm trong thư mục Download của bạn.
          </AccordionContent>
        </AccordionItem>
      </Accordion>
    </section>
  );
}
