"use client";

import { FlaskConical, Globe, Pencil, Plug, Plus, Trash2, Wrench, Zap } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorText, Input, Label, Modal, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { McpBadge, McpServerModal, McpTestPanel } from "@/components/McpServer";
import { PluginBadge, usePlugins } from "@/components/plugins";
import { BuildWithAIButton, useLibraryChanged } from "@/components/BuilderPanel";
import { api, HttpParam, HttpToolConfig, Tool } from "@/lib/api";

type ToolForm = { name: string; description: string; config: HttpToolConfig; headerRows: { key: string; value: string }[] };
const EMPTY: ToolForm = { name: "", description: "", config: { method: "GET", url: "", headers: {}, params: [] }, headerRows: [] };
const NEW_PARAM: HttpParam = { name: "", type: "string", description: "", required: true, location: "query" };

function TestPanel({ tool, onClose }: { tool: Tool; onClose: () => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const args: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(values)) {
      if (v === "") continue;
      const t = tool.args_schema[k]?.type;
      args[k] = t === "number" || t === "integer" ? Number(v) : t === "boolean" ? v === "true" : v;
    }
    try {
      setResult((await api.testTool(tool.id, args)).result);
    } catch (err) {
      setResult(`Error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open onClose={onClose} title={`Test: ${tool.name}`} wide>
      <form onSubmit={run} className="space-y-3">
        {Object.entries(tool.args_schema).map(([k, s]) => (
          <div key={k}>
            <Label hint={`${s.type ?? ""} ${s.description ? "· " + s.description : ""}`}>{k}</Label>
            <Input value={values[k] ?? ""} onChange={(e) => setValues({ ...values, [k]: e.target.value })} />
          </div>
        ))}
        {!Object.keys(tool.args_schema).length && <p className="text-sm text-zinc-500">This tool takes no arguments.</p>}
        <Button type="submit" disabled={busy}>
          {busy ? <Spinner size={14} /> : <Zap size={14} />} Run
        </Button>
        {result !== null && <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-zinc-100 p-3 font-mono text-xs dark:bg-zinc-800">{result}</pre>}
      </form>
    </Modal>
  );
}

export default function ToolsPage() {
  const [tools, setTools] = useState<Tool[] | null>(null);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Tool | null>(null);
  const [testing, setTesting] = useState<Tool | null>(null);
  const [mcpEditing, setMcpEditing] = useState<Tool | null | undefined>(undefined); // undefined = closed, null = new
  const [form, setForm] = useState<ToolForm>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const plugins = usePlugins();

  const load = () => api.listTools().then(setTools).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  useLibraryChanged(load);

  const setCfg = <K extends keyof HttpToolConfig>(k: K, v: HttpToolConfig[K]) => setForm((f) => ({ ...f, config: { ...f.config, [k]: v } }));
  const setParam = (i: number, patch: Partial<HttpParam>) => setCfg("params", form.config.params.map((p, j) => (j === i ? { ...p, ...patch } : p)));

  const openNew = () => {
    setEditing(null);
    setForm(EMPTY);
    setError(null);
    setOpen(true);
  };
  const openEdit = (t: Tool) => {
    const cfg = { ...EMPTY.config, ...t.config } as HttpToolConfig;
    setEditing(t);
    setForm({ name: t.name, description: t.description, config: cfg, headerRows: Object.entries(cfg.headers).map(([key, value]) => ({ key, value })) });
    setError(null);
    setOpen(true);
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const headers = Object.fromEntries(form.headerRows.filter((h) => h.key.trim()).map((h) => [h.key.trim(), h.value]));
    const body = { name: form.name, description: form.description, config: { ...form.config, headers, params: form.config.params.filter((p) => p.name.trim()) } };
    try {
      if (editing) await api.updateTool(editing.id, body);
      else await api.createTool(body);
      setOpen(false);
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const remove = async (t: Tool) => {
    if (!confirm(`Delete tool "${t.name}"? It will be removed from all agents.`)) return;
    await api.deleteTool(t.id).catch((e) => setError(e.message));
    load();
  };

  const builtins = tools?.filter((t) => t.type === "builtin") ?? [];
  const custom = tools?.filter((t) => t.type === "http") ?? [];
  const mcpServers = tools?.filter((t) => t.type === "mcp") ?? [];

  const ToolCard = ({ t }: { t: Tool }) => (
    <Card className="flex flex-col">
      <div className="flex items-center gap-2">
        {t.type === "builtin" ? <Wrench size={17} className="text-emerald-600" /> : t.type === "mcp" ? <Plug size={17} className="text-amber-600" /> : <Globe size={17} className="text-sky-600" />}
        <h3 className="truncate font-semibold">{t.name}</h3>
      </div>
      <p className="mt-2 line-clamp-2 flex-1 text-sm text-zinc-500">{t.description}</p>
      {t.type === "http" && (
        <p className="mt-2 truncate font-mono text-xs text-zinc-500">
          {t.config.method} {t.config.url}
        </p>
      )}
      {t.type === "mcp" && (
        <p className="mt-2 truncate font-mono text-xs text-zinc-500">
          {t.config.transport === "stdio" ? `${t.config.command} ${(t.config.args ?? []).join(" ")}` : t.config.url}
        </p>
      )}
      <div className="mt-4 flex items-center gap-1">
        <PluginBadge pluginId={t.plugin_id} plugins={plugins} />
        {t.type === "mcp" ? <McpBadge tool={t} /> : <Badge color={t.type === "builtin" ? "green" : "zinc"}>{t.type === "builtin" ? "built-in" : "HTTP"}</Badge>}
        <div className="ml-auto flex">
          <Button variant="ghost" className="px-2" aria-label="Test" title="Test" onClick={() => setTesting(t)}>
            <FlaskConical size={14} />
          </Button>
          {t.type !== "builtin" && (
            <>
              <Button variant="ghost" className="px-2" aria-label="Edit" onClick={() => (t.type === "mcp" ? setMcpEditing(t) : openEdit(t))}>
                <Pencil size={14} />
              </Button>
              <Button variant="danger" className="px-2" aria-label="Delete" onClick={() => remove(t)}>
                <Trash2 size={14} />
              </Button>
            </>
          )}
        </div>
      </div>
    </Card>
  );

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader
        title="Tools"
        subtitle="Actions agents can take. Built-in tools ship with the platform; connect MCP servers or describe any HTTP API."
        actions={
          <>
            <BuildWithAIButton page="tools" />
            <Button variant="secondary" onClick={() => setMcpEditing(null)}>
              <Plug size={16} /> Connect MCP server
            </Button>
            <Button onClick={openNew}>
              <Plus size={16} /> New HTTP tool
            </Button>
          </>
        }
      />
      {!open && <ErrorText error={error} />}

      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-zinc-500">Built-in</h2>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {builtins.map((t) => (
          <ToolCard key={t.id} t={t} />
        ))}
      </div>

      <h2 className="mt-10 mb-3 text-sm font-semibold uppercase tracking-wide text-zinc-500">Custom HTTP tools</h2>
      {tools && !custom.length && <p className="text-sm text-zinc-500">None yet. Connect any REST API as a tool with “New HTTP tool”.</p>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {custom.map((t) => (
          <ToolCard key={t.id} t={t} />
        ))}
      </div>

      <h2 className="mt-10 mb-3 text-sm font-semibold uppercase tracking-wide text-zinc-500">MCP servers</h2>
      {tools && !mcpServers.length && <p className="text-sm text-zinc-500">None yet. Connect a local (stdio) or remote (HTTP) MCP server to give agents all of its tools.</p>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {mcpServers.map((t) => (
          <ToolCard key={t.id} t={t} />
        ))}
      </div>

      {testing && (testing.type === "mcp" ? <McpTestPanel tool={testing} onClose={() => setTesting(null)} /> : <TestPanel tool={testing} onClose={() => setTesting(null)} />)}
      {mcpEditing !== undefined && <McpServerModal tool={mcpEditing} onClose={() => setMcpEditing(undefined)} onSaved={load} />}

      <Modal open={open} onClose={() => setOpen(false)} title={editing ? `Edit ${editing.name}` : "New HTTP tool"} wide>
        <form onSubmit={save} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label>Name</Label>
              <Input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Get weather" />
            </div>
            <div>
              <Label>Method</Label>
              <Select value={form.config.method} onChange={(e) => setCfg("method", e.target.value as HttpToolConfig["method"])}>
                {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </Select>
            </div>
          </div>
          <div>
            <Label hint="the model reads this to decide when to call the tool">Description</Label>
            <Textarea rows={2} className="min-h-0" required value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Get the current weather for a city." />
          </div>
          <div>
            <Label hint="use {param} for path parameters">URL</Label>
            <Input required value={form.config.url} onChange={(e) => setCfg("url", e.target.value)} placeholder="https://api.example.com/v1/items/{item_id}" className="font-mono text-xs" />
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <Label hint="use ${ENV_VAR} to reference secrets from backend/.env">Headers</Label>
              <Button type="button" variant="ghost" className="px-2 py-1 text-xs" onClick={() => setForm({ ...form, headerRows: [...form.headerRows, { key: "", value: "" }] })}>
                <Plus size={12} /> Add
              </Button>
            </div>
            <div className="space-y-2">
              {form.headerRows.map((h, i) => (
                <div key={i} className="flex gap-2">
                  <Input value={h.key} placeholder="Authorization" onChange={(e) => setForm({ ...form, headerRows: form.headerRows.map((r, j) => (j === i ? { ...r, key: e.target.value } : r)) })} />
                  <Input value={h.value} placeholder="Bearer ${MY_API_KEY}" onChange={(e) => setForm({ ...form, headerRows: form.headerRows.map((r, j) => (j === i ? { ...r, value: e.target.value } : r)) })} />
                  <Button type="button" variant="danger" className="px-2" aria-label="Remove header" onClick={() => setForm({ ...form, headerRows: form.headerRows.filter((_, j) => j !== i) })}>
                    <Trash2 size={14} />
                  </Button>
                </div>
              ))}
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <Label hint="inputs the model fills in">Parameters</Label>
              <Button type="button" variant="ghost" className="px-2 py-1 text-xs" onClick={() => setCfg("params", [...form.config.params, { ...NEW_PARAM }])}>
                <Plus size={12} /> Add
              </Button>
            </div>
            <div className="space-y-2">
              {form.config.params.map((p, i) => (
                <div key={i} className="grid grid-cols-12 gap-2 rounded-lg border border-zinc-200 p-2 dark:border-zinc-800">
                  <Input className="col-span-6 sm:col-span-3" value={p.name} placeholder="name" onChange={(e) => setParam(i, { name: e.target.value })} />
                  <Select className="col-span-6 sm:col-span-2" value={p.type} onChange={(e) => setParam(i, { type: e.target.value as HttpParam["type"] })}>
                    {["string", "number", "integer", "boolean"].map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </Select>
                  <Select className="col-span-5 sm:col-span-2" value={p.location} onChange={(e) => setParam(i, { location: e.target.value as HttpParam["location"] })}>
                    {["query", "path", "body", "header"].map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </Select>
                  <label className="col-span-5 flex items-center gap-1.5 text-xs sm:col-span-2">
                    <input type="checkbox" checked={p.required} onChange={(e) => setParam(i, { required: e.target.checked })} className="accent-indigo-600" /> required
                  </label>
                  <Button type="button" variant="danger" className="col-span-2 px-2 sm:col-span-1" aria-label="Remove parameter" onClick={() => setCfg("params", form.config.params.filter((_, j) => j !== i))}>
                    <Trash2 size={14} />
                  </Button>
                  <Input className="col-span-12" value={p.description} placeholder="description (helps the model)" onChange={(e) => setParam(i, { description: e.target.value })} />
                </div>
              ))}
            </div>
          </div>

          <ErrorText error={error} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit">{editing ? "Save" : "Create tool"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
