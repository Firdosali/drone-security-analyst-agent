export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export type Severity = "low" | "medium" | "high" | "critical";
export type AlertStatus = "open" | "acknowledged" | "resolved";
export type ObservationSource = "florence2" | "simulated";

export interface VideoRead {
  id: string;
  filename: string;
  storage_path: string;
  source_type: string;
  status: string;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface ProcessingJob {
  id: string;
  status: string;
  progress_percent: number;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface VideoDetail extends VideoRead {
  frame_count: number;
  event_count: number;
  alert_count: number;
  latest_job: ProcessingJob | null;
}

export interface FrameRead {
  id: string;
  video_id: string;
  frame_number: number;
  timestamp_utc: string;
  video_timestamp_seconds: number;
  image_path: string;
  width: number | null;
  height: number | null;
  created_at: string;
}

export interface EventRead {
  id: string;
  video_id: string | null;
  frame_id: string | null;
  event_type: string;
  object_type: string | null;
  description: string;
  confidence: number | null;
  occurred_at: string;
  location_label: string | null;
  attributes: Record<string, unknown>;
  source_type: string | null;
  created_at: string;
}

export interface AlertRead {
  id: string;
  event_id: string | null;
  severity: Severity;
  rule_id: string;
  title: string;
  message: string;
  status: AlertStatus;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  created_at: string;
}

export interface TelemetryRead {
  id: string;
  drone_id: string;
  recorded_at: string;
  latitude: number | null;
  longitude: number | null;
  altitude_m: number | null;
  speed_mps: number | null;
  heading_deg: number | null;
  battery_percent: number | null;
  flight_status: string | null;
  camera_status: string | null;
  gps_status: string | null;
  simulated: boolean;
  location_label: string | null;
  created_at: string;
}

export interface TelemetryReplayResponse {
  count: number;
  drone_id: string | null;
  first_recorded_at: string | null;
  last_recorded_at: string | null;
  all_simulated: boolean;
  records: TelemetryRead[];
}

export interface TelemetryRejection {
  row: number;
  reason: string;
}

export interface TelemetryIngestResponse {
  source_format: "csv" | "json" | "mqtt";
  received: number;
  accepted: number;
  duplicates: number;
  rejected: number;
  all_simulated: boolean;
  records: TelemetryRead[];
  rejections: TelemetryRejection[];
}

export interface ProcessingSummary {
  job_id: string;
  job_status: string;
  requested_mode: string;
  observation_mode: string;
  fallback_reason: string | null;
  duration_seconds: number | null;
  frame_count: number;
  event_count: number;
  alert_count: number;
  manifest_path: string | null;
  model_info: Record<string, unknown>;
  processing_seconds: number;
}

export interface VideoUploadResponse {
  video: VideoDetail;
  processing: ProcessingSummary;
}

export type EvidenceKind =
  | "event"
  | "alert"
  | "video"
  | "frame"
  | "telemetry"
  | "rule"
  | "summary";

export interface EvidenceItem {
  kind: EvidenceKind;
  id: string;
  occurred_at: string | null;
  description: string;
  source_type: string | null;
  simulated: boolean | null;
  video_id: string | null;
  metadata: Record<string, unknown>;
}

export interface AgentAnswer {
  conversation_id: string;
  message_id: string;
  answer: string;
  generation_mode: "llm" | "template";
  llm_used: boolean;
  model: string | null;
  llm_fallback_reason: string | null;
  intent: string;
  tools_used: string[];
  evidence: EvidenceItem[];
  assumptions: string[];
  missing_information: string[];
  needs_clarification: boolean;
  context: Record<string, unknown>;
}

export interface AgentMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface AgentConversation {
  id: string;
  user_id: string | null;
  title: string | null;
  context: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  message_count: number | null;
  messages?: AgentMessage[];
}

export interface VideoSummaryResponse {
  video_id: string;
  filename: string;
  title: string;
  summary: string;
  observation_mode: string | null;
  fallback_reason: string | null;
  source_types: string[];
  simulated: boolean;
  frame_count: number;
  event_count: number;
  alert_count: number;
  object_counts: Record<string, number>;
  first_event_at: string | null;
  last_event_at: string | null;
  telemetry_count: number;
  telemetry_coverage: string | null;
  evidence: EvidenceItem[];
  missing_information: string[];
  generated_by: string;
}

export interface AgentQueryPayload {
  question: string;
  conversation_id?: string;
  video_id?: string;
  user_id?: string;
  llm_mode?: "auto" | "ollama" | "template";
}

export interface UploadOptions {
  visionMode: "auto" | "florence2" | "demo";
  intervalSeconds?: number;
  maxFrames?: number;
  locationLabel?: string;
  droneId?: string;
}
