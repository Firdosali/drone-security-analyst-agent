import { Bot, MessageSquarePlus, MessagesSquare, RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";
import { AnalystChat } from "../components/chat/AnalystChat";
import {
  EmptyState,
  ErrorState,
  LoadingRows,
  Notice,
  Panel,
  PanelHeader,
} from "../components/ui/primitives";
import { useAsync } from "../hooks/useAsync";
import { listConversations } from "../lib/api";
import { shortId, timeAgo } from "../lib/format";

export function AnalystPage() {
  const conversations = useAsync((signal) => listConversations({ pageSize: 40 }, signal), []);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [sessionKey, setSessionKey] = useState(0);

  const openConversation = (id: string) => {
    setSelectedId(id);
    setSessionKey((key) => key + 1);
  };

  const newAnalysis = () => {
    setSelectedId(null);
    setSessionKey((key) => key + 1);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">Grounded investigation</p>
          <h2 className="mt-1 text-[19px] font-semibold tracking-tight text-frost">AI security analyst</h2>
          <p className="mt-0.5 text-[11.5px] text-mist/75">
            LangGraph tool calls over stored videos, events, alerts and telemetry. Every answer cites its
            evidence.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="mono text-[9.5px] uppercase tracking-[0.1em] text-mist/45">
            {conversations.data ? `${conversations.data.total} sessions` : "loading sessions"}
          </span>
          <button
            type="button"
            className="btn"
            onClick={conversations.reload}
            disabled={conversations.loading}
          >
            <RefreshCw size={13} className={conversations.loading ? "animate-spin" : ""} /> Refresh
          </button>
          <button type="button" className="btn btn-primary" onClick={newAnalysis}>
            <MessageSquarePlus size={13} /> New analysis
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="space-y-4 xl:col-span-4">
          <Panel>
            <PanelHeader
              icon={MessagesSquare}
              title="Investigation sessions"
              subtitle="Conversation memory across follow-ups"
            />
            {conversations.loading ? (
              <LoadingRows rows={6} />
            ) : conversations.error ? (
              <ErrorState message={conversations.error} onRetry={conversations.reload} compact />
            ) : (conversations.data?.items.length ?? 0) === 0 ? (
              <EmptyState
                icon={MessagesSquare}
                title="No stored sessions"
                description="Start a new analysis. Conversations and their evidence links persist in PostgreSQL."
                compact
              />
            ) : (
              <ul className="max-h-[430px] divide-y divide-line/50 overflow-y-auto">
                {(conversations.data?.items ?? []).map((conversation) => {
                  const active = selectedId === conversation.id;
                  return (
                    <li key={conversation.id}>
                      <button
                        type="button"
                        onClick={() => openConversation(conversation.id)}
                        className={`w-full px-3.5 py-2.5 text-left transition-colors ${
                          active ? "bg-signal/[0.07]" : "hover:bg-white/[0.025]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <p className={`truncate text-[11.5px] font-medium ${active ? "text-signal" : "text-frost/90"}`}>
                            {conversation.title?.trim() || `Investigation ${shortId(conversation.id, 8)}`}
                          </p>
                          <span className="mono shrink-0 text-[9px] text-mist/40">
                            {timeAgo(conversation.updated_at)}
                          </span>
                        </div>
                        <div className="mt-0.5 flex items-center gap-2 text-[9.5px] text-mist/50">
                          <span className="mono">{shortId(conversation.id, 8)}</span>
                          <span>·</span>
                          <span>{conversation.message_count ?? 0} messages</span>
                          {conversation.context && "video_id" in conversation.context ? (
                            <>
                              <span>·</span>
                              <span className="text-signal/60">video scoped</span>
                            </>
                          ) : null}
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>

          <Panel>
            <div className="flex items-start gap-2.5 p-4">
              <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg border border-signal/25 bg-signal/10 text-signal">
                <Sparkles size={13} />
              </span>
              <div>
                <p className="text-[12px] font-medium text-frost/90">How answers are grounded</p>
                <ul className="mt-1.5 space-y-1 text-[10.5px] leading-relaxed text-mist/70">
                  <li>· The agent retrieves records through backend tools before composing a reply.</li>
                  <li>· Filters that return nothing are reported as empty, never filled in.</li>
                  <li>· Simulated detections and telemetry carry explicit labels.</li>
                  <li>· If the local Ollama model is offline, a deterministic template answer is used and the fallback reason is shown.</li>
                </ul>
              </div>
            </div>
          </Panel>

          <Notice tone="info" title="Data boundary">
            Requests stay on this machine. No hosted LLM key is required; answers are built from your local
            PostgreSQL records.
          </Notice>
        </div>

        <Panel className="xl:col-span-8">
          <PanelHeader
            icon={Bot}
            title={selectedId ? `Session ${shortId(selectedId, 8)}` : "New analysis"}
            subtitle={
              selectedId
                ? "Loaded from stored conversation history"
                : "Ask a question to create a new persisted session"
            }
            actions={
              selectedId ? (
                <button type="button" className="btn btn-sm" onClick={newAnalysis}>
                  <MessageSquarePlus size={11} /> New
                </button>
              ) : null
            }
          />
          <AnalystChat
            key={sessionKey}
            initialConversationId={selectedId ?? undefined}
            onConversationChange={() => conversations.reload()}
            heightClass="h-[min(64vh,600px)]"
            emptyHint="Ask about patrols, detections, alert rules or telemetry. Follow-up questions keep the conversation context and cite the records used."
          />
        </Panel>
      </div>
    </div>
  );
}
