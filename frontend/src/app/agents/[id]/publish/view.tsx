"use client";

import { Check, Clock, Code2, Copy, Eye, KeyRound, Play, Plug, Plus, Trash2, Webhook } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { AgentNav } from "@/components/AgentNav";
import { Badge, Button, Card, cn, ErrorText, Input, Label, Modal, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { Agent, api, API_URL, ApiKey, Trigger, TriggerInput } from "@/lib/api";
import { fmtTime } from "@/lib/format";

function CopyBlock({ text, label }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative">
      {label && <div className="mb-1 text-xs font-medium text-zinc-500">{label}</div>}
      <pre className="overflow-x-auto rounded-lg bg-zinc-900 p-3 pr-12 font-mono text-xs text-zinc-100">{text}</pre>
      <button
        onClick={() => navigator.clipboard.writeText(text).then(() => (setCopied(true), setTimeout(() => setCopied(false), 1500)))}
        className={cn("absolute right-2 rounded p-1.5 text-zinc-400 hover:bg-zinc-800 hover:text-white", label ? "top-7" : "top-2")}
        aria-label="Copy"
      >
        {copied ? <Check size={14} /> : <Copy size={14} />}
      </button>
    </div>
  );
}

function Section({ icon, title, subtitle, actions, children }: { icon: ReactNode; title: string; subtitle: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 font-semibold">
            {icon} {title}
          </h2>
          <p className="mt-0.5 text-sm text-zinc-500">{subtitle}</p>
        </div>
        {actions}
      </div>
      {children}
    </Card>
  );
}

const CRON_PRESETS: [string, string][] = [
  ["0 9 * * 1-5", "Weekdays at 09:00"],
  ["0 9 * * *", "Every day at 09:00"],
  ["0 9 * * 1", "Mondays at 09:00"],
  ["0 * * * *", "Every hour"],
  ["0 9 1 * *", "1st of the month at 09:00"],
];

const EMPTY_TRIGGER: TriggerInput = { name: "", kind: "schedule", cron: "0 9 * * 1-5", timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC", prompt: "", deliver_url: "", enabled: true };

export function PublishView() {
  const { id } = useParams<{ id: string }>();
  const [agent, setAgent] = useState<Agent | null>(null);
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [triggers, setTriggers] = useState<Trigger[]>([]);
  const [newKey, setNewKey] = useState<ApiKey | null>(null);
  const [keyForm, setKeyForm] = useState<{ open: boolean; name: string; scope: "agent" | "all"; origins: string; rate: number }>({ open: false, name: "", scope: "agent", origins: "", rate: 60 });
  const [trigForm, setTrigForm] = useState<{ open: boolean; editing: Trigger | null; value: TriggerInput }>({ open: false, editing: null, value: EMPTY_TRIGGER });
  const [testResult, setTestResult] = useState<Record<string, string>>({});
  const [testing, setTesting] = useState<string | null>(null);
  const [preview, setPreview] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.getAgent(id).then(setAgent).catch((e) => setError(e.message));
    api.listKeys(id).then(setKeys).catch(() => {});
    api.listTriggers(id).then(setTriggers).catch(() => {});
  }, [id]);
  useEffect(() => {
    load();
  }, [load]);

  const createKey = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const k = await api.createKey({
        name: keyForm.name || `${agent?.name ?? "Agent"} key`,
        agent_id: keyForm.scope === "agent" ? id : "",
        allowed_origins: keyForm.origins.split(/[\s,]+/).filter(Boolean),
        rate_limit_per_min: keyForm.rate,
      });
      setNewKey(k);
      setKeyForm({ ...keyForm, open: false });
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const saveTrigger = async (e: FormEvent) => {
    e.preventDefault();
    try {
      if (trigForm.editing) await api.updateTrigger(trigForm.editing.id, trigForm.value);
      else await api.createTrigger(id, trigForm.value);
      setTrigForm({ open: false, editing: null, value: EMPTY_TRIGGER });
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const runNow = async (t: Trigger) => {
    setTesting(t.id);
    try {
      const r = await api.runTrigger(t.id);
      setTestResult({ ...testResult, [t.id]: r.error ? `Error: ${r.error}` : r.answer });
      load();
    } catch (err) {
      setTestResult({ ...testResult, [t.id]: `Error: ${(err as Error).message}` });
    } finally {
      setTesting(null);
    }
  };

  // live widget preview: inject the real widget script into this page
  useEffect(() => {
    if (!preview || !newKey?.key) return;
    const s = document.createElement("script");
    s.src = `${API_URL}/widget.js`;
    s.async = true;
    s.dataset.agent = id;
    s.dataset.key = newKey.key;
    document.body.appendChild(s);
    return () => {
      s.remove();
      document.querySelectorAll("[data-agent-builder-widget]").forEach((n) => n.remove());
    };
  }, [preview, newKey, id]);

  const shownKey = newKey?.key ?? "YOUR_API_KEY";
  const set = (patch: Partial<TriggerInput>) => setTrigForm({ ...trigForm, value: { ...trigForm.value, ...patch } });

  return (
    <div className="mx-auto max-w-5xl p-6 md:p-10">
      <PageHeader title={agent ? `Publish · ${agent.name}` : "Publish"} subtitle="Use this agent outside Agent Builder: from your code, on a website, from Claude and other MCP clients, or on a schedule." />
      <div className="mb-6">
        <AgentNav agentId={id} active="publish" />
      </div>
      <ErrorText error={error} />

      <div className="space-y-6">
        {/* ------------------------------------------------ keys */}
        <Section
          icon={<KeyRound size={17} className="text-indigo-600" />}
          title="API keys"
          subtitle="Needed for the API, the widget and MCP. Keys are shown once; only a hash is stored."
          actions={
            <Button onClick={() => setKeyForm({ ...keyForm, open: true })}>
              <Plus size={14} /> New key
            </Button>
          }
        >
          {newKey?.key && (
            <div className="space-y-2 rounded-lg border border-emerald-300 bg-emerald-50 p-3 dark:border-emerald-900 dark:bg-emerald-950/40">
              <p className="text-sm font-medium text-emerald-900 dark:text-emerald-200">Copy this key now — it won&apos;t be shown again.</p>
              <CopyBlock text={newKey.key} />
            </div>
          )}
          {keys.length === 0 ? (
            <p className="text-sm text-zinc-500">No keys yet.</p>
          ) : (
            <div className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
              {keys.map((k) => (
                <div key={k.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
                  <span className="font-medium">{k.name}</span>
                  <code className="text-xs text-zinc-500">{k.prefix}…</code>
                  <Badge color={k.agent_id ? "indigo" : "amber"}>{k.agent_id ? "this agent" : "all agents"}</Badge>
                  {k.allowed_origins.length > 0 && <Badge>{k.allowed_origins.join(", ")}</Badge>}
                  <span className="text-xs text-zinc-500">{k.rate_limit_per_min}/min</span>
                  <span className="ml-auto text-xs text-zinc-500">{k.last_used_at ? `used ${fmtTime(k.last_used_at)}` : "never used"}</span>
                  <Button variant="danger" className="px-2 py-1 text-xs" onClick={() => confirm(`Revoke “${k.name}”? Apps using it stop working.`) && api.revokeKey(k.id).then(load)}>
                    Revoke
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Section>

        {/* ------------------------------------------------ API */}
        <Section icon={<Code2 size={17} className="text-sky-600" />} title="REST API" subtitle="Send a message, get the answer. Pass conversation_id back to continue a conversation.">
          <CopyBlock
            label="Request"
            text={`curl -X POST ${API_URL}/v1/agents/${id}/chat \\\n  -H "Authorization: Bearer ${shownKey}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"message": "Hello!"}'`}
          />
          <CopyBlock label="Response" text={`{"conversation_id": "…", "answer": "…", "structured": null, "run_id": "…", "duration_ms": 1234, "cost_usd": 0.004}`} />
          <p className="text-xs text-zinc-500">
            Add <code>&quot;stream&quot;: true</code> for server-sent events (token, tool_call, tool_result, run, done). Every call is recorded under{" "}
            <Link className="text-indigo-600 hover:underline" href={`/runs?agent=${id}`}>
              Runs
            </Link>
            .
          </p>
        </Section>

        {/* ------------------------------------------------ widget */}
        <Section
          icon={<Eye size={17} className="text-emerald-600" />}
          title="Website chat widget"
          subtitle="Paste before </body> on any site. Use a key limited to this agent and to that site's origin."
          actions={
            <Button variant="secondary" disabled={!newKey?.key} onClick={() => setPreview(!preview)} title={newKey?.key ? "" : "Create a key first"}>
              {preview ? "Hide preview" : "Preview here"}
            </Button>
          }
        >
          <CopyBlock text={`<script src="${API_URL}/widget.js"\n  data-agent="${id}"\n  data-key="${shownKey}"\n  data-title="${agent?.name ?? ""}"\n  data-color="#4f46e5"\n  async></script>`} />
          {preview && <p className="text-xs text-zinc-500">The widget is live in the bottom-right corner of this page.</p>}
        </Section>

        {/* ------------------------------------------------ MCP */}
        <Section icon={<Plug size={17} className="text-amber-600" />} title="MCP server" subtitle="Let Claude Code, Claude Desktop or any MCP client ask your agents. Tools: list_agents, ask_agent.">
          <CopyBlock label="Claude Code" text={`claude mcp add --transport http agent-builder ${API_URL}/mcp \\\n  --header "Authorization: Bearer ${shownKey}"`} />
          <CopyBlock
            label="Other MCP clients (JSON config)"
            text={JSON.stringify({ mcpServers: { "agent-builder": { type: "http", url: `${API_URL}/mcp`, headers: { Authorization: `Bearer ${shownKey}` } } } }, null, 2)}
          />
          <p className="text-xs text-zinc-500">A key limited to this agent only exposes this agent; an “all agents” key exposes every agent.</p>
        </Section>

        {/* ------------------------------------------------ triggers */}
        <Section
          icon={<Clock size={17} className="text-violet-600" />}
          title="Triggers"
          subtitle="Run this agent on a schedule or when another system calls a webhook. Optionally POST the result to a URL."
          actions={
            <Button onClick={() => setTrigForm({ open: true, editing: null, value: EMPTY_TRIGGER })}>
              <Plus size={14} /> New trigger
            </Button>
          }
        >
          {triggers.length === 0 && <p className="text-sm text-zinc-500">No triggers yet.</p>}
          {triggers.map((t) => (
            <div key={t.id} className="space-y-2 rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="flex flex-wrap items-center gap-2">
                {t.kind === "schedule" ? <Clock size={15} className="text-violet-600" /> : <Webhook size={15} className="text-violet-600" />}
                <span className="font-medium">{t.name}</span>
                {!t.enabled && <Badge>paused</Badge>}
                <span className="text-xs text-zinc-500">
                  {t.kind === "schedule" ? `${CRON_PRESETS.find((p) => p[0] === t.cron)?.[1] ?? t.cron} (${t.timezone})` : "webhook"}
                  {t.next_run_at && t.enabled && ` · next ${fmtTime(t.next_run_at)}`}
                </span>
                <div className="ml-auto flex gap-1">
                  <Button variant="secondary" className="px-2 py-1 text-xs" onClick={() => runNow(t)} disabled={testing === t.id}>
                    {testing === t.id ? <Spinner size={12} /> : <Play size={12} />} Run now
                  </Button>
                  <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => setTrigForm({ open: true, editing: t, value: { name: t.name, kind: t.kind, cron: t.cron, timezone: t.timezone, prompt: t.prompt, deliver_url: t.deliver_url, enabled: t.enabled } })}>
                    Edit
                  </Button>
                  <Button variant="danger" className="px-2" aria-label="Delete trigger" onClick={() => confirm(`Delete “${t.name}”?`) && api.deleteTrigger(t.id).then(load)}>
                    <Trash2 size={14} />
                  </Button>
                </div>
              </div>
              {t.kind === "webhook" && <CopyBlock text={`curl -X POST ${API_URL}/v1/hooks/${t.id}/${t.secret} -H "Content-Type: application/json" -d '{"subject": "…"}'`} />}
              {t.last_run_at && (
                <p className="text-xs text-zinc-500">
                  Last run {fmtTime(t.last_run_at)}: {t.last_status}{" "}
                  {t.last_run_id && (
                    <Link className="text-indigo-600 hover:underline" href={`/runs/${t.last_run_id}`}>
                      trace
                    </Link>
                  )}
                </p>
              )}
              {testResult[t.id] && <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded bg-zinc-50 p-2 text-xs dark:bg-zinc-900">{testResult[t.id]}</pre>}
            </div>
          ))}
        </Section>
      </div>

      {keyForm.open && (
        <Modal open onClose={() => setKeyForm({ ...keyForm, open: false })} title="New API key">
          <form onSubmit={createKey} className="space-y-4">
            <div>
              <Label>Name</Label>
              <Input value={keyForm.name} onChange={(e) => setKeyForm({ ...keyForm, name: e.target.value })} placeholder="e.g. Intranet widget" />
            </div>
            <div>
              <Label>Can use</Label>
              <Select value={keyForm.scope} onChange={(e) => setKeyForm({ ...keyForm, scope: e.target.value as "agent" | "all" })}>
                <option value="agent">Only {agent?.name ?? "this agent"} (recommended)</option>
                <option value="all">All agents</option>
              </Select>
            </div>
            <div>
              <Label hint="for the widget; space or comma separated; empty = any">Allowed website origins</Label>
              <Input value={keyForm.origins} onChange={(e) => setKeyForm({ ...keyForm, origins: e.target.value })} placeholder="https://intranet.example.com" />
            </div>
            <div>
              <Label>Requests per minute</Label>
              <Input type="number" min={1} value={keyForm.rate} onChange={(e) => setKeyForm({ ...keyForm, rate: Number(e.target.value) || 60 })} />
            </div>
            <div className="flex justify-end">
              <Button type="submit">Create key</Button>
            </div>
          </form>
        </Modal>
      )}

      {trigForm.open && (
        <Modal open onClose={() => setTrigForm({ ...trigForm, open: false })} title={trigForm.editing ? "Edit trigger" : "New trigger"} wide>
          <form onSubmit={saveTrigger} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <Label>Name</Label>
                <Input required value={trigForm.value.name} onChange={(e) => set({ name: e.target.value })} placeholder="e.g. Monday policy digest" />
              </div>
              <div>
                <Label>Type</Label>
                <Select value={trigForm.value.kind} onChange={(e) => set({ kind: e.target.value as Trigger["kind"] })} disabled={!!trigForm.editing}>
                  <option value="schedule">On a schedule</option>
                  <option value="webhook">When a webhook is called</option>
                </Select>
              </div>
            </div>
            {trigForm.value.kind === "schedule" && (
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <Label hint="cron: minute hour day month weekday">When</Label>
                  <Input className="font-mono" value={trigForm.value.cron} onChange={(e) => set({ cron: e.target.value })} />
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {CRON_PRESETS.map(([c, label]) => (
                      <button type="button" key={c} onClick={() => set({ cron: c })} className={cn("rounded border px-1.5 py-0.5 text-[11px]", trigForm.value.cron === c ? "border-indigo-500 text-indigo-700" : "border-zinc-200 text-zinc-500 dark:border-zinc-700")}>
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <Label>Time zone</Label>
                  <Input value={trigForm.value.timezone} onChange={(e) => set({ timezone: e.target.value })} placeholder="Asia/Kolkata" />
                </div>
              </div>
            )}
            <div>
              <Label hint={trigForm.value.kind === "webhook" ? "use {{payload}} for the whole JSON body or {{field.path}} for one field" : undefined}>Message to the agent</Label>
              <Textarea
                rows={3}
                className="min-h-0"
                value={trigForm.value.prompt}
                onChange={(e) => set({ prompt: e.target.value })}
                placeholder={trigForm.value.kind === "webhook" ? "A new support ticket arrived from {{customer.name}}: {{subject}}. Draft a reply." : "Summarise this week's policy changes in 5 bullets."}
              />
            </div>
            <div>
              <Label hint="optional — receives JSON with the answer">Send the result to</Label>
              <Input value={trigForm.value.deliver_url} onChange={(e) => set({ deliver_url: e.target.value })} placeholder="https://hooks.example.com/agent-results" />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={trigForm.value.enabled} onChange={(e) => set({ enabled: e.target.checked })} className="h-4 w-4 accent-indigo-600" /> Enabled
            </label>
            <div className="flex justify-end">
              <Button type="submit">{trigForm.editing ? "Save" : "Create trigger"}</Button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
