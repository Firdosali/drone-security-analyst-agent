import type {
  AgentAnswer,
  AgentConversation,
  AgentQueryPayload,
  AlertRead,
  AlertStatus,
  EventRead,
  FrameRead,
  Page,
  Severity,
  TelemetryRead,
  TelemetryReplayResponse,
  UploadOptions,
  VideoDetail,
  VideoRead,
  VideoSummaryResponse,
  VideoUploadResponse,
} from "./types";

const ENV_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").trim();
export const API_BASE = ENV_BASE.replace(/\/+$/, "");

type QueryValue = string | number | boolean | null | undefined;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null || value === "") continue;
    params.set(key, String(value));
  }
  const suffix = params.size ? `?${params.toString()}` : "";
  return `${API_BASE}${path}${suffix}`;
}

function describeDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((entry) => {
        if (entry && typeof entry === "object") {
          const item = entry as { loc?: unknown[]; msg?: string };
          const location = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
          return `${location ? `${location}: ` : ""}${item.msg ?? "invalid value"}`;
        }
        return String(entry);
      })
      .filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  if (detail && typeof detail === "object") {
    const record = detail as Record<string, unknown>;
    if (typeof record.message === "string") return record.message;
    if (record.message) return String(record.message);
  }
  return fallback;
}

async function request<T>(path: string, init?: RequestInit & { query?: Record<string, QueryValue> }): Promise<T> {
  const { query, ...options } = init ?? {};
  const response = await fetch(buildUrl(path, query), {
    ...options,
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers ?? {}),
    },
  });
  if (!response.ok) {
    let detail: unknown;
    try {
      const body = (await response.json()) as { detail?: unknown };
      detail = body.detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(
      response.status,
      describeDetail(detail, response.statusText || `Request failed (${response.status})`),
      detail,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function frameImageUrl(frameId: string): string {
  return `${API_BASE}/api/v1/frames/${frameId}/image`;
}

export function videoMediaUrl(videoId: string): string {
  return `${API_BASE}/api/v1/videos/${videoId}/media`;
}

// ---------------------------------------------------------------------------
// Health, videos, frames
// ---------------------------------------------------------------------------

export function getHealth(signal?: AbortSignal) {
  return request<{ status: string; service: string }>("/health", { signal });
}

export function listVideos(params: { page?: number; pageSize?: number; status?: string } = {}, signal?: AbortSignal) {
  return request<Page<VideoRead>>("/api/v1/videos", {
    signal,
    query: { page: params.page ?? 1, page_size: params.pageSize ?? 20, status: params.status },
  });
}

export function getVideo(videoId: string, signal?: AbortSignal) {
  return request<VideoDetail>(`/api/v1/videos/${videoId}`, { signal });
}

export function listVideoFrames(videoId: string, page = 1, pageSize = 60, signal?: AbortSignal) {
  return request<Page<FrameRead>>(`/api/v1/videos/${videoId}/frames`, {
    signal,
    query: { page, page_size: pageSize },
  });
}

export function getVideoSummary(videoId: string, signal?: AbortSignal) {
  return request<VideoSummaryResponse>(`/api/v1/videos/${videoId}/summary`, { signal });
}

// ---------------------------------------------------------------------------
// Events and alerts
// ---------------------------------------------------------------------------

export interface EventFilters {
  page?: number;
  pageSize?: number;
  startTime?: string;
  endTime?: string;
  objectType?: string;
  eventType?: string;
  videoId?: string;
  source?: string;
  location?: string;
}

export function listEvents(filters: EventFilters = {}, signal?: AbortSignal) {
  return request<Page<EventRead>>("/api/v1/events", {
    signal,
    query: {
      page: filters.page ?? 1,
      page_size: filters.pageSize ?? 25,
      start_time: filters.startTime,
      end_time: filters.endTime,
      object_type: filters.objectType,
      event_type: filters.eventType,
      video_id: filters.videoId,
      source: filters.source,
      location_label: filters.location,
    },
  });
}

export function getEvent(eventId: string, signal?: AbortSignal) {
  return request<EventRead>(`/api/v1/events/${eventId}`, { signal });
}

export interface AlertFilters {
  page?: number;
  pageSize?: number;
  severity?: Severity | "";
  status?: AlertStatus | "";
  ruleId?: string;
  videoId?: string;
}

export function listAlerts(filters: AlertFilters = {}, signal?: AbortSignal) {
  return request<Page<AlertRead>>("/api/v1/alerts", {
    signal,
    query: {
      page: filters.page ?? 1,
      page_size: filters.pageSize ?? 25,
      severity: filters.severity || undefined,
      status: filters.status || undefined,
      rule_id: filters.ruleId || undefined,
      video_id: filters.videoId,
    },
  });
}

export function getAlert(alertId: string, signal?: AbortSignal) {
  return request<AlertRead>(`/api/v1/alerts/${alertId}`, { signal });
}

export function acknowledgeAlert(alertId: string) {
  return request<AlertRead>(`/api/v1/alerts/${alertId}/acknowledge`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

// ---------------------------------------------------------------------------
// Telemetry
// ---------------------------------------------------------------------------

export function listTelemetry(
  params: { droneId?: string; startTime?: string; endTime?: string; page?: number; pageSize?: number } = {},
  signal?: AbortSignal,
) {
  return request<Page<TelemetryRead>>("/api/v1/telemetry", {
    signal,
    query: {
      drone_id: params.droneId,
      start_time: params.startTime,
      end_time: params.endTime,
      page: params.page ?? 1,
      page_size: params.pageSize ?? 50,
    },
  });
}

export function replayTelemetry(
  body: { droneId?: string; startTime?: string; endTime?: string; limit?: number } = {},
  signal?: AbortSignal,
) {
  return request<TelemetryReplayResponse>("/api/v1/telemetry/replay", {
    signal,
    method: "POST",
    body: JSON.stringify({
      drone_id: body.droneId || null,
      start_time: body.startTime || null,
      end_time: body.endTime || null,
      limit: body.limit ?? 1000,
    }),
  });
}

export async function uploadTelemetryFile(file: File, signal?: AbortSignal) {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch(buildUrl("/api/v1/telemetry/upload"), {
    method: "POST",
    body: form,
    signal,
  });
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = ((await response.json()) as { detail?: unknown }).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(response.status, describeDetail(detail, "Telemetry upload failed"), detail);
  }
  return (await response.json()) as import("./types").TelemetryIngestResponse;
}

// ---------------------------------------------------------------------------
// Video upload with progress (XHR supports upload progress; fetch does not)
// ---------------------------------------------------------------------------

export function uploadVideo(
  file: File,
  options: UploadOptions,
  onProgress?: (percent: number) => void,
  signal?: AbortSignal,
): Promise<VideoUploadResponse> {
  const params = new URLSearchParams({ vision_mode: options.visionMode });
  if (options.intervalSeconds) params.set("interval_seconds", String(options.intervalSeconds));
  if (options.maxFrames) params.set("max_frames", String(options.maxFrames));
  if (options.locationLabel) params.set("location_label", options.locationLabel);
  if (options.droneId) params.set("drone_id", options.droneId);

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", buildUrl(`/api/v1/videos?${params.toString()}`));
    xhr.responseType = "json";
    xhr.timeout = 15 * 60 * 1000;

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(xhr.response as VideoUploadResponse);
        return;
      }
      const detail = (xhr.response as { detail?: unknown } | null)?.detail;
      reject(new ApiError(xhr.status, describeDetail(detail, `Upload failed (${xhr.status})`), detail));
    };
    xhr.onerror = () => reject(new ApiError(0, "Upload failed: the backend could not be reached"));
    xhr.ontimeout = () => reject(new ApiError(0, "Upload timed out while the backend processed the video"));
    xhr.onabort = () => reject(new ApiError(0, "Upload cancelled"));

    if (signal) {
      if (signal.aborted) {
        xhr.abort();
        return;
      }
      signal.addEventListener("abort", () => xhr.abort(), { once: true });
    }

    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

// ---------------------------------------------------------------------------
// Security analyst agent
// ---------------------------------------------------------------------------

export function agentQuery(payload: AgentQueryPayload, signal?: AbortSignal) {
  return request<AgentAnswer>("/api/v1/agent/query", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function createConversation(
  payload: { title?: string; video_id?: string; user_id?: string },
  signal?: AbortSignal,
) {
  return request<AgentConversation>("/api/v1/agent/conversations", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function listConversations(
  params: { page?: number; pageSize?: number } = {},
  signal?: AbortSignal,
) {
  return request<Page<AgentConversation>>("/api/v1/agent/conversations", {
    signal,
    query: { page: params.page ?? 1, page_size: params.pageSize ?? 20 },
  });
}

export function getConversation(conversationId: string, signal?: AbortSignal) {
  return request<AgentConversation>(`/api/v1/agent/conversations/${conversationId}`, {
    signal,
    query: { message_limit: 100 },
  });
}
