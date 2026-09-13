"use client";

import React from "react";
import Link from "next/link";
import { Zap, LogIn } from "lucide-react";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

export function Header() {
  const handleLoginClick = () => {
    toast.info("Tính năng đăng nhập tài khoản đang được phát triển");
  };

  return (
    <header className="fixed top-0 left-0 right-0 w-full z-50 bg-[#f9f9f9]/90 backdrop-blur-md border-b border-black/[0.06]">
      <div className="h-14 sm:h-16 max-w-[1140px] mx-auto px-4 sm:px-6 flex items-center justify-between gap-3">
        <Link href="/" className="flex items-center gap-2 sm:gap-2.5 group">
          <div className="w-7 h-7 sm:w-8 sm:h-8 rounded-full bg-black flex items-center justify-center text-white shadow-sm transition-transform group-hover:scale-105 shrink-0">
            <Zap className="w-3.5 h-3.5 sm:w-4 sm:h-4 fill-white" />
          </div>
          <span className="font-semibold text-[16px] sm:text-[17px] tracking-tight text-black">
            VideoNhanh
          </span>
        </Link>

        <div className="flex items-center gap-2 sm:gap-3">
          <Button
            onClick={handleLoginClick}
            variant="default"
            size="sm"
            className="text-[12px] sm:text-[13px] font-medium h-8 sm:h-9 px-3.5 sm:px-4 rounded-full bg-black hover:bg-neutral-800 text-white cursor-pointer shadow-sm transition-all flex items-center gap-1.5"
          >
            <LogIn className="w-3 h-3 sm:w-3.5 sm:h-3.5" />
            <span>Đăng Nhập</span>
          </Button>
        </div>
      </div>
    </header>
  );
}
