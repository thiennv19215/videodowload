import { VideoExtractResult, VideoPlatform } from "@/types/video";

export function detectPlatform(url: string): VideoPlatform {
  const u = url.toLowerCase();
  if (u.includes("tiktok.com") || u.includes("douyin.com")) {
    return u.includes("douyin.com") ? "douyin" : "tiktok";
  }
  if (u.includes("facebook.com") || u.includes("fb.watch") || u.includes("fb.com")) {
    return "facebook";
  }
  if (u.includes("youtube.com") || u.includes("youtu.be")) {
    return "youtube";
  }
  if (u.includes("instagram.com")) {
    return "instagram";
  }
  return "generic";
}

export function formatDuration(seconds?: number | null): string {
  if (!seconds || seconds <= 0) return "00:00";
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  const hours = Math.floor(mins / 60);
  if (hours > 0) {
    const remMins = mins % 60;
    return `${hours}:${remMins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  }
  return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
}

export function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "Không rõ dung lượng";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unitIndex = 0;
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024;
    unitIndex++;
  }
  return `${value.toFixed(1)} ${units[unitIndex]}`;
}

export async function extractVideo(url: string): Promise<VideoExtractResult> {
  // Keep the production static build same-origin. Split local development can
  // set NEXT_PUBLIC_API_BASE_URL=http://localhost:8001 in web/.env.local.
  const backendBase = (process.env.NEXT_PUBLIC_API_BASE_URL || "").trim().replace(/\/$/, "");

  const startTime = typeof performance !== "undefined" ? performance.now() : Date.now();

  try {
    const res = await fetch(`${backendBase}/api/extract`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      const detail = errorData?.detail;
      const message =
        (typeof detail === "object" && detail?.message) ||
        (typeof detail === "string" && detail) ||
        `Lỗi máy chủ (${res.status})`;
      throw new Error(message);
    }

    const data: VideoExtractResult = await res.json();
    const endTime = typeof performance !== "undefined" ? performance.now() : Date.now();
    data.execution_time_ms = Math.max(1, Math.round(endTime - startTime));
    return data;
  } catch (err: unknown) {
    if (err instanceof TypeError) {
      throw new Error("Không thể kết nối đến máy chủ. Vui lòng kiểm tra service backend đang chạy.");
    }
    throw new Error(err instanceof Error ? err.message : "Không thể kết nối đến máy chủ");
  }
}
