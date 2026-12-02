import {
  ArrowUpRight,
  CheckCircle2,
  Film,
  FileVideo,
  Info,
  RefreshCw,
  ScanEye,
  UploadCloud,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { SourceBadge, VideoStatusBadge } from "../components/ui/Badges";
import {
  ErrorState,
  KeyValue,
  LoadingRows,
  Notice,
  Panel,
  PanelHeader,
  StatCard,
} from "../components/ui/primitives";
import { useAsync, useInterval } from "../hooks/useAsync";
import {
  getVideo,
  getVideoSummary,
  listEvents,
  listVideos,
  uploadVideo,
} from "../lib/api";
import {
  fmtDuration,
  fmtNumber,
  humanBytes,
  shortId,
  timeAgo,
} from "../lib/format";
import type { UploadOptions, VideoUploadResponse } from "../lib/types";

const ACCEPTED = [".mp4", ".mov", ".mkv", ".avi", ".webm"];

export function VideosPage() {
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const videos = useAsync((signal) => listVideos({ page, pageSize: 25 }, signal), [page]);

  const processing = (videos.data?.items ?? []).some((video) => video.status === "processing");
  useInterval(videos.reload, processing ? 4000 : null);

  const [file, setFile] = useState<File | null>(null);
  const [mode, setMode] = useState<UploadOptions["visionMode"]>("demo");
  const [intervalSeconds, setIntervalSeconds] = useState(2);
  const [maxFrames, setMaxFrames] = useState(120);
  const [locationLabel, setLocationLabel] = useState("main gate");
  const [droneId, setDroneId] = useState("SIM-DRONE-01");
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState<VideoUploadResponse | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const chooseFile = (candidate: File | null) => {
    if (!candidate) return;
    const lower = candidate.name.toLowerCase();
    if (!ACCEPTED.some((extension) => lower.endsWith(extension))) {
      setUploadError(`Unsupported format. Allowed: ${ACCEPTED.join(", ")}`);
      return;
    }
    setUploadError(null);
    setResult(null);
    setFile(candidate);
  };

  const submit = async () => {
    if (!file || uploading) return;
    setUploading(true);
    setUploadError(null);
    setResult(null);
    setProgress(0);
    try {
      const response = await uploadVideo(
        file,
        {
          visionMode: mode,
          intervalSeconds,
          maxFrames,
          locationLabel: locationLabel.trim() || undefined,
          droneId: droneId.trim() || undefined,
        },
        (percent) => setProgress(percent),
      );
      setResult(response);
      setFile(null);
      setProgress(null);
      videos.reload();
      setSelectedId(response.video.id);
    } catch (reason) {
      setUploadError(reason instanceof Error ? reason.message : "Upload failed");
      setProgress(null);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">Video intelligence</p>
          <h2 className="mt-1 text-[19px] font-semibold tracking-tight text-frost">Patrol ingestion</h2>
          <p className="mt-0.5 text-[11.5px] text-mist/75">
            Upload footage, sample frames with PyAV and run Florence-2 or the deterministic demo provider.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="mono text-[9.5px] uppercase tracking-[0.1em] text-mist/45">
            {processing ? "processing poll · 4s" : "idle"}
          </span>
          <button type="button" className="btn" onClick={videos.reload} disabled={videos.loading}>
            <RefreshCw size={13} className={videos.loading ? "animate-spin" : ""} /> Refresh
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Panel className="xl:col-span-5">
          <PanelHeader
            icon={UploadCloud}
            title="Ingest new footage"
            subtitle="MP4, MOV, MKV, AVI or WEBM · processed synchronously"
          />
          <div className="space-y-3 p-4">
            <div
              role="button"
              tabIndex={0}
              onClick={() => inputRef.current?.click()}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") inputRef.current?.click();
              }}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                chooseFile(event.dataTransfer.files?.[0] ?? null);
              }}
              className={`relative flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed px-4 py-7 text-center transition-colors ${
                dragging
                  ? "border-signal/70 bg-signal/[0.06]"
                  : "border-line-bright/70 bg-hull/40 hover:border-signal/40 hover:bg-hull/70"
              }`}
            >
              <span className="grid h-10 w-10 place-items-center rounded-xl border border-signal/25 bg-signal/[0.07] text-signal">
                <FileVideo size={18} />
              </span>
              {file ? (
                <>
                  <p className="max-w-full truncate text-[12px] font-medium text-frost">{file.name}</p>
                  <p className="mono text-[10px] uppercase tracking-[0.08em] text-mist/60">
                    {humanBytes(file.size)} · ready to analyze
                  </p>
                  <button
                    type="button"
                    className="btn btn-sm absolute right-2 top-2"
                    onClick={(event) => {
                      event.stopPropagation();
                      setFile(null);
                      setResult(null);
                    }}
                    aria-label="Remove selected file"
                  >
                    <X size={11} />
                  </button>
                </>
              ) : (
                <>
                  <p className="text-[12px] font-medium text-frost/90">Drop patrol footage here</p>
                  <p className="text-[10.5px] text-mist/60">or click to browse local files</p>
                </>
              )}
              <input
                ref={inputRef}
                type="file"
                accept={ACCEPTED.join(",")}
                className="hidden"
                onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="field-label" htmlFor="vision-mode">Vision provider</label>
                <select
                  id="vision-mode"
                  className="input"
                  value={mode}
                  onChange={(event) => setMode(event.target.value as UploadOptions["visionMode"])}
                >
                  <option value="demo">Demo (simulated)</option>
                  <option value="florence2">Florence-2 (requires torch)</option>
                  <option value="auto">Auto fallback</option>
                </select>
              </div>
              <div>
                <label className="field-label" htmlFor="interval">Frame interval (s)</label>
                <input
                  id="interval"
                  className="input"
                  type="number"
                  min={0.5}
                  max={600}
                  step={0.5}
                  value={intervalSeconds}
                  onChange={(event) => setIntervalSeconds(Number(event.target.value) || 2)}
                />
              </div>
              <div>
                <label className="field-label" htmlFor="location">Scene label</label>
                <input
                  id="location"
                  className="input"
                  value={locationLabel}
                  maxLength={255}
                  placeholder="main gate"
                  onChange={(event) => setLocationLabel(event.target.value)}
                />
              </div>
              <div>
                <label className="field-label" htmlFor="drone">Drone ID</label>
                <input
                  id="drone"
                  className="input"
                  value={droneId}
                  maxLength={100}
                  placeholder="SIM-DRONE-01"
                  onChange={(event) => setDroneId(event.target.value)}
                />
              </div>
              <div>
                <label className="field-label" htmlFor="maxframes">Max frames</label>
                <input
                  id="maxframes"
                  className="input"
                  type="number"
                  min={1}
                  max={5000}
                  value={maxFrames}
                  onChange={(event) => setMaxFrames(Number(event.target.value) || 120)}
                />
              </div>
              <div className="flex items-end">
                <button
                  type="button"
                  className="btn btn-primary w-full"
                  disabled={!file || uploading}
                  onClick={() => void submit()}
                >
                  {uploading ? "Analyzing…" : "Upload & analyze"}
                </button>
              </div>
            </div>

            <p className="flex items-start gap-1.5 text-[10px] leading-relaxed text-mist/50">
              <Info size={11} className="mt-0.5 shrink-0" />
              Demo mode never presents simulated observations as Florence-2 output. The scene label is
              operator metadata used by restricted-zone rules, not inferred geolocation.
            </p>

            {progress !== null ? (
              <div>
                <div className="mb-1 flex items-center justify-between text-[10px] text-mist/70">
                  <span>{progress >= 100 ? "Upload complete · analyzing sampled frames…" : "Uploading footage"}</span>
                  <span className="mono">{progress}%</span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-hull">
                  <div
                    className={`h-full rounded-full bg-signal transition-[width] duration-200 ${progress >= 100 ? "animate-pulse" : ""}`}
                    style={{ width: `${Math.max(progress, 4)}%` }}
                  />
                </div>
              </div>
            ) : null}

            {uploadError ? <Notice tone="danger" title="Upload failed">{uploadError}</Notice> : null}

            {result ? (
              <Notice tone="success" title="Processing complete">
                <div className="space-y-1">
                  <p>
                    {result.video.filename}: {result.processing.frame_count} frames ·{" "}
                    {result.processing.event_count} events · {result.processing.alert_count} alerts in{" "}
                    {result.processing.processing_seconds}s.
                  </p>
                  <p className="flex items-center gap-1.5">
                    <SourceBadge
                      source={result.processing.observation_mode === "simulated" ? "simulated" : "florence2"}
                      simulated={result.processing.observation_mode === "simulated"}
                    />
                    {result.processing.fallback_reason ? (
                      <span className="text-[10.5px] text-amber/90">{result.processing.fallback_reason}</span>
                    ) : null}
                  </p>
                  <Link to={`/videos/${result.video.id}`} className="btn btn-sm mt-1">
                    Open investigation <ArrowUpRight size={11} />
                  </Link>
                </div>
              </Notice>
            ) : null}
          </div>
        </Panel>

        <div className="space-y-4 xl:col-span-7">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <StatCard
              label="Patrol videos"
              value={fmtNumber(videos.data?.total ?? null)}
              hint="All ingested footage"
              icon={Film}
              loading={videos.loading}
              unavailable={!videos.data}
            />
            <StatCard
              label="Completed"
              value={fmtNumber(
                (videos.data?.items ?? []).filter((video) =>
                  ["completed", "completed_with_fallback"].includes(video.status),
                ).length,
              )}
              hint="On this page"
              icon={CheckCircle2}
              tone="ok"
              loading={videos.loading}
            />
            <StatCard
              label="With fallback"
              value={fmtNumber(
                (videos.data?.items ?? []).filter((video) => video.status === "completed_with_fallback").length,
              )}
              hint="Demo substitution"
              icon={ScanEye}
              tone="amber"
              loading={videos.loading}
            />
            <StatCard
              label="Failed"
              value={fmtNumber((videos.data?.items ?? []).filter((video) => video.status === "failed").length)}
              hint="Processing errors"
              icon={X}
              tone="danger"
              loading={videos.loading}
            />
          </div>

          <Panel>
            <PanelHeader icon={Film} title="Patrol library" subtitle="Select a video to inspect its evidence" />
            {videos.loading ? (
              <LoadingRows rows={6} />
            ) : videos.error ? (
              <ErrorState message={videos.error} onRetry={videos.reload} />
            ) : (videos.data?.items.length ?? 0) === 0 ? (
              <div className="p-6 text-center">
                <p className="text-[12.5px] text-frost/85">No videos processed yet</p>
                <p className="mt-1 text-[11px] text-mist/65">
                  Upload a patrol clip on the left. A generated test clip is available via{" "}
                  <span className="mono text-signal/80">scripts/make_test_video.py</span>.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="table-shell min-w-[680px]">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Status</th>
                      <th>Duration</th>
                      <th>Created</th>
                      <th>Mode</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {(videos.data?.items ?? []).map((video) => (
                      <tr
                        key={video.id}
                        className={`cursor-pointer ${selectedId === video.id ? "bg-signal/[0.05]" : ""}`}
                        onClick={() => setSelectedId(video.id)}
                      >
                        <td>
                          <div className="flex items-center gap-2">
                            <span className="grid h-7 w-8 shrink-0 place-items-center rounded border border-line-bright/60 bg-hull text-signal/70">
                              <Film size={12} />
                            </span>
                            <div className="min-w-0">
                              <p className="max-w-[190px] truncate text-[11.5px] font-medium text-frost/90">
                                {video.filename}
                              </p>
                              <p className="mono text-[9px] text-mist/45">{shortId(video.id)}</p>
                            </div>
                          </div>
                        </td>
                        <td><VideoStatusBadge status={video.status} /></td>
                        <td className="mono text-[10.5px] text-mist/80">{fmtDuration(video.duration_seconds)}</td>
                        <td className="text-[10.5px] text-mist/70">{timeAgo(video.created_at)}</td>
                        <td className="text-[10.5px] text-mist/70">
                          {String(video.metadata_json.observation_mode ?? "—")}
                        </td>
                        <td>
                          <Link
                            to={`/videos/${video.id}`}
                            className="btn btn-sm btn-ghost"
                            onClick={(event) => event.stopPropagation()}
                          >
                            Open <ArrowUpRight size={11} />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {videos.data && videos.data.pages > 1 ? (
              <div className="flex items-center justify-between border-t border-line/70 px-3 py-2">
                <span className="mono text-[10px] text-mist/60">
                  page {videos.data.page} / {videos.data.pages}
                </span>
                <div className="flex gap-1.5">
                  <button type="button" className="btn btn-sm" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>
                    Prev
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={page >= videos.data.pages}
                    onClick={() => setPage((value) => value + 1)}
                  >
                    Next
                  </button>
                </div>
              </div>
            ) : null}
          </Panel>
        </div>
      </div>

      {selectedId ? <SelectedVideoPanel videoId={selectedId} onClose={() => setSelectedId(null)} /> : null}
    </div>
  );
}

function SelectedVideoPanel({ videoId, onClose }: { videoId: string; onClose: () => void }) {
  const detail = useAsync(async (signal) => {
    const [video, summary, events] = await Promise.all([
      getVideo(videoId, signal),
      getVideoSummary(videoId, signal),
      listEvents({ videoId, pageSize: 5 }, signal),
    ]);
    return { video, summary, events };
  }, [videoId]);

  return (
    <Panel>
      <PanelHeader
        icon={ScanEye}
        title="Selected patrol"
        subtitle={detail.data?.video.filename ?? "Loading video evidence…"}
        actions={
          <>
            <Link to={`/videos/${videoId}`} className="btn btn-sm btn-primary">
              Full investigation <ArrowUpRight size={11} />
            </Link>
            <button type="button" className="btn btn-sm" onClick={onClose}>Close</button>
          </>
        }
      />
      {detail.loading ? (
        <LoadingRows rows={3} />
      ) : detail.error || !detail.data ? (
        <ErrorState message={detail.error ?? "Video not found"} onRetry={detail.reload} compact />
      ) : (
        <div className="grid grid-cols-1 gap-4 p-4 lg:grid-cols-3">
          <div className="space-y-3">
            <dl className="grid grid-cols-2 gap-3">
              <KeyValue label="Status" value={<VideoStatusBadge status={detail.data.video.status} />} />
              <KeyValue label="Duration" value={fmtDuration(detail.data.video.duration_seconds)} />
              <KeyValue label="Frames" value={fmtNumber(detail.data.video.frame_count)} mono />
              <KeyValue label="Events" value={fmtNumber(detail.data.video.event_count)} mono />
              <KeyValue label="Alerts" value={fmtNumber(detail.data.video.alert_count)} mono />
              <KeyValue
                label="Drone"
                value={String(detail.data.video.metadata_json.drone_id ?? "—")}
                mono
              />
            </dl>
            <div className="flex items-center gap-2">
              <SourceBadge
                source={detail.data.summary.observation_mode}
                simulated={detail.data.summary.simulated}
              />
              <span className="text-[10px] text-mist/55">
                {detail.data.summary.source_types.join(", ") || "no events"}
              </span>
            </div>
          </div>
          <div className="lg:col-span-2">
            <p className="mb-1 text-[9px] font-semibold uppercase tracking-[0.16em] text-mist/55">
              Backend patrol summary
            </p>
            <p className="whitespace-pre-wrap text-[11.5px] leading-relaxed text-frost/80">
              {detail.data.summary.summary}
            </p>
          </div>
        </div>
      )}
    </Panel>
  );
}
