import {
  AlertTriangle,
  Bot,
  Check,
  Copy,
  ExternalLink,
  FileSearch,
  Loader2,
  Send,
  Sparkles,
  User,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { agentQuery, getConversation } from "../../lib/api";
import { fmtDateTime, shortId, timeAgo, titleCase } from "../../lib/format";
import type { AgentAnswer, EvidenceItem } from "../../lib/types";
import { EmptyState, Notice, Spinner } from "../ui/primitives";

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  answer?: AgentAnswer;
  evidenceIds?: string[];
  intent?: string;
  tools?: string[];
  generationMode?: string;
  fallbackReason?: string | null;
  llmUsed?: boolean;
  needsClarification?: boolean;
}

const GENERAL_PROMPTS = [
  "Summarize today's patrol.",
  "What suspicious activity occurred near the main gate?",
  "Show high-priority alerts.",
  "Which vehicles were detected?",
  "Summarize the latest video.",
];

const VIDEO_PROMPTS = [
  "Summarize this video.",
  "When was the person first detected?",
  "Which vehicles were detected?",
  "Why was the loitering alert generated?",
  "Was the same object observed in multiple frames?",
];

function evidenceLink(item: EvidenceItem): string | null {
  switch (item.kind) {
    case "event":
      return `/events?focus=${item.id}`;
    case "alert":
      return `/alerts?focus=${item.id}`;
    case "video":
      return `/videos/${item.id}`;
    case "frame":
      return item.video_id ? `/videos/${item.video_id}?frame=${item.id}` : null;
    case "telemetry":
      return "/telemetry";
    default:
      return null;
  }
}

function EvidenceCard({ item }: { item: EvidenceItem }) {
  const link = evidenceLink(item);
  const body = (
    <div className="flex items-start gap-2.5 rounded-lg border border-line/80 bg-hull/60 px-3 py-2 transition-colors hover:border-line-bright">
      <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded border border-line-bright/60 bg-panel text-mist">
        <FileSearch size={12} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-signal/80">{item.kind}</span>
          <span className="mono text-[9.5px] text-mist/55">{shortId(item.id, 8)}</span>
          {item.simulated ? (
            <span className="rounded border border-amber/25 bg-amber/10 px-1 text-[8.5px] uppercase tracking-[0.06em] text-amber">
              simulated
            </span>
          ) : item.source_type ? (
            <span className="rounded border border-signal/20 bg-signal/5 px-1 text-[8.5px] uppercase tracking-[0.06em] text-signal/80">
              {item.source_type}
            </span>
          ) : null}
        </div>
        <p className="mt-0.5 line-clamp-2 text-[11.5px] leading-snug text-frost/85">{item.description}</p>
        <p className="mono mt-0.5 text-[9.5px] text-mist/50">{fmtDateTime(item.occurred_at)}</p>
      </div>
      {link ? <ExternalLink size={11} className="mt-1 shrink-0 text-mist/35" /> : null}
    </div>
  );
  return link ? (
    <Link to={link} className="block">
      {body}
    </Link>
  ) : (
    body
  );
}

function AssistantTurn({ turn }: { turn: ChatTurn }) {
  const [copied, setCopied] = useState(false);
  const answer = turn.answer;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(turn.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="flex gap-2.5">
      <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg border border-signal/25 bg-signal/10 text-signal">
        <Bot size={14} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold text-frost/90">Security Analyst</span>
          <span className="text-[9.5px] text-mist/45">{timeAgo(turn.createdAt)}</span>
          {turn.intent ? <span className="chip">{titleCase(turn.intent)}</span> : null}
          {turn.llmUsed ? (
            <span className="inline-flex items-center gap-1 rounded border border-signal/25 bg-signal/10 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.06em] text-signal">
              <Sparkles size={9} /> Local LLM
            </span>
          ) : turn.generationMode === "template" ? (
            <span className="rounded border border-line-bright bg-panel px-1.5 py-0.5 text-[9px] uppercase tracking-[0.06em] text-mist">
              Deterministic template
            </span>
          ) : null}
          {turn.needsClarification ? (
            <span className="rounded border border-amber/25 bg-amber/10 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.06em] text-amber">
              clarification
            </span>
          ) : null}
        </div>

        <div className="whitespace-pre-wrap break-words rounded-xl rounded-tl-sm border border-line/80 bg-panel/80 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-frost/90">
          {turn.content}
        </div>

        {answer?.llm_fallback_reason && !answer.llm_used ? (
          <div className="mt-2">
            <Notice tone="warning" title="Template answer — local model unavailable">
              {answer.llm_fallback_reason}
            </Notice>
          </div>
        ) : null}

        {answer?.evidence?.length ? (
          <div className="mt-2 space-y-1.5">
            <p className="text-[9px] font-semibold uppercase tracking-[0.16em] text-mist/55">
              Supporting records · {answer.evidence.length}
            </p>
            {answer.evidence.slice(0, 8).map((item) => (
              <EvidenceCard key={`${item.kind}-${item.id}`} item={item} />
            ))}
          </div>
        ) : turn.evidenceIds?.length ? (
          <div className="mt-2 flex flex-wrap gap-1">
            <span className="text-[9px] uppercase tracking-[0.12em] text-mist/50">Evidence IDs</span>
            {turn.evidenceIds.slice(0, 6).map((id) => (
              <span key={id} className="mono rounded bg-hull px-1 py-0.5 text-[9px] text-mist/60">
                {shortId(id, 8)}
              </span>
            ))}
          </div>
        ) : null}

        {answer && (answer.assumptions.length > 0 || answer.missing_information.length > 0) ? (
          <details className="mt-2 rounded-lg border border-line/60 bg-hull/40 px-3 py-1.5 text-[10.5px] text-mist/75">
            <summary className="cursor-pointer select-none text-[9.5px] uppercase tracking-[0.12em] text-mist/60">
              Reasoning notes · {answer.assumptions.length + answer.missing_information.length}
            </summary>
            <div className="mt-1.5 space-y-1">
              {answer.assumptions.map((assumption, index) => (
                <p key={`a-${index}`}>
                  <span className="text-signal/70">Assumption:</span> {assumption}
                </p>
              ))}
              {answer.missing_information.map((missing, index) => (
                <p key={`m-${index}`}>
                  <span className="text-amber/80">Unavailable:</span> {missing}
                </p>
              ))}
            </div>
          </details>
        ) : null}

        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[9px] text-mist/40">
          {turn.tools?.length ? <span className="mono">tools: {turn.tools.join(" · ")}</span> : null}
          <button type="button" onClick={copy} className="inline-flex items-center gap-1 hover:text-mist/80">
            {copied ? <Check size={10} /> : <Copy size={10} />}
            {copied ? "copied" : "copy answer"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function AnalystChat({
  videoId,
  initialConversationId,
  onConversationChange,
  heightClass = "h-[min(62vh,620px)]",
  emptyHint,
}: {
  videoId?: string;
  initialConversationId?: string;
  onConversationChange?: (conversationId: string) => void;
  heightClass?: string;
  emptyHint?: string;
}) {
  const [conversationId, setConversationId] = useState<string | null>(initialConversationId ?? null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(Boolean(initialConversationId));
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!initialConversationId) return;
    let active = true;
    setLoadingHistory(true);
    getConversation(initialConversationId)
      .then((conversation) => {
        if (!active) return;
        const loaded: ChatTurn[] = (conversation.messages ?? []).map((message) => {
          const metadata = message.metadata_json ?? {};
          return {
            id: message.id,
            role: message.role,
            content: message.content,
            createdAt: message.created_at,
            intent: typeof metadata.intent === "string" ? metadata.intent : undefined,
            tools: Array.isArray(metadata.tools_used) ? (metadata.tools_used as string[]) : undefined,
            generationMode:
              typeof metadata.generation_mode === "string" ? metadata.generation_mode : undefined,
            fallbackReason:
              typeof metadata.llm_fallback_reason === "string" ? metadata.llm_fallback_reason : null,
            llmUsed: metadata.llm_used === true,
            evidenceIds: Array.isArray(metadata.evidence_ids)
              ? (metadata.evidence_ids as string[])
              : undefined,
          };
        });
        setTurns(loaded);
        setConversationId(initialConversationId);
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load conversation");
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [turns, sending]);

  const send = async (question: string) => {
    const trimmed = question.trim();
    if (!trimmed || sending) return;
    setError(null);
    setSending(true);
    setInput("");
    const pendingId = `pending-${Date.now()}`;
    setTurns((current) => [
      ...current,
      { id: pendingId, role: "user", content: trimmed, createdAt: new Date().toISOString() },
    ]);

    try {
      const answer = await agentQuery({
        question: trimmed,
        conversation_id: conversationId ?? undefined,
        video_id: videoId,
      });
      setConversationId(answer.conversation_id);
      onConversationChange?.(answer.conversation_id);
      setTurns((current) => [
        ...current,
        {
          id: answer.message_id,
          role: "assistant",
          content: answer.answer,
          createdAt: new Date().toISOString(),
          answer,
          intent: answer.intent,
          tools: answer.tools_used,
          generationMode: answer.generation_mode,
          fallbackReason: answer.llm_fallback_reason,
          llmUsed: answer.llm_used,
          needsClarification: answer.needs_clarification,
        },
      ]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The analyst request failed");
    } finally {
      setSending(false);
    }
  };

  const prompts = videoId ? VIDEO_PROMPTS : GENERAL_PROMPTS;
  const showWelcome = turns.length === 0 && !loadingHistory;

  return (
    <div className="flex min-h-0 flex-col">
      <div ref={scrollRef} className={`min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 ${heightClass}`}>
        {loadingHistory ? (
          <div className="flex h-full items-center justify-center gap-2 text-[12px] text-mist">
            <Spinner /> Loading conversation…
          </div>
        ) : showWelcome ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            <span className="grid h-12 w-12 place-items-center rounded-2xl border border-signal/25 bg-signal/[0.07] text-signal">
              <Sparkles size={20} />
            </span>
            <div>
              <p className="text-[14px] font-semibold text-frost">Ask the security analyst</p>
              <p className="mx-auto mt-1 max-w-md text-[11.5px] leading-relaxed text-mist/75">
                {emptyHint ??
                  "Questions are answered only from stored videos, events, alerts and telemetry. Every answer cites the records it used."}
              </p>
            </div>
            <div className="mt-1 flex max-w-xl flex-wrap justify-center gap-1.5">
              {prompts.slice(0, 4).map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  className="rounded-full border border-line-bright/70 bg-hull/60 px-2.5 py-1 text-[10.5px] text-mist transition-colors hover:border-signal/40 hover:text-frost"
                  onClick={() => void send(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          turns.map((turn) =>
            turn.role === "user" ? (
              <div key={turn.id} className="flex justify-end gap-2.5">
                <div className="max-w-[86%]">
                  <div className="mb-1 flex items-center justify-end gap-2 text-[9px] text-mist/45">
                    <span>{timeAgo(turn.createdAt)}</span>
                    <span className="text-[10.5px] font-medium text-frost/70">You</span>
                  </div>
                  <div className="whitespace-pre-wrap rounded-xl rounded-tr-sm border border-signal/20 bg-signal/[0.07] px-3.5 py-2.5 text-[12.5px] leading-relaxed text-frost">
                    {turn.content}
                  </div>
                </div>
                <span className="mt-4 grid h-7 w-7 shrink-0 place-items-center rounded-lg border border-line-bright bg-panel text-mist">
                  <User size={13} />
                </span>
              </div>
            ) : (
              <AssistantTurn key={turn.id} turn={turn} />
            ),
          )
        )}

        {sending ? (
          <div className="flex items-center gap-2 pl-9 text-[11.5px] text-mist/70">
            <Loader2 size={13} className="animate-spin text-signal" />
            Retrieving records and composing a grounded answer…
          </div>
        ) : null}
      </div>

      {error ? (
        <div className="border-t border-danger/20 bg-danger/[0.05] px-4 py-2">
          <p className="flex items-start gap-1.5 text-[11px] text-danger/90">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" /> {error}
          </p>
        </div>
      ) : null}

      <div className="border-t border-line/80 p-3">
        <div className="mb-2 flex flex-wrap gap-1.5">
          {prompts.slice(0, 3).map((prompt) => (
            <button
              key={prompt}
              type="button"
              disabled={sending}
              onClick={() => void send(prompt)}
              className="rounded-full border border-line/80 bg-hull/50 px-2 py-0.5 text-[9.5px] text-mist/80 transition-colors hover:border-signal/35 hover:text-frost disabled:opacity-40"
            >
              {prompt}
            </button>
          ))}
        </div>
        <div className="flex items-end gap-2">
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void send(input);
              }
            }}
            rows={2}
            placeholder="Ask about detections, alerts, telemetry or a patrol video…"
            className="input h-auto min-h-[42px] resize-none py-2.5 leading-snug"
            disabled={sending}
          />
          <button
            type="button"
            className="btn btn-primary h-[42px] px-3"
            disabled={sending || !input.trim()}
            onClick={() => void send(input)}
            aria-label="Send question"
          >
            {sending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
          </button>
        </div>
        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1 text-[9px] text-mist/45">
          <span>Grounded in stored records · no external model keys required</span>
          <span className="mono">
            {conversationId ? `conv ${shortId(conversationId, 8)}` : "new conversation"}
          </span>
        </div>
      </div>
    </div>
  );
}

export function ChatEmptyState() {
  return (
    <EmptyState
      icon={Bot}
      title="No conversation selected"
      description="Start a new analysis or open a previous investigation from the session list."
    />
  );
}
