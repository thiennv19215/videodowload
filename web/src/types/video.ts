export type VideoPlatform = "tiktok" | "facebook" | "youtube" | "douyin" | "generic" | "instagram";

export interface UserMetadata {
  id?: string;
  username?: string;
  display_name?: string;
  avatar_url?: string | null;
  profile_url?: string | null;
  bio?: string;
  verified?: boolean | null;
  followers?: number | null;
  following?: number | null;
  total_likes?: number | null;
}

export interface EngagementMetadata {
  views?: number | null;
  likes?: number | null;
  comments?: number | null;
  shares?: number | null;
  favorites?: number | null;
  downloads?: number | null;
}

export interface MediaFormat {
  label: string;
  type: "video" | "audio" | string;
  ext: string;
  filesize?: number | null;
  download_url: string;
  stream_url: string;
  direct_url?: string | null;
  is_direct?: boolean;
  format_id?: string;
  height?: number | null;
  has_video: boolean;
  has_audio: boolean;
}

export interface VideoExtractResult {
  video_id: string;
  webpage_url: string;
  title: string;
  caption?: string;
  description?: string;
  content?: string;
  hashtags?: string[];
  mentions?: string[];
  tags?: string[];
  user?: UserMetadata;
  thumbnail?: string | null;
  duration?: number | null;
  published_at?: string | null;
  source?: string;
  platform: VideoPlatform;
  provider: string;
  author: string;
  views?: number | null;
  engagement?: EngagementMetadata;
  download_url: string;
  stream_url: string;
  formats: MediaFormat[];
  execution_time_ms?: number;
}

export interface ExtractErrorDetail {
  code?: string;
  message?: string;
  detail?: string;
  request_id?: string;
  fields?: Array<{
    field: string;
    message: string;
    type?: string;
  }>;
}
