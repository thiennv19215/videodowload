import { MediaFormat, VideoExtractResult, VideoPlatform } from "@/types/video";

export interface ApiValidationField {
  field: string;
  message: string;
  type?: string;
}

export interface ApiErrorOptions {
  status?: number;
  code?: string;
  requestId?: string;
  retryAfter?: number;
  fields?: ApiValidationField[];
}

export class ApiError extends Error {
  readonly status?: number;
  readonly code: string;
  readonly requestId?: string;
  readonly retryAfter?: number;
  readonly fields: ApiValidationField[];

  constructor(message: string, options: ApiErrorOptions = {}) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code || "request_failed";
    this.requestId = options.requestId;
    this.retryAfter = options.retryAfter;
    this.fields = options.fields || [];
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isMediaFormat(value: unknown): value is MediaFormat {
  return isRecord(value)
    && typeof value.label === "string"
    && typeof value.type === "string"
    && typeof value.ext === "string"
    && typeof value.download_url === "string"
    && typeof value.stream_url === "string"
    && typeof value.has_video === "boolean"
    && typeof value.has_audio === "boolean";
}

function isVideoExtractResult(value: unknown): value is VideoExtractResult {
  return isRecord(value)
    && typeof value.video_id === "string"
    && typeof value.webpage_url === "string"
    && typeof value.title === "string"
    && typeof value.platform === "string"
    && typeof value.provider === "string"
    && typeof value.author === "string"
    && typeof value.download_url === "string"
    && typeof value.stream_url === "string"
    && Array.isArray(value.formats)
    && value.formats.every(isMediaFormat);
}

function getDetail(payload: unknown): unknown {
  return isRecord(payload) && "detail" in payload ? payload.detail : payload;
}

function getValidationFields(detail: unknown): ApiValidationField[] {
  if (isRecord(detail) && Array.isArray(detail.fields)) {
    return detail.fields.flatMap((field) => {
      if (!isRecord(field)) return [];
      const rawField = typeof field.field === "string" ? field.field : "request";
      const rawMessage = typeof field.message === "string" ? field.message : "Giá trị không hợp lệ";
      return [{
        field: rawField.replace(/^body\./, ""),
        message: rawMessage.replace(/^Value error,\s*/i, ""),
        type: typeof field.type === "string" ? field.type : undefined,
      }];
    });
  }

  if (Array.isArray(detail)) {
    return detail.flatMap((field) => {
      if (!isRecord(field)) return [];
      const location = Array.isArray(field.loc) ? field.loc.filter((part) => part !== "body") : [];
      const rawMessage = typeof field.msg === "string" ? field.msg : "Giá trị không hợp lệ";
      return [{
        field: location.map(String).join(".") || "request",
        message: rawMessage.replace(/^Value error,\s*/i, ""),
        type: typeof field.type === "string" ? field.type : undefined,
      }];
    });
  }

  return [];
}

function fallbackMessage(status?: number, code?: string): string {
  if (code === "network_error") {
    return "Không thể kết nối đến máy chủ. Vui lòng thử lại sau.";
  }
  if (code === "validation_error" || status === 422) {
    return "Đường link hoặc dữ liệu gửi lên chưa hợp lệ. Vui lòng kiểm tra lại.";
  }
  if (code === "rate_limited" || status === 429) {
    return "Bạn gửi quá nhiều yêu cầu. Vui lòng thử lại sau ít giây.";
  }
  if (code === "rate_limit_unavailable" || code === "service_unavailable") {
    return "Dịch vụ đang tạm thời bận. Vui lòng thử lại sau.";
  }
  if (code === "upstream_timeout" || status === 408 || status === 504) {
    return "Nguồn video phản hồi quá lâu. Vui lòng thử lại sau.";
  }
  if (code === "upstream_error" || status === 502 || status === 503) {
    return "Nguồn video đang tạm thời không phản hồi. Vui lòng thử lại sau.";
  }
  if (code === "internal_error" || status === 500) {
    return "Máy chủ gặp lỗi ngoài dự kiến. Vui lòng thử lại sau.";
  }
  if (code === "unauthorized" || code === "forbidden" || status === 401 || status === 403) {
    return "Yêu cầu không được phép thực hiện.";
  }
  if (code === "not_found" || status === 404) {
    return "Không tìm thấy video hoặc link đã hết hạn.";
  }
  if (code === "payload_too_large" || status === 413) {
    return "Video vượt quá giới hạn dung lượng cho phép.";
  }
  return "Không thể xử lý yêu cầu này. Vui lòng thử lại.";
}

function userMessage(detail: unknown, status?: number, code?: string): string {
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  const message = isRecord(detail) && typeof detail.message === "string" ? detail.message.trim() : "";
  if (!message) return fallbackMessage(status, code);

  if (code === "extract_failed" || code === "invalid_response" || code === "internal_error" || code === "rate_limit_unavailable") {
    return fallbackMessage(status, code);
  }
  return message;
}

function createApiError(response: Response, payload: unknown): ApiError {
  const detail = getDetail(payload);
  const detailRecord = isRecord(detail) ? detail : undefined;
  const status = response.status;
  const code = typeof detailRecord?.code === "string" ? detailRecord.code : undefined;
  const requestIdFromBody = typeof detailRecord?.request_id === "string" ? detailRecord.request_id : undefined;
  const requestId = response.headers.get("X-Request-ID") || requestIdFromBody || undefined;
  const retryAfterHeader = Number(response.headers.get("Retry-After"));
  const retryAfter = Number.isFinite(retryAfterHeader) && retryAfterHeader > 0 ? retryAfterHeader : undefined;

  return new ApiError(userMessage(detail, status, code), {
    status,
    code: code || (status === 422 ? "validation_error" : "request_failed"),
    requestId,
    retryAfter,
    fields: getValidationFields(detail),
  });
}

async function readPayload(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return undefined;
  }
}

export function isValidHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") && Boolean(parsed.hostname);
  } catch {
    return false;
  }
}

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
  const backendBase = (process.env.NEXT_PUBLIC_API_BASE_URL || "").trim().replace(/\/$/, "");
  const startTime = typeof performance !== "undefined" ? performance.now() : Date.now();
  const controller = typeof AbortController !== "undefined" ? new AbortController() : undefined;
  const timeoutId = controller ? setTimeout(() => controller.abort(), 90000) : undefined;

  let response: Response;
  try {
    response = await fetch(`${backendBase}/api/extract`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
      signal: controller?.signal,
    });
  } catch (error: unknown) {
    if (error instanceof Error && error.name === "AbortError") {
      throw new ApiError("Máy chủ phản hồi quá lâu. Vui lòng thử lại sau.", {
        status: 408,
        code: "request_timeout",
      });
    }
    throw new ApiError(fallbackMessage(undefined, "network_error"), { code: "network_error" });
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
  }

  const payload = await readPayload(response);
  if (!response.ok) {
    throw createApiError(response, payload);
  }

  if (!isVideoExtractResult(payload)) {
    throw new ApiError("Máy chủ trả về dữ liệu không hợp lệ. Vui lòng thử lại sau.", {
      status: response.status,
      code: "invalid_response",
      requestId: response.headers.get("X-Request-ID") || undefined,
    });
  }

  const data = payload as unknown as VideoExtractResult;
  const endTime = typeof performance !== "undefined" ? performance.now() : Date.now();
  data.execution_time_ms = Math.max(1, Math.round(endTime - startTime));
  return data;
}
