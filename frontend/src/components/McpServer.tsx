"use client";

import { Plus, RefreshCw, Trash2, Zap } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, McpConfig, Tool } from "@/lib/api";
import { Badge, Button, cn, ErrorText, Input, Label, Modal, Select, Spinner, Textarea } from "./ui";

type Row = { key: string; value: string };
const toRows = (o?: Record<string, string>): Row[] => Object.entries(o ?? {}).map(([key, value]) => ({ key, value }));
const fromRows = (rows: Row[]) => Object.fromEntries(rows.filter((r) => r.key.trim()).map((r) => [r.key.trim(), r.value]));

const PRESETS: { label: string; name: string; config: Partial<McpConfig> }[] = [
  { label: "Filesystem (npx)", name: "Filesystem", config: { transport: "stdio", command: "npx", args: ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/allowed/dir"] } },
  { label: "Web fetch (uvx)", name: "Fetch", config: { transport: "stdio", command: "uvx", args: ["mcp-server-fetch"] } },
  { label: "Remote server (HTTP)", name: "Remote MCP", config: { transport: "streamable_http", url: "https://example.com/mcp", headers: { Authorization: "Bearer ${MY_MCP_TOKEN}" } } },
];

function KeyValueRows({ label, hint, rows, onChange, keyPh, valuePh }: { label: string; hint?: string; rows: Row[]; onChange: (r: Row[]) => void; keyPh: string; valuePh: string }) {
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between">
        <Label hint={hint}>{label}</Label>
        <Button type="button" variant="ghost" className="px-2 py-1 text-xs" onClick={() => onChange([...rows, { key: "", value: "" }])}>
          <Plus size={12} /> Add
        </Button>
      </div>
      <div className="space-y-2">
        {rows.map((r, i) => (
          <div key={i} className="flex gap-2">
            <Input value={r.key} placeholder={keyPh} onChange={(e) => onChange(rows.map((x, j) => (j === i ? { ...x, key: e.target.value } : x)))} />
            <Input value={r.value} placeholder={valuePh} onChange={(e) => onChange(rows.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} />
            <Button type="button" variant="danger" className="px-2" aria-label={`Remove ${label}`} onClick={() => onChange(rows.filter((_, j) => j !== i))}>
              <Trash2 size={14} />
            </Button>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Create / edit an MCP server, then choose which of its discovered tools agents may use. */
export function McpServerModal({ tool, onClose, onSaved }: { tool: Tool | null; onClose: () => void; onSaved: () => void }) {
  const [saved, setSaved] = useState<Tool | null>(tool);
  const [name, setName] = useState(tool?.name ?? "");
  const [description, setDescription] = useState(tool?.description ?? "");
  const [transport, setTransport] = useState<McpConfig["transport"]>(tool?.config.transport ?? "stdio");
  const [command, setCommand] = useState(tool?.config.command ?? "");
  const [args, setArgs] = useState((tool?.config.args ?? []).join("\n"));
  const [env, setEnv] = useState<Row[]>(toRows(tool?.config.env));
  const [url, setUrl] = useState(tool?.config.url ?? "");
  const [headers, setHeaders] = useState<Row[]>(toRows(tool?.config.headers));
  const [enabled, setEnabled] = useState<string[]>(tool?.config.enabled_tools ?? []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const applyPreset = (p: (typeof PRESETS)[number]) => {
    if (!name) setName(p.name);
    setTransport(p.config.transport ?? "stdio");
    setCommand(p.config.command ?? "");
    setArgs((p.config.args ?? []).join("\n"));
    setUrl(p.config.url ?? "");
    setHeaders(toRows(p.config.headers));
  };

  const config = (): McpConfig => ({
    transport,
    command,
    args: args.split("\n").map((a) => a.trim()).filter(Boolean),
    env: fromRows(env),
    url,
    headers: fromRows(headers),
    enabled_tools: enabled,
  });

  const save = async (e?: FormEvent) => {
    e?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { name, description, config: config() };
      const t = saved ? await api.updateMcpTool(saved.id, body) : await api.createMcpTool(body);
      setSaved(t);
      onSaved();
      if (!t.config.error && saved) onClose();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const refresh = async () => {
    if (!saved) return;
    setBusy(true);
    try {
      setSaved(await api.discoverMcpTools(saved.id));
      onSaved();
    } finally {
      setBusy(false);
    }
  };

  const discovered = saved?.config.discovered ?? [];
  const isOn = (n: string) => enabled.length === 0 || enabled.includes(n);
  const toggle = (n: string) => {
    const current = enabled.length === 0 ? discovered.map((t) => t.name) : enabled;
    const next = current.includes(n) ? current.filter((x) => x !== n) : [...current, n];
    setEnabled(next.length === discovered.length ? [] : next);
  };

  return (
    <Modal open onClose={onClose} title={saved ? `MCP server: ${saved.name}` : "Connect MCP server"} wide>
      <form onSubmit={save} className="space-y-4">
        {!saved && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-zinc-500">Start from:</span>
            {PRESETS.map((p) => (
              <button key={p.label} type="button" onClick={() => applyPreset(p)} className="rounded-md border border-zinc-200 px-2 py-1 hover:bg-zinc-50 dark:border-zinc-700 dark:hover:bg-zinc-800">
                {p.label}
              </button>
            ))}
          </div>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label>Name</Label>
            <Input required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. GitHub" />
          </div>
          <div>
            <Label>Transport</Label>
            <Select value={transport} onChange={(e) => setTransport(e.target.value as McpConfig["transport"])}>
              <option value="stdio">stdio (local command)</option>
              <option value="streamable_http">Streamable HTTP (remote)</option>
              <option value="sse">SSE (legacy remote)</option>
            </Select>
          </div>
        </div>
        <div>
          <Label hint="optional">Description</Label>
          <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What this server gives agents access to" />
        </div>

        {transport === "stdio" ? (
          <>
            <div>
              <Label hint="executable on the backend machine">Command</Label>
              <Input required value={command} onChange={(e) => setCommand(e.target.value)} placeholder="npx" className="font-mono text-xs" />
            </div>
            <div>
              <Label hint="one per line">Arguments</Label>
              <Textarea rows={3} className="min-h-0 font-mono text-xs" value={args} onChange={(e) => setArgs(e.target.value)} placeholder={"-y\n@modelcontextprotocol/server-filesystem\n/Users/me/projects"} />
            </div>
            <KeyValueRows label="Environment variables" hint="values may use ${ENV_VAR} from backend/.env" rows={env} onChange={setEnv} keyPh="GITHUB_TOKEN" valuePh="${GITHUB_TOKEN}" />
          </>
        ) : (
          <>
            <div>
              <Label>Server URL</Label>
              <Input required type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://mcp.example.com/mcp" className="font-mono text-xs" />
            </div>
            <KeyValueRows label="Headers" hint="values may use ${ENV_VAR}" rows={headers} onChange={setHeaders} keyPh="Authorization" valuePh="Bearer ${MY_MCP_TOKEN}" />
          </>
        )}

        {saved && (
          <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-sm font-medium">
                Tools exposed to agents <span className="font-normal text-zinc-500">({enabled.length || discovered.length}/{discovered.length})</span>
              </div>
              <Button type="button" variant="ghost" className="px-2 py-1 text-xs" onClick={refresh} disabled={busy}>
                <RefreshCw size={12} /> Re-discover
              </Button>
            </div>
            {saved.config.error && <ErrorText error={`Could not connect: ${saved.config.error}`} />}
            {!discovered.length && !saved.config.error && <p className="text-sm text-zinc-500">The server reported no tools.</p>}
            <div className="max-h-64 space-y-1 overflow-y-auto">
              {discovered.map((t) => (
                <label key={t.name} className="flex cursor-pointer gap-2.5 rounded-md p-1.5 hover:bg-zinc-50 dark:hover:bg-zinc-800/60">
                  <input type="checkbox" checked={isOn(t.name)} onChange={() => toggle(t.name)} className="mt-0.5 accent-indigo-600" />
                  <div className="min-w-0">
                    <div className="font-mono text-xs font-medium">{t.name}</div>
                    {t.description && <div className="line-clamp-2 text-xs text-zinc-500">{t.description}</div>}
                  </div>
                </label>
              ))}
            </div>
          </div>
        )}

        <ErrorText error={error} />
        <div className="flex items-center justify-end gap-2">
          {busy && <span className="mr-auto flex items-center gap-2 text-xs text-zinc-500"><Spinner size={12} /> Connecting to server…</span>}
          <Button type="button" variant="secondary" onClick={onClose}>
            {saved ? "Close" : "Cancel"}
          </Button>
          <Button type="submit" disabled={busy || !name.trim()}>
            {saved ? "Save" : "Connect & discover tools"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** Call one tool of an MCP server with hand-entered arguments. */
export function McpTestPanel({ tool, onClose }: { tool: Tool; onClose: () => void }) {
  const tools = (tool.config.discovered ?? []).filter((t) => !tool.config.enabled_tools?.length || tool.config.enabled_tools.includes(t.name));
  const [selected, setSelected] = useState(tools[0]?.name ?? "");
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const schema = tools.find((t) => t.name === selected)?.input_schema;
  const props = schema?.properties ?? {};

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const args: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(values)) {
      if (v === "" || !(k in props)) continue;
      const t = props[k]?.type;
      if (t === "number" || t === "integer") args[k] = Number(v);
      else if (t === "boolean") args[k] = v === "true";
      else if (t === "object" || t === "array") {
        try {
          args[k] = JSON.parse(v);
        } catch {
          args[k] = v;
        }
      } else args[k] = v;
    }
    try {
      setResult((await api.testTool(tool.id, args, selected)).result);
    } catch (err) {
      setResult(`Error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open onClose={onClose} title={`Test: ${tool.name}`} wide>
      {!tools.length ? (
        <p className="text-sm text-zinc-500">No tools discovered on this server.</p>
      ) : (
        <form onSubmit={run} className="space-y-3">
          <div>
            <Label>Tool</Label>
            <Select value={selected} onChange={(e) => (setSelected(e.target.value), setValues({}), setResult(null))}>
              {tools.map((t) => (
                <option key={t.name}>{t.name}</option>
              ))}
            </Select>
          </div>
          {Object.entries(props).map(([k, p]) => (
            <div key={k}>
              <Label hint={`${p.type ?? ""}${schema?.required?.includes(k) ? " · required" : ""}${p.description ? " · " + p.description : ""}`}>{k}</Label>
              <Input value={values[k] ?? ""} onChange={(e) => setValues({ ...values, [k]: e.target.value })} className={cn((p.type === "object" || p.type === "array") && "font-mono text-xs")} />
            </div>
          ))}
          <Button type="submit" disabled={busy}>
            {busy ? <Spinner size={14} /> : <Zap size={14} />} Run
          </Button>
          {result !== null && <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-zinc-100 p-3 font-mono text-xs dark:bg-zinc-800">{result}</pre>}
        </form>
      )}
    </Modal>
  );
}

export function McpBadge({ tool }: { tool: Tool }) {
  const total = tool.config.discovered?.length ?? 0;
  const on = tool.config.enabled_tools?.length || total;
  return tool.config.error ? <Badge color="red">unreachable</Badge> : <Badge color="amber">MCP · {on}/{total} tools</Badge>;
}
