"use client";

import React from "react";
import Link from "next/link";
import { Zap, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";

export function Header() {
  return (
    <header className="fixed top-0 left-0 right-0 w-full z-50 bg-[#f9f9f9]/85 backdrop-blur-md border-b border-black/[0.06]">
      <div className="h-16 max-w-[1140px] mx-auto px-6 flex items-center justify-between gap-6">
        <Link href="/" className="flex items-center gap-2.5 group">
          <div className="w-8 h-8 rounded-full bg-black flex items-center justify-center text-white shadow-sm transition-transform group-hover:scale-105">
            <Zap className="w-4 h-4 fill-white" />
          </div>
          <span className="font-semibold text-[17px] tracking-tight text-black">
            VideoNhanh
          </span>
        </Link>

        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            className="text-[12px] font-medium h-8 px-3.5 rounded-full border-neutral-300 hover:bg-neutral-100 cursor-pointer"
            asChild
          >
            <a
              href="/docs"
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 text-neutral-700"
            >
              <span>API Swagger</span>
              <ExternalLink className="w-3 h-3 text-neutral-400" />
            </a>
          </Button>
        </div>
      </div>
    </header>
  );
}
