"use client";

import { AlertTriangle, BookOpen, Bot, Check, Download, FileUp, Folder, GitBranch, Globe, Info, Link2, Package, Puzzle, Sparkles, Trash2, Upload, Wrench, X } from "lucide-react";
import { ChangeEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, cn, EmptyState, ErrorText, Input, Label, Modal, PageHeader, PickList, Spinner, Textarea } from "@/components/ui";
import { BuildWithAIButton } from "@/components/BuilderPanel";
import { Agent, api, KnowledgeBase, Plugin, PluginPreview, PluginSource, Skill, Tool } from "@/lib/api";

type Example = { id: string; name: string; description: string; version: string; format: string };

function Counts({ c }: { c: Plugin["contents"] }) {
  const items: [number, ReactNode, string][] = [
    [c.agents, <Bot key="a" size={12} />, "agents"],
    [c.knowledge_bases, <BookOpen key="k" size={12} />, "knowledge bases"],
    [c.skills, <Sparkles key="s" size={12} />, "skills"],
    [c.tools, <Wrench key="t" size={12} />, "tools"],
  ];
  return (
    <div className="flex flex-wrap gap-1.5">
      {items
        .filter(([n]) => n > 0)
        .map(([n, icon, label]) => (
          <Badge key={label}>
            {icon} {n} {label}
          </Badge>
        ))}
    </div>
  );
}

function EnvList({ env }: { env: { name: string; set: boolean }[] }) {
  if (!env.length) return null;
  return (
    <div className="flex flex-wrap gap-1.5">
      {env.map((e) => (
        <Badge key={e.name} color={e.set ? "green" : "amber"}>
          {e.set ? <Check size={11} /> : <AlertTriangle size={11} />}
          <span className="font-mono">{e.name}</span> {e.set ? "set" : "missing"}
        </Badge>
      ))}
    </div>
  );
}

function FormatBadge({ format }: { format: string }) {
  if (format === "claude") return <Badge color="amber">Claude Code plugin</Badge>;
  if (format === "folder") return <Badge color="indigo"><Folder size={11} /> folder</Badge>;
  return <Badge>JSON</Badge>;
}

// ---------------------------------------------------------------- install

function Section({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <div>
      <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500">
        {icon} {title}
      </div>
      <ul className="space-y-0.5 text-sm">{children}</ul>
    </div>
  );
}

function PreviewView({ p }: { p: PluginPreview }) {
  return (
    <div className="space-y-4">
      <div>
        <div className="flex flex-wrap items-baseline gap-2">
          <h3 className="text-lg font-semibold">{p.name}</h3>
          <span className="text-sm text-zinc-500">v{p.version}</span>
          <FormatBadge format={p.format} />
          {p.author && <span className="text-sm text-zinc-500">by {p.author}</span>}
        </div>
        {p.description && <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">{p.description}</p>}
      </div>
      {p.already_installed && (
        <p className="rounded-lg bg-indigo-50 px-3 py-2 text-sm text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200">
          Version {p.already_installed.version} is installed. Installing will <b>update</b> it: its items are replaced, and your own agents that use
          them are re-linked to the new versions. Conversations with the plugin&apos;s own agents are removed.
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {p.agents.length > 0 && (
          <Section title="Agents" icon={<Bot size={12} />}>
            {p.agents.map((a) => (
              <li key={a.name}>{a.name}</li>
            ))}
          </Section>
        )}
        {p.knowledge_bases.length > 0 && (
          <Section title="Knowledge bases" icon={<BookOpen size={12} />}>
            {p.knowledge_bases.map((k) => (
              <li key={k.name}>
                {k.name} <span className="text-zinc-500">· {k.sources} sources{k.urls ? ` (${k.urls} URLs fetched on install)` : ""}</span>
              </li>
            ))}
          </Section>
        )}
        {p.skills.length > 0 && (
          <Section title="Skills" icon={<Sparkles size={12} />}>
            {p.skills.map((s) => (
              <li key={s.name}>
                {s.name} <span className="text-zinc-500">· {s.type === "subagent" ? "sub-agent" : "instructions"}</span>
              </li>
            ))}
          </Section>
        )}
        {(p.tools.length > 0 || p.builtin_tools.length > 0) && (
          <Section title="Tools" icon={<Wrench size={12} />}>
            {p.tools.map((t) => (
              <li key={t.name}>
                {t.name} <span className="text-zinc-500">· {t.type.toUpperCase()} · {t.detail}</span>
              </li>
            ))}
            {p.builtin_tools.length > 0 && <li className="text-zinc-500">uses built-in: {p.builtin_tools.join(", ")}</li>}
          </Section>
        )}
      </div>
      {p.requires_env.length > 0 && (
        <div>
          <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">Required in backend/.env</div>
          <EnvList env={p.requires_env} />
        </div>
      )}
      {p.notes.length > 0 && (
        <details className="rounded-lg border border-zinc-200 px-3 py-2 text-sm dark:border-zinc-800">
          <summary className="flex cursor-pointer items-center gap-1.5 text-zinc-700 dark:text-zinc-300">
            <Info size={14} /> {p.notes.length} import note{p.notes.length > 1 ? "s" : ""} — parts that were converted or skipped
          </summary>
          <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-zinc-600 dark:text-zinc-400">
            {p.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </details>
      )}
      {p.files && p.files.length > 0 && (
        <details className="rounded-lg border border-zinc-200 px-3 py-2 text-sm dark:border-zinc-800">
          <summary className="flex cursor-pointer items-center gap-1.5 text-zinc-700 dark:text-zinc-300">
            <Folder size={14} /> {p.files.length} files in the plugin folder
          </summary>
          <pre className="mt-2 max-h-56 overflow-auto font-mono text-xs text-zinc-600 dark:text-zinc-400">{p.files.join("\n")}</pre>
        </details>
      )}
      {p.warnings.map((w) => (
        <p key={w} className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" /> <span>{w}</span>
        </p>
      ))}
    </div>
  );
}

function InstallModal({ initial, onClose, onInstalled }: { initial: PluginSource | null; onClose: () => void; onInstalled: () => void }) {
  const [tab, setTab] = useState<"file" | "url" | "git" | "path" | "paste">("file");
  const [url, setUrl] = useState("");
  const [git, setGit] = useState({ url: "", ref: "", subdir: "" });
  const [path, setPath] = useState("");
  const [paste, setPaste] = useState("");
  const [source, setSource] = useState<PluginSource | null>(null);
  const [preview, setPreview] = useState<PluginPreview | null>(null);
  const [busy, setBusy] = useState(!!initial);
  const [error, setError] = useState<string | null>(null);

  const fetchPreview = useCallback(async (src: PluginSource) => {
    try {
      setPreview(await api.previewPlugin(src));
      setSource(src);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);

  const load = (src: PluginSource) => {
    setBusy(true);
    setError(null);
    fetchPreview(src);
  };

  // Opening the dialog for an example: load its preview straight away.
  useEffect(() => {
    if (!initial) return;
    let cancelled = false;
    api
      .previewPlugin(initial)
      .then((p) => {
        if (cancelled) return;
        setPreview(p);
        setSource(initial);
      })
      .catch((e) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setBusy(false));
    return () => {
      cancelled = true;
    };
  }, [initial]);

  const parseAndLoad = (text: string) => {
    try {
      load({ manifest: JSON.parse(text) });
    } catch {
      setError("That is not valid JSON.");
    }
  };

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".zip")) return parseAndLoad(await file.text());
    setBusy(true);
    setError(null);
    try {
      const { upload } = await api.uploadPluginZip(file);
      fetchPreview({ upload });
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  const install = async () => {
    if (!source || !preview) return;
    setBusy(true);
    setError(null);
    try {
      await api.installPlugin(source, !!preview.already_installed);
      onInstalled();
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal open onClose={onClose} title={preview ? "Review plugin" : "Install plugin"} wide>
      {!preview ? (
        <div className="space-y-4">
          <div className="flex gap-1 rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800">
            {(
              [
                ["file", "Upload", FileUp],
                ["url", "URL", Link2],
                ["git", "Git repo", GitBranch],
                ["path", "Folder", Folder],
                ["paste", "Paste JSON", Package],
              ] as const
            ).map(([key, label, Icon]) => (
              <button
                key={key}
                onClick={() => setTab(key)}
                className={cn(
                  "flex flex-1 items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium",
                  tab === key ? "bg-white shadow-sm dark:bg-zinc-900" : "text-zinc-600 dark:text-zinc-400",
                )}
              >
                <Icon size={14} /> {label}
              </button>
            ))}
          </div>
          {tab === "file" && (
            <label className="flex cursor-pointer flex-col items-center rounded-lg border-2 border-dashed border-zinc-300 px-6 py-10 text-center hover:border-zinc-400 dark:border-zinc-700">
              {busy ? <Spinner size={24} /> : <Upload size={28} className="text-zinc-400" />}
              <span className="mt-2 text-sm font-medium">Choose a plugin file</span>
              <span className="mt-1 text-xs text-zinc-500">.zip of a plugin folder (Agent Builder or Claude Code) or a .json plugin</span>
              <input type="file" accept=".zip,.json,application/zip,application/json" className="hidden" onChange={onFile} />
            </label>
          )}
          {tab === "url" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                load({ url: url.trim() });
              }}
              className="flex gap-2"
            >
              <Input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/my-plugin.zip or .json" />
              <Button type="submit" disabled={busy}>
                {busy && <Spinner size={14} />} Load
              </Button>
            </form>
          )}
          {tab === "git" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                load({ git: { url: git.url.trim(), ref: git.ref.trim(), subdir: git.subdir.trim() } });
              }}
              className="space-y-3"
            >
              <div>
                <Label>Repository URL</Label>
                <Input required value={git.url} onChange={(e) => setGit({ ...git, url: e.target.value })} placeholder="https://github.com/org/repo" />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <Label hint="optional">Branch or tag</Label>
                  <Input value={git.ref} onChange={(e) => setGit({ ...git, ref: e.target.value })} placeholder="main" />
                </div>
                <div>
                  <Label hint="if the repo has several plugins">Plugin folder</Label>
                  <Input value={git.subdir} onChange={(e) => setGit({ ...git, subdir: e.target.value })} placeholder="plugins/my-plugin" />
                </div>
              </div>
              <div className="flex justify-end">
                <Button type="submit" disabled={busy || !git.url.trim()}>
                  {busy && <Spinner size={14} />} Clone & review
                </Button>
              </div>
            </form>
          )}
          {tab === "path" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                load({ path: path.trim() });
              }}
              className="space-y-2"
            >
              <div className="flex gap-2">
                <Input required value={path} onChange={(e) => setPath(e.target.value)} placeholder="/Users/me/plugins/my-plugin" className="font-mono text-xs" />
                <Button type="submit" disabled={busy}>
                  {busy && <Spinner size={14} />} Review
                </Button>
              </div>
              <p className="text-xs text-zinc-500">A plugin folder on the machine running the backend — handy while you author a plugin.</p>
            </form>
          )}
          {tab === "paste" && (
            <div className="space-y-2">
              <Textarea rows={10} className="font-mono text-xs" value={paste} onChange={(e) => setPaste(e.target.value)} placeholder='{"format": "agent-builder-plugin", "name": "...", ...}' />
              <div className="flex justify-end">
                <Button onClick={() => parseAndLoad(paste)} disabled={busy || !paste.trim()}>
                  Review
                </Button>
              </div>
            </div>
          )}
          {initial && busy && (
            <div className="flex items-center gap-2 text-sm text-zinc-500">
              <Spinner size={14} /> Loading…
            </div>
          )}
          <ErrorText error={error} />
        </div>
      ) : (
        <div className="space-y-4">
          <PreviewView p={preview} />
          <ErrorText error={error} />
          <div className="flex justify-end gap-2 border-t border-zinc-200 pt-4 dark:border-zinc-800">
            <Button variant="secondary" onClick={() => (initial ? onClose() : (setPreview(null), setSource(null)))}>
              {initial ? "Cancel" : "Back"}
            </Button>
            <Button onClick={install} disabled={busy}>
              {busy && <Spinner size={14} />} {preview.already_installed ? `Update to v${preview.version}` : "Install"}
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}

// ---------------------------------------------------------------- export

function ExportModal({ onClose }: { onClose: () => void }) {
  const [meta, setMeta] = useState({ name: "", version: "1.0.0", description: "", author: "" });
  const [format, setFormat] = useState<"folder" | "json">("folder");
  const [agents, setAgents] = useState<Agent[]>([]);
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [tools, setTools] = useState<Tool[]>([]);
  const [sel, setSel] = useState({ agent_ids: [] as string[], kb_ids: [] as string[], skill_ids: [] as string[], tool_ids: [] as string[] });
  const [warnings, setWarnings] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.listAgents(), api.listKbs(), api.listSkills(), api.listTools()])
      .then(([a, k, s, t]) => {
        setAgents(a);
        setKbs(k);
        setSkills(s);
        setTools(t.filter((x) => x.type !== "builtin"));
      })
      .catch((e) => setError(e.message));
  }, []);

  const total = sel.agent_ids.length + sel.kb_ids.length + sel.skill_ids.length + sel.tool_ids.length;

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.exportPlugin({ ...meta, ...sel });
      const blob = format === "folder" ? await api.packPlugin(res.manifest) : new Blob([JSON.stringify(res.manifest, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = format === "folder" ? res.filename.replace(/\.plugin\.json$/, ".zip") : res.filename;
      a.click();
      URL.revokeObjectURL(a.href);
      setWarnings(res.warnings);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (warnings) {
    return (
      <Modal open onClose={onClose} title="Plugin exported">
        <div className="space-y-3">
          <p className="flex items-center gap-2 text-sm">
            <Check size={16} className="text-emerald-600" /> The plugin file was downloaded.
          </p>
          {warnings.map((w) => (
            <p key={w} className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
              <AlertTriangle size={16} className="mt-0.5 shrink-0" /> <span>{w}</span>
            </p>
          ))}
          <div className="flex justify-end">
            <Button onClick={onClose}>Done</Button>
          </div>
        </div>
      </Modal>
    );
  }

  return (
    <Modal open onClose={onClose} title="Export as plugin" wide>
      <div className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label>Plugin name</Label>
            <Input value={meta.name} onChange={(e) => setMeta({ ...meta, name: e.target.value })} placeholder="e.g. Sales Assistant" />
          </div>
          <div>
            <Label>Version</Label>
            <Input value={meta.version} onChange={(e) => setMeta({ ...meta, version: e.target.value })} />
          </div>
          <div>
            <Label hint="optional">Author</Label>
            <Input value={meta.author} onChange={(e) => setMeta({ ...meta, author: e.target.value })} />
          </div>
          <div>
            <Label hint="optional">Description</Label>
            <Input value={meta.description} onChange={(e) => setMeta({ ...meta, description: e.target.value })} />
          </div>
        </div>
        <div>
          <Label>Format</Label>
          <div className="grid gap-2 sm:grid-cols-2">
            {(
              [
                ["folder", "Plugin folder (.zip)", "Editable files: plugin.json, agents/*.md, skills/*/SKILL.md, tools/*.json, .mcp.json, knowledge/. Best for git and hand-editing."],
                ["json", "Single file (.json)", "Everything in one JSON file. Easiest to email or paste."],
              ] as const
            ).map(([key, label, hint]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFormat(key)}
                className={cn("rounded-lg border p-3 text-left", format === key ? "border-indigo-500 bg-indigo-50/60 dark:bg-indigo-950/40" : "border-zinc-200 dark:border-zinc-800")}
              >
                <div className="text-sm font-medium">{label}</div>
                <p className="mt-1 text-xs text-zinc-500">{hint}</p>
              </button>
            ))}
          </div>
        </div>
        <p className="rounded-lg bg-zinc-50 px-3 py-2 text-xs text-zinc-600 dark:bg-zinc-800/60 dark:text-zinc-400">
          Pick what to include. Everything a selected agent or skill uses is added automatically. Knowledge files are embedded in the plugin; secrets
          are never exported — tools keep their <span className="font-mono">${"{ENV_VAR}"}</span> references.
        </p>
        {(
          [
            ["Agents", agents, "agent_ids"],
            ["Knowledge bases", kbs, "kb_ids"],
            ["Skills", skills, "skill_ids"],
            ["Tools (HTTP & MCP)", tools, "tool_ids"],
          ] as const
        ).map(([label, items, key]) => (
          <div key={key}>
            <Label>{label}</Label>
            <PickList items={items as { id: string; name: string; description: string }[]} selected={sel[key]} onChange={(v) => setSel({ ...sel, [key]: v })} empty={`No ${label.toLowerCase()} yet.`} />
          </div>
        ))}
        <ErrorText error={error} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={run} disabled={busy || !meta.name.trim() || total === 0}>
            {busy ? <Spinner size={14} /> : <Download size={14} />} Export
          </Button>
        </div>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- page

export default function PluginsPage() {
  const [plugins, setPlugins] = useState<Plugin[] | null>(null);
  const [examples, setExamples] = useState<Example[]>([]);
  const [installing, setInstalling] = useState<{ initial: PluginSource | null } | null>(null);
  const [exporting, setExporting] = useState(false);
  const [expanded, setExpanded] = useState<Plugin | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.listPlugins().then(setPlugins).catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    load();
    api.listPluginExamples().then(setExamples).catch(() => {});
  }, [load]);

  const toggle = async (p: Plugin) => {
    await api.setPluginEnabled(p.id, !p.enabled).catch((e) => setError(e.message));
    load();
  };

  const uninstall = async (p: Plugin) => {
    const c = p.contents;
    if (!confirm(`Uninstall "${p.name}"?\n\nThis deletes its ${c.agents} agent(s) (and their conversations), ${c.knowledge_bases} knowledge base(s), ${c.skills} skill(s) and ${c.tools} tool(s). Your own agents keep working without them.`)) return;
    await api.uninstallPlugin(p.id).catch((e) => setError(e.message));
    load();
  };

  const showItems = async (p: Plugin) => setExpanded(await api.getPlugin(p.id));

  const installedNames = new Set(plugins?.map((p) => p.name));

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader
        title="Plugins"
        subtitle="Bundles of agents, knowledge bases, skills and tools you can install in one step — or export your own to share."
        actions={
          <>
            <BuildWithAIButton page="plugins" />
            <Button variant="secondary" onClick={() => setExporting(true)}>
              <Download size={16} /> Export
            </Button>
            <Button onClick={() => setInstalling({ initial: null })}>
              <Upload size={16} /> Install plugin
            </Button>
          </>
        }
      />
      <ErrorText error={error} />

      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-zinc-500">Installed</h2>
      {plugins?.length === 0 && (
        <EmptyState icon={<Puzzle size={36} />} title="No plugins installed" body="Install a plugin file, load one from a URL, or try an example below." />
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {plugins?.map((p) => (
          <Card key={p.id} className={cn("flex flex-col", !p.enabled && "opacity-70")}>
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
                <Puzzle size={20} />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-2">
                  <h3 className="font-semibold">{p.name}</h3>
                  <span className="text-xs text-zinc-500">v{p.version}</span>
                  <FormatBadge format={p.format} />
                  {!p.enabled && <Badge>disabled</Badge>}
                </div>
                <p className="truncate text-xs text-zinc-500">
                  {p.author ? `by ${p.author} · ` : ""}
                  {p.source.startsWith("url:") ? (
                    <>
                      <Globe size={10} className="inline" /> {p.source.slice(4)}
                    </>
                  ) : p.source.startsWith("git:") ? (
                    <>
                      <GitBranch size={10} className="inline" /> {p.source.slice(4)}
                    </>
                  ) : p.source.startsWith("path:") ? (
                    <>
                      <Folder size={10} className="inline" /> {p.source.slice(5)}
                    </>
                  ) : p.source.startsWith("example:") ? (
                    "example"
                  ) : p.source === "upload" ? (
                    "uploaded .zip"
                  ) : (
                    "from file"
                  )}
                </p>
              </div>
              <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-600 dark:text-zinc-400">
                <input type="checkbox" className="peer sr-only" checked={p.enabled} onChange={() => toggle(p)} aria-label={p.enabled ? "Disable plugin" : "Enable plugin"} />
                <span className="relative h-5 w-9 rounded-full bg-zinc-300 transition-colors after:absolute after:top-0.5 after:left-0.5 after:h-4 after:w-4 after:rounded-full after:bg-white after:transition-transform peer-checked:bg-indigo-600 peer-checked:after:translate-x-4 dark:bg-zinc-700" />
              </label>
            </div>
            {p.description && <p className="mt-3 text-sm text-zinc-600 dark:text-zinc-400">{p.description}</p>}
            <div className="mt-3 space-y-2">
              <Counts c={p.contents} />
              <EnvList env={p.requires_env} />
            </div>
            <div className="mt-4 flex items-center gap-1 border-t border-zinc-100 pt-3 dark:border-zinc-800">
              <Button variant="ghost" className="text-xs" onClick={() => showItems(p)}>
                View contents
              </Button>
              <Button variant="danger" className="ml-auto text-xs" onClick={() => uninstall(p)}>
                <Trash2 size={14} /> Uninstall
              </Button>
            </div>
          </Card>
        ))}
      </div>

      {examples.length > 0 && (
        <>
          <h2 className="mt-10 mb-3 text-sm font-semibold uppercase tracking-wide text-zinc-500">Examples</h2>
          <div className="grid gap-4 md:grid-cols-2">
            {examples.map((e) => (
              <Card key={e.id} className="flex flex-col">
                <div className="flex items-baseline gap-2">
                  <h3 className="font-semibold">{e.name}</h3>
                  <span className="text-xs text-zinc-500">v{e.version}</span>
                  <FormatBadge format={e.format} />
                </div>
                <p className="mt-2 flex-1 text-sm text-zinc-600 dark:text-zinc-400">{e.description}</p>
                <div className="mt-4">
                  <Button variant="secondary" onClick={() => setInstalling({ initial: { example: e.id } })}>
                    {installedNames.has(e.name) ? "Reinstall / update" : "Install"}
                  </Button>
                </div>
              </Card>
            ))}
          </div>
        </>
      )}

      {installing && <InstallModal initial={installing.initial} onClose={() => setInstalling(null)} onInstalled={load} />}
      {exporting && <ExportModal onClose={() => setExporting(false)} />}
      {expanded && (
        <Modal open onClose={() => setExpanded(null)} title={`${expanded.name} v${expanded.version}`}>
          <div className="space-y-3 text-sm">
            {(
              [
                ["Agents", expanded.items?.agents, Bot],
                ["Knowledge bases", expanded.items?.knowledge_bases, BookOpen],
                ["Skills", expanded.items?.skills, Sparkles],
                ["Tools", expanded.items?.tools, Wrench],
              ] as const
            )
              .filter(([, list]) => list && list.length)
              .map(([label, list, Icon]) => (
                <div key={label}>
                  <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                    <Icon size={12} /> {label}
                  </div>
                  <ul>
                    {list!.map((x) => (
                      <li key={x.id}>{x.name}</li>
                    ))}
                  </ul>
                </div>
              ))}
            <p className="text-xs text-zinc-500">These items appear in your library tagged with the plugin name. You can use them in your own agents.</p>
            <div className="flex justify-end">
              <Button variant="secondary" onClick={() => setExpanded(null)}>
                <X size={14} /> Close
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
