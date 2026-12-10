"use client";

import { ArrowUp, Check, ChevronRight, ExternalLink, MessageSquarePlus, Pencil, ShieldCheck, Square, Trash2, Wrench, X } from "lucide-react";
import Link from "next/link";
import { FormEvent, KeyboardEvent, ReactNode, useCallback, useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, API_URL, Approval, ChatEvent, Conversation, Decision, RunSummary, TranscriptMessage, withToken } from "@/lib/api";
import { fmtCost, fmtMs, fmtTokens } from "@/lib/format";
import { Badge, Button, cn, ErrorText, Input, Spinner, Textarea } from "./ui";

// ---------------------------------------------------------------- transcript model

type ToolPart = { type: "tool"; id: string; name: string; args: Record<string, unknown>; result?: string };
type Part = { type: "text"; text: string } | { type: "json"; data: Record<string, unknown> } | ToolPart;
type Turn = { role: "user"; content: string } | { role: "assistant"; parts: Part[]; run?: RunSummary };

/** Group a flat transcript into user turns and assistant turns (text + tool calls in order). */
function toTurns(msgs: TranscriptMessage[]): Turn[] {
  const turns: Turn[] = [];
  const toolIndex = new Map<string, ToolPart>();
  for (const m of msgs) {
    if (m.role === "user") {
      turns.push({ role: "user", content: m.content });
      continue;
    }
    let last = turns[turns.length - 1];
    if (!last || last.role !== "assistant") {
      last = { role: "assistant", parts: [] };
      turns.push(last);
    }
    if (m.role === "assistant") {
      if (m.content) last.parts.push({ type: "text", text: m.content });
      for (const c of m.tool_calls) {
        if (toolIndex.has(c.id)) continue;
        const part: ToolPart = { type: "tool", id: c.id, name: c.name, args: c.args };
        toolIndex.set(c.id, part);
        last.parts.push(part);
      }
    } else {
      const part = toolIndex.get(m.tool_call_id);
      if (part) part.result = m.content;
    }
  }
  return turns;
}

/** A whole message that is a JSON object (structured output) is shown formatted. */
function isJson(text: string): boolean {
  const t = text.trim();
  if (!t.startsWith("{") || !t.endsWith("}")) return false;
  try {
    return typeof JSON.parse(t) === "object";
  } catch {
    return false;
  }
}

/** The JSON a builder tool returned (after an optional human-in-the-loop notice). */
function parseResult(result?: string): Record<string, unknown> | null {
  if (!result) return null;
  const body = result.split("Tool response:").pop()!.trim();
  if (!body.startsWith("{")) return null;
  try {
    return JSON.parse(body);
  } catch {
    return null;
  }
}

const TOOL_TITLES: Record<string, string> = {
  list_library: "Read library",
  get_details: "Read details",
  create_skill: "Create skill",
  update_skill: "Update skill",
  create_agent: "Create agent",
  update_agent: "Update agent",
  create_knowledge_base: "Create knowledge base",
  create_http_tool: "Create HTTP tool",
  create_mcp_server: "Connect MCP server",
  create_plugin: "Create plugin",
};

function toolLabel(name: string) {
  if (name.startsWith("search_kb_")) return { kind: "Knowledge", color: "indigo" as const };
  if (name.startsWith("delegate_to_")) return { kind: "Sub-agent", color: "amber" as const };
  if (name === "load_skill") return { kind: "Skill", color: "indigo" as const };
  if (name.startsWith("create_") || name.startsWith("update_")) return { kind: "Change", color: "green" as const };
  if (name in TOOL_TITLES) return { kind: "Library", color: "zinc" as const };
  return { kind: "Tool", color: "zinc" as const };
}

function ToolCallView({ part, waiting }: { part: ToolPart; waiting?: boolean }) {
  const [open, setOpen] = useState(false);
  const { kind, color } = toolLabel(part.name);
  const res = parseResult(part.result);
  const rejected = part.result?.startsWith("User rejected");
  const link = typeof res?.link === "string" ? res.link : null;
  const download = typeof res?.download === "string" ? res.download : null;
  return (
    <div className="rounded-lg border border-zinc-200 bg-zinc-50 text-sm dark:border-zinc-800 dark:bg-zinc-900/60">
      <div className="flex items-center gap-2 px-3 py-2">
        <button onClick={() => setOpen(!open)} className="flex min-w-0 flex-1 items-center gap-2 text-left">
          <ChevronRight size={14} className={cn("shrink-0 text-zinc-400 transition-transform", open && "rotate-90")} />
          <Wrench size={14} className="shrink-0 text-zinc-500" />
          <span className="truncate font-mono text-xs text-zinc-700 dark:text-zinc-300">{TOOL_TITLES[part.name] ?? part.name}</span>
          <Badge color={color}>{kind}</Badge>
          {typeof res?.name === "string" && <span className="truncate text-xs text-zinc-500">{res.name}</span>}
        </button>
        {link && (
          <Link href={link} className="flex shrink-0 items-center gap-1 text-xs font-medium text-indigo-600 hover:underline">
            Open <ExternalLink size={11} />
          </Link>
        )}
        {download && (
          <a href={withToken(`${API_URL}${download}`)} className="flex shrink-0 items-center gap-1 text-xs font-medium text-indigo-600 hover:underline">
            Download .zip
          </a>
        )}
        <span className="shrink-0">
          {part.result === undefined && waiting ? (
            <Badge color="amber">awaiting approval</Badge>
          ) : part.result === undefined ? (
            <Spinner size={12} />
          ) : rejected ? (
            <span className="text-xs text-zinc-500">rejected</span>
          ) : res?.ok === false ? (
            <span className="text-xs text-red-600">failed</span>
          ) : (
            <span className="text-xs text-emerald-600">done</span>
          )}
        </span>
      </div>
      {open && (
        <div className="space-y-2 border-t border-zinc-200 px-3 py-2 dark:border-zinc-800">
          <div>
            <div className="mb-1 text-xs font-medium text-zinc-500">Input</div>
            <pre className="overflow-x-auto whitespace-pre-wrap break-words font-mono text-xs">{JSON.stringify(part.args, null, 2)}</pre>
          </div>
          {part.result !== undefined && (
            <div>
              <div className="mb-1 text-xs font-medium text-zinc-500">Result</div>
              <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-xs">{part.result}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- approval card

type DraftDecision = { type: "approve" | "edit" | "reject"; editText: string; reason: string; editError?: string };

/** Map library ids to names so drafts read naturally ("HR Policies" instead of "f7e4c9adeffb"). */
function useLibraryNames() {
  const [names, setNames] = useState<Record<string, string>>({});
  useEffect(() => {
    Promise.all([api.listKbs(), api.listSkills(), api.listTools(), api.listAgents()])
      .then((lists) => setNames(Object.fromEntries(lists.flat().map((x) => [x.id, x.name]))))
      .catch(() => {});
  }, []);
  return names;
}

const LONG_FIELDS = new Set(["instructions", "system_prompt"]);

function ArgsView({ args, names }: { args: Record<string, unknown>; names: Record<string, string> }) {
  const empty = (v: unknown) => v === "" || v === null || v === undefined || (Array.isArray(v) && v.length === 0) || (typeof v === "object" && !Array.isArray(v) && Object.keys(v as object).length === 0);
  // objects and lists of objects (headers, params, env, notes) are shown as formatted JSON blocks
  const structured = (k: string, v: unknown) => !k.endsWith("_ids") && typeof v === "object" && v !== null && (!Array.isArray(v) || v.some((x) => typeof x === "object"));
  const short = Object.entries(args).filter(([k, v]) => !LONG_FIELDS.has(k) && !empty(v) && !structured(k, v));
  const blocks = Object.entries(args).filter(([k, v]) => !empty(v) && structured(k, v));
  const long = Object.entries(args).filter(([k, v]) => LONG_FIELDS.has(k) && v);
  const show = (k: string, v: unknown) => {
    if (Array.isArray(v) && k.endsWith("_ids")) return v.map((i) => names[String(i)] ?? String(i)).join(", ");
    if (k.endsWith("_id") && typeof v === "string") return names[v] ?? v;
    if (Array.isArray(v)) return v.map((x) => (typeof x === "object" ? JSON.stringify(x) : String(x))).join(", ");
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  };
  return (
    <div className="space-y-2">
      <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-sm">
        {short.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-zinc-500">{k.replace(/^kb_ids$/, "knowledge").replace(/_ids$/, "s").replace(/_id$/, "").replace(/_/g, " ")}</dt>
            <dd className="min-w-0 break-words">{show(k, v)}</dd>
          </div>
        ))}
      </dl>
      {blocks.map(([k, v]) => (
        <div key={k}>
          <div className="mb-1 text-xs font-medium text-zinc-500">{k.replace(/_/g, " ")}</div>
          <pre className="max-h-48 overflow-auto rounded-md border border-zinc-200 bg-white p-2 font-mono text-xs dark:border-zinc-800 dark:bg-zinc-950">{JSON.stringify(v, null, 2)}</pre>
        </div>
      ))}
      {long.map(([k, v]) => (
        <div key={k}>
          <div className="mb-1 text-xs font-medium text-zinc-500">{k.replace(/_/g, " ")}</div>
          <div className="prose-chat max-h-72 overflow-auto rounded-md border border-zinc-200 bg-white p-3 text-sm dark:border-zinc-800 dark:bg-zinc-950">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{String(v)}</ReactMarkdown>
          </div>
        </div>
      ))}
    </div>
  );
}

function ApprovalCard({ approval, onSubmit, busy }: { approval: Approval; onSubmit: (d: Decision[]) => void; busy: boolean }) {
  const names = useLibraryNames();
  const [drafts, setDrafts] = useState<DraftDecision[]>(() =>
    approval.action_requests.map((a) => ({ type: "approve", editText: JSON.stringify(a.args, null, 2), reason: "" })),
  );
  const setDraft = (i: number, patch: Partial<DraftDecision>) => setDrafts((d) => d.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  const submit = () => {
    const decisions: Decision[] = [];
    for (let i = 0; i < drafts.length; i++) {
      const d = drafts[i];
      if (d.type === "approve") decisions.push({ type: "approve" });
      else if (d.type === "reject") decisions.push({ type: "reject", ...(d.reason.trim() ? { message: d.reason.trim() } : {}) });
      else {
        try {
          decisions.push({ type: "edit", edited_action: { name: approval.action_requests[i].name, args: JSON.parse(d.editText) } });
        } catch {
          return setDraft(i, { editError: "Not valid JSON" });
        }
      }
    }
    onSubmit(decisions);
  };

  const allApprove = drafts.every((d) => d.type === "approve");
  return (
    <div className="rounded-xl border-2 border-indigo-200 bg-indigo-50/40 p-4 dark:border-indigo-900 dark:bg-indigo-950/20">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-indigo-900 dark:text-indigo-200">
        <ShieldCheck size={16} /> {approval.action_requests.length > 1 ? `Approve ${approval.action_requests.length} actions?` : "Review this before it runs"}
      </div>
      <div className="space-y-3">
        {approval.action_requests.map((a, i) => {
          const d = drafts[i];
          const allowed = approval.review_configs.find((r) => r.action_name === a.name)?.allowed_decisions ?? ["approve", "reject"];
          return (
            <div key={i} className="rounded-lg border border-zinc-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <span className="font-medium">{TOOL_TITLES[a.name] ?? a.name}</span>
                <div className="ml-auto flex gap-1">
                  {allowed.includes("approve") && (
                    <Button variant={d.type === "approve" ? "primary" : "secondary"} className="px-2.5 py-1 text-xs" onClick={() => setDraft(i, { type: "approve" })}>
                      <Check size={12} /> Approve
                    </Button>
                  )}
                  {allowed.includes("edit") && (
                    <Button variant={d.type === "edit" ? "primary" : "secondary"} className="px-2.5 py-1 text-xs" onClick={() => setDraft(i, { type: "edit" })}>
                      <Pencil size={12} /> Edit
                    </Button>
                  )}
                  {allowed.includes("reject") && (
                    <Button variant={d.type === "reject" ? "primary" : "secondary"} className="px-2.5 py-1 text-xs" onClick={() => setDraft(i, { type: "reject" })}>
                      <X size={12} /> Reject
                    </Button>
                  )}
                </div>
              </div>
              {d.type === "edit" ? (
                <div>
                  <Textarea rows={12} className="font-mono text-xs" value={d.editText} onChange={(e) => setDraft(i, { editText: e.target.value, editError: undefined })} />
                  {d.editError && <p className="mt-1 text-xs text-red-600">{d.editError}</p>}
                </div>
              ) : (
                <ArgsView args={a.args} names={names} />
              )}
              {d.type === "reject" && (
                <Input className="mt-2" value={d.reason} onChange={(e) => setDraft(i, { reason: e.target.value })} placeholder="Why? What should change? (optional, sent to the assistant)" />
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex items-center justify-end gap-2">
        <span className="mr-auto text-xs text-zinc-500">Or just type a reply below to give feedback instead.</span>
        <Button onClick={submit} disabled={busy}>
          {busy && <Spinner size={14} />} {allApprove ? "Approve & continue" : "Submit decision"}
        </Button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- chat

export interface ChatBackend {
  listConversations: () => Promise<Conversation[]>;
  loadConversation: (id: string) => Promise<{ messages: TranscriptMessage[]; pending: Approval | null }>;
  deleteConversation: (id: string) => Promise<unknown>;
  send: (message: string, conversationId: string | null, signal: AbortSignal) => AsyncGenerator<ChatEvent>;
  resume?: (conversationId: string, decisions: Decision[], signal: AbortSignal) => AsyncGenerator<ChatEvent>;
}

/** Fired on window when the assistant created or changed a library item, so open pages can reload. */
export const LIBRARY_CHANGED = "library-changed";

export function Chat({
  backend,
  header,
  empty,
  placeholder,
  suggestions = [],
  layout = "page",
  prefill,
  headerActions,
}: {
  backend: ChatBackend;
  header: ReactNode;
  empty: ReactNode;
  placeholder: string;
  suggestions?: string[];
  /** "page": full screen with a conversation list; "panel": compact, for the side panel. */
  layout?: "page" | "panel";
  /** Text to put in the input box (changes to `key` re-apply it). */
  prefill?: { text: string; key: number };
  /** Rendered at the far right of the header (e.g. close button). */
  headerActions?: ReactNode;
}) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [convId, setConvId] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState<Approval | null>(null);
  const [input, setInput] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const panel = layout === "panel";

  useEffect(() => {
    if (!prefill) return;
    setInput(prefill.text); // eslint-disable-line react-hooks/set-state-in-effect -- syncing an external request into the input
    inputRef.current?.focus();
  }, [prefill]);

  const loadConversations = useCallback(() => backend.listConversations().then(setConversations).catch(() => {}), [backend]);
  useEffect(() => {
    loadConversations();
  }, [loadConversations]);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, pending]);

  const openConversation = async (cid: string) => {
    if (running) return;
    setConvId(cid);
    setError(null);
    setWarnings([]);
    try {
      const { messages, pending } = await backend.loadConversation(cid);
      setTurns(toTurns(messages));
      setPending(pending);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const newConversation = () => {
    if (running) return;
    setConvId(null);
    setTurns([]);
    setPending(null);
    setError(null);
    setWarnings([]);
  };

  const deleteConversation = async (cid: string) => {
    if (!confirm("Delete this conversation?")) return;
    await backend.deleteConversation(cid);
    if (cid === convId) newConversation();
    loadConversations();
  };

  /** Apply a change to the in-progress assistant turn (the last turn while streaming). */
  const updateAssistant = (fn: (parts: Part[]) => Part[]) =>
    setTurns((prev) => {
      const last = prev[prev.length - 1];
      if (!last || last.role !== "assistant") return [...prev, { role: "assistant", parts: fn([]) }];
      return [...prev.slice(0, -1), { role: "assistant", parts: fn(last.parts) }];
    });

  const consume = async (stream: AsyncGenerator<ChatEvent>) => {
    for await (const ev of stream) {
      if (ev.event === "conversation") setConvId(ev.data.id);
      else if (ev.event === "token")
        updateAssistant((parts) => {
          const last = parts[parts.length - 1];
          if (last?.type === "text") return [...parts.slice(0, -1), { ...last, text: last.text + ev.data.text }];
          return [...parts, { type: "text", text: ev.data.text }];
        });
      else if (ev.event === "tool_call")
        updateAssistant((parts) => (parts.some((p) => p.type === "tool" && p.id === ev.data.id) ? parts : [...parts, { type: "tool", id: ev.data.id, name: ev.data.name, args: ev.data.args }]));
      else if (ev.event === "tool_result") {
        updateAssistant((parts) => parts.map((p) => (p.type === "tool" && p.id === ev.data.tool_call_id ? { ...p, result: ev.data.content } : p)));
        const res = parseResult(ev.data.content);
        if (res?.ok && (res.created || res.updated)) window.dispatchEvent(new CustomEvent(LIBRARY_CHANGED, { detail: res }));
      }
      else if (ev.event === "approval") setPending(ev.data);
      else if (ev.event === "structured")
        // the streamed JSON text becomes a formatted block
        updateAssistant((parts) => [...parts.filter((p) => !(p.type === "text" && isJson(p.text))), { type: "json", data: ev.data }]);
      else if (ev.event === "run")
        setTurns((prev) => {
          const i = prev.map((t) => t.role).lastIndexOf("assistant");
          if (i < 0) return prev;
          const t = prev[i] as Extract<Turn, { role: "assistant" }>;
          return [...prev.slice(0, i), { ...t, run: ev.data }, ...prev.slice(i + 1)];
        });
      else if (ev.event === "warning") setWarnings((w) => [...w, ev.data.message]);
      else if (ev.event === "error") setError(ev.data.message);
    }
  };

  const run = async (makeStream: (signal: AbortSignal) => AsyncGenerator<ChatEvent>) => {
    setError(null);
    setRunning(true);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await consume(makeStream(controller.signal));
    } catch (err) {
      if ((err as Error).name !== "AbortError") setError((err as Error).message);
    } finally {
      setRunning(false);
      abortRef.current = null;
      setTurns((prev) => {
        const last = prev[prev.length - 1];
        return last?.role === "assistant" && last.parts.length === 0 ? prev.slice(0, -1) : prev;
      });
      loadConversations();
    }
  };

  const send = (text?: string) => {
    const message = (text ?? input).trim();
    if (!message || running) return;
    setInput("");
    setWarnings([]);
    setPending(null); // typing while an approval is pending = feedback (the backend treats it as a rejection)
    setTurns((prev) => [...prev, { role: "user", content: message }, { role: "assistant", parts: [] }]);
    run((signal) => backend.send(message, convId, signal));
  };

  const decide = (decisions: Decision[]) => {
    if (!backend.resume || !convId || !pending) return;
    // show edited args on the tool cards that are about to run
    const edits = new Map<string, Record<string, unknown>>();
    pending.action_requests.forEach((a, i) => {
      const d = decisions[i];
      if (d.type === "edit") edits.set(`${a.name}:${JSON.stringify(a.args)}`, d.edited_action.args);
    });
    if (edits.size)
      updateAssistant((parts) => parts.map((p) => (p.type === "tool" && edits.has(`${p.name}:${JSON.stringify(p.args)}`) ? { ...p, args: edits.get(`${p.name}:${JSON.stringify(p.args)}`)! } : p)));
    setPending(null);
    run((signal) => backend.resume!(convId, decisions, signal));
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  return (
    <div className={cn("flex", panel ? "h-full" : "h-[calc(100vh-7rem)] md:h-screen")}>
      <aside className={cn("hidden w-64 shrink-0 flex-col border-r border-zinc-200 dark:border-zinc-800", !panel && "lg:flex")}>
        <div className="p-3">
          <Button variant="secondary" className="w-full" onClick={newConversation}>
            <MessageSquarePlus size={15} /> New conversation
          </Button>
        </div>
        <div className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
          {conversations.map((c) => (
            <div key={c.id} className={cn("group flex items-center rounded-lg text-sm", c.id === convId ? "bg-zinc-100 dark:bg-zinc-800" : "hover:bg-zinc-50 dark:hover:bg-zinc-900")}>
              <button onClick={() => openConversation(c.id)} className="min-w-0 flex-1 truncate px-3 py-2 text-left text-zinc-700 dark:text-zinc-300">
                {c.title}
              </button>
              <button onClick={() => deleteConversation(c.id)} aria-label="Delete conversation" className="mr-1 hidden rounded p-1 text-zinc-400 hover:text-red-600 group-hover:block">
                <Trash2 size={14} />
              </button>
            </div>
          ))}
          {!conversations.length && <p className="px-3 py-2 text-xs text-zinc-500">No conversations yet.</p>}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        <header className={cn("flex items-center gap-3 border-b border-zinc-200 dark:border-zinc-800", panel ? "px-4 py-2.5" : "px-5 py-3")}>
          {header}
          {panel && conversations.length > 0 && (
            <select
              aria-label="Conversations"
              value={convId ?? ""}
              onChange={(e) => (e.target.value ? openConversation(e.target.value) : newConversation())}
              className="min-w-0 flex-1 truncate rounded-md border border-zinc-200 bg-transparent px-1.5 py-1 text-xs text-zinc-600 dark:border-zinc-700 dark:text-zinc-300"
            >
              <option value="">New conversation</option>
              {conversations.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
          )}
          <Button variant="ghost" className={cn("px-2", !panel && "lg:hidden")} onClick={newConversation} aria-label="New conversation" title="New conversation">
            <MessageSquarePlus size={16} />
          </Button>
          {headerActions}
        </header>

        <div className="flex-1 overflow-y-auto">
          <div className={cn("mx-auto max-w-3xl space-y-6", panel ? "px-4 py-4" : "px-5 py-6")}>
            {turns.length === 0 && (
              <div className={cn("text-center", panel ? "py-6" : "py-12")}>
                {empty}
                {suggestions.length > 0 && (
                  <div className={cn("mx-auto mt-6 grid max-w-2xl gap-2", !panel && "sm:grid-cols-2")}>
                    {suggestions.map((s) => (
                      <button
                        key={s}
                        onClick={() => send(s)}
                        className="rounded-lg border border-zinc-200 px-3 py-2.5 text-left text-sm text-zinc-700 hover:border-indigo-300 hover:bg-indigo-50/50 dark:border-zinc-800 dark:text-zinc-300 dark:hover:bg-indigo-950/30"
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
            {turns.map((t, i) =>
              t.role === "user" ? (
                <div key={i} className="flex justify-end">
                  <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-indigo-600 px-4 py-2.5 text-sm text-white">{t.content}</div>
                </div>
              ) : (
                <div key={i} className="space-y-2">
                  {t.parts.map((p, j) =>
                    p.type === "json" || (p.type === "text" && isJson(p.text)) ? (
                      <pre key={j} className="overflow-x-auto rounded-lg border border-sky-200 bg-sky-50/60 p-3 font-mono text-xs dark:border-sky-900 dark:bg-sky-950/30">
                        {JSON.stringify(p.type === "json" ? p.data : JSON.parse(p.text), null, 2)}
                      </pre>
                    ) : p.type === "text" ? (
                      <div key={j} className="prose-chat text-sm leading-relaxed text-zinc-800 dark:text-zinc-200">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{p.text}</ReactMarkdown>
                      </div>
                    ) : (
                      <ToolCallView key={j} part={p} waiting={!running && !!pending?.action_requests.some((a) => a.name === p.name)} />
                    ),
                  )}
                  {t.run && !(running && i === turns.length - 1) && (
                    <div className="flex flex-wrap items-center gap-x-2 text-[11px] text-zinc-400">
                      <span>{fmtMs(t.run.duration_ms)}</span>·<span>{fmtTokens(t.run.input_tokens + t.run.output_tokens)} tokens</span>·
                      <span>{fmtCost(t.run.cost_usd)}</span>·
                      <Link href={`/runs/${t.run.id}`} className="hover:text-indigo-600 hover:underline">
                        trace
                      </Link>
                    </div>
                  )}
                  {running && i === turns.length - 1 && (
                    <div className="flex items-center gap-2 text-xs text-zinc-500">
                      <Spinner size={12} /> Working…
                    </div>
                  )}
                </div>
              ),
            )}
            {pending && backend.resume && <ApprovalCard key={pending.interrupt_id ?? "pending"} approval={pending} onSubmit={decide} busy={running} />}
            {warnings.map((w, i) => (
              <p key={i} className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                {w}
              </p>
            ))}
            <ErrorText error={error} />
            <div ref={bottomRef} />
          </div>
        </div>

        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            send();
          }}
          className={cn("border-t border-zinc-200 dark:border-zinc-800", panel ? "p-3" : "p-4")}
        >
          <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-xl border border-zinc-300 bg-white p-2 focus-within:border-indigo-500 dark:border-zinc-700 dark:bg-zinc-900">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              placeholder={pending ? "Reply with feedback instead of approving…" : placeholder}
              className="max-h-40 min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm focus:outline-none"
            />
            {running ? (
              <Button type="button" variant="secondary" onClick={() => abortRef.current?.abort()} aria-label="Stop">
                <Square size={14} />
              </Button>
            ) : (
              <Button type="submit" disabled={!input.trim()} aria-label="Send">
                <ArrowUp size={16} />
              </Button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}
