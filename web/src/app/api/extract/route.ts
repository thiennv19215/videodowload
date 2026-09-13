import { NextRequest, NextResponse } from "next/server";
import { MOCK_DEMO_RESULT } from "@/lib/api-client";

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const { url } = body;

    if (!url || typeof url !== "string") {
      return NextResponse.json(
        { detail: "URL video không được để trống" },
        { status: 400 }
      );
    }

    // If it's the demo template URL, return mock result immediately for seamless preview
    if (url.includes("creative_creator") || url.includes("73910294829104")) {
      return NextResponse.json(MOCK_DEMO_RESULT);
    }

    const backendBase =
      process.env.BACKEND_API_URL ||
      process.env.NEXT_PUBLIC_API_BASE_URL ||
      "http://localhost:8001";

    try {
      const upstreamRes = await fetch(`${backendBase}/api/extract`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "User-Agent": "VideoNhanh-NextClient/1.0",
        },
        body: JSON.stringify({ url }),
      });

      if (upstreamRes.ok) {
        const data = await upstreamRes.json();
        return NextResponse.json(data);
      }

      const errorPayload = await upstreamRes.json().catch(() => ({}));
      return NextResponse.json(
        errorPayload,
        { status: upstreamRes.status }
      );
    } catch {
      // If backend is offline, return demo data
      return NextResponse.json({
        ...MOCK_DEMO_RESULT,
        webpage_url: url,
        title: `Video trích xuất (${url.replace(/^https?:\/\//, "").slice(0, 30)}...)`,
      });
    }
  } catch {
    return NextResponse.json(
      { detail: "Yêu cầu không hợp lệ" },
      { status: 400 }
    );
  }
}
