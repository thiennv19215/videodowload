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

export const MOCK_DEMO_RESULT: VideoExtractResult = {
  video_id: "VLX-8921B",
  webpage_url: "https://www.tiktok.com/@creative_creator/video/73910294829104",
  title: "Bí quyết quay thước phim Cinematic ban đêm bằng điện thoại cực nghệ thuật [Trend 2025]",
  thumbnail: "https://images.unsplash.com/photo-1574717024653-61fd2cf4d44d?q=80&w=1200&auto=format&fit=crop",
  duration: 108,
  source: "TikTok",
  platform: "tiktok",
  provider: "tiktok",
  author: "@cinematic_vietnam",
  views: 1420000,
  engagement: {
    views: 1420000,
    likes: 245000,
    comments: 3200,
    shares: 18400,
  },
  user: {
    username: "cinematic_vietnam",
    display_name: "Cinematic Creator VN",
  },
  download_url: "#",
  stream_url: "#",
  formats: [
    {
      format_id: "hd-1080p",
      label: "1080p Full HD (Không Logo)",
      type: "video",
      ext: "mp4",
      height: 1080,
      filesize: 44879052,
      has_video: true,
      has_audio: true,
      download_url: "#",
      stream_url: "#",
    },
    {
      format_id: "uhd-4k",
      label: "2160p 4K UHD (Sắc nét nhất)",
      type: "video",
      ext: "mp4",
      height: 2160,
      filesize: 124151398,
      has_video: true,
      has_audio: true,
      download_url: "#",
      stream_url: "#",
    },
    {
      format_id: "audio-320k",
      label: "Âm Thanh Hi-Res 320kbps (Lossless)",
      type: "audio",
      ext: "mp3",
      height: null,
      filesize: 4404019,
      has_video: false,
      has_audio: true,
      download_url: "#",
      stream_url: "#",
    },
    {
      format_id: "sd-720p",
      label: "720p HD Tiết kiệm dung lượng",
      type: "video",
      ext: "mp4",
      height: 720,
      filesize: 22020096,
      has_video: true,
      has_audio: true,
      download_url: "#",
      stream_url: "#",
    },
  ],
};

export async function extractVideo(url: string): Promise<VideoExtractResult> {
  const backendBase =
    process.env.NEXT_PUBLIC_API_BASE_URL !== undefined && process.env.NEXT_PUBLIC_API_BASE_URL !== ""
      ? process.env.NEXT_PUBLIC_API_BASE_URL
      : (typeof window !== "undefined" ? "" : "http://localhost:8001");
  
  try {
    const res = await fetch(`${backendBase}/api/extract`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      const message = errorData?.detail?.message || errorData?.detail || `Lỗi máy chủ (${res.status})`;
      throw new Error(message);
    }

    const data: VideoExtractResult = await res.json();
    return data;
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : "Không thể kết nối đến máy chủ";
    // If backend is not running, return mock demo result if user is testing with mock or empty
    if (message.includes("Failed to fetch") || message.includes("ECONNREFUSED") || message.includes("NetworkError")) {
      console.warn("Backend unavailable, using fallback preview dataset for testing UI:", message);
      return {
        ...MOCK_DEMO_RESULT,
        webpage_url: url || MOCK_DEMO_RESULT.webpage_url,
      };
    }
    throw new Error(message);
  }
}
