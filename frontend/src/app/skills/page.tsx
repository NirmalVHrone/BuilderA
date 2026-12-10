"use client";

import { Bot, BookOpen, Pencil, Plus, ScrollText, Sparkles, Trash2, Wrench } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { Badge, Button, Card, cn, EmptyState, ErrorText, Input, Label, Modal, PageHeader, PickList, Select, Textarea } from "@/components/ui";
import { BuildWithAIButton, useLibraryChanged } from "@/components/BuilderPanel";
import { PluginBadge, usePlugins } from "@/components/plugins";
import { api, AppConfig, KnowledgeBase, Skill, Tool } from "@/lib/api";

type SkillInput = Omit<Skill, "id" | "created_at" | "plugin_id">;
const EMPTY: SkillInput = { name: "", description: "", type: "instructions", instructions: "", provider: "", model: "", tool_ids: [], kb_ids: [] };

export default function SkillsPage() {
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [tools, setTools] = useState<Tool[]>([]);
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [editing, setEditing] = useState<Skill | null>(null);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<SkillInput>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const plugins = usePlugins();

  const load = () => api.listSkills().then(setSkills).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    api.listTools().then(setTools).catch(() => {});
    api.listKbs().then(setKbs).catch(() => {});
    api.config().then(setConfig).catch(() => {});
  }, []);

  const set = <K extends keyof SkillInput>(k: K, v: SkillInput[K]) => setForm((f) => ({ ...f, [k]: v }));

  const openNew = () => {
    setEditing(null);
    setForm(EMPTY);
    setError(null);
    setOpen(true);
  };
  const openEdit = (s: Skill) => {
    setEditing(s);
    const { name, description, type, instructions, provider, model, tool_ids, kb_ids } = s;
    setForm({ name, description, type, instructions, provider, model, tool_ids, kb_ids });
    setError(null);
    setOpen(true);
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      if (editing) await api.updateSkill(editing.id, form);
      else await api.createSkill(form);
      setOpen(false);
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const remove = async (s: Skill) => {
    if (!confirm(`Delete skill "${s.name}"? It will be removed from all agents.`)) return;
    await api.deleteSkill(s.id).catch((e) => setError(e.message));
    load();
  };

  useLibraryChanged(load);

  const newButton = (
    <Button onClick={openNew}>
      <Plus size={16} /> New skill
    </Button>
  );
  const isSub = form.type === "subagent";

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader
        title="Skills"
        subtitle="Reusable know-how. Instruction skills are playbooks the agent loads when relevant; sub-agent skills are specialists it can delegate to."
        actions={
          <>
            <BuildWithAIButton page="skills" />
            {newButton}
          </>
        }
      />
      {!open && <ErrorText error={error} />}
      {skills?.length === 0 && <EmptyState icon={<Sparkles size={36} />} title="No skills yet" body="Create an instruction playbook or a specialist sub-agent." action={newButton} />}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {skills?.map((s) => (
          <Card key={s.id} className="flex flex-col">
            <div className="flex items-center gap-2">
              {s.type === "subagent" ? <Bot size={18} className="text-amber-600" /> : <ScrollText size={18} className="text-indigo-600" />}
              <h3 className="truncate font-semibold">{s.name}</h3>
            </div>
            <p className="mt-2 line-clamp-3 flex-1 text-sm text-zinc-500">{s.description || "No description"}</p>
            <div className="mt-4 flex flex-wrap items-center gap-1.5">
              <Badge color={s.type === "subagent" ? "amber" : "indigo"}>{s.type === "subagent" ? "sub-agent" : "instructions"}</Badge>
              <PluginBadge pluginId={s.plugin_id} plugins={plugins} />
              {s.type === "subagent" && (
                <>
                  <Badge>
                    <Wrench size={11} /> {s.tool_ids.length}
                  </Badge>
                  <Badge>
                    <BookOpen size={11} /> {s.kb_ids.length}
                  </Badge>
                </>
              )}
              <div className="ml-auto flex">
                <Button variant="ghost" className="px-2" aria-label="Edit" onClick={() => openEdit(s)}>
                  <Pencil size={14} />
                </Button>
                <Button variant="danger" className="px-2" aria-label="Delete" onClick={() => remove(s)}>
                  <Trash2 size={14} />
                </Button>
              </div>
            </div>
          </Card>
        ))}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title={editing ? `Edit ${editing.name}` : "New skill"} wide>
        <form onSubmit={save} className="space-y-4">
          <div className="grid grid-cols-2 gap-2">
            {(["instructions", "subagent"] as const).map((t) => (
              <button
                type="button"
                key={t}
                onClick={() => set("type", t)}
                className={cn(
                  "rounded-lg border p-3 text-left",
                  form.type === t ? "border-indigo-500 bg-indigo-50/60 dark:bg-indigo-950/40" : "border-zinc-200 dark:border-zinc-800",
                )}
              >
                <div className="flex items-center gap-2 text-sm font-medium">
                  {t === "subagent" ? <Bot size={15} /> : <ScrollText size={15} />}
                  {t === "subagent" ? "Sub-agent" : "Instructions"}
                </div>
                <p className="mt-1 text-xs text-zinc-500">
                  {t === "subagent" ? "A specialist agent with its own prompt, tools and knowledge." : "A markdown playbook the agent loads on demand."}
                </p>
              </button>
            ))}
          </div>
          <div>
            <Label>Name</Label>
            <Input required value={form.name} onChange={(e) => set("name", e.target.value)} placeholder={isSub ? "e.g. Research analyst" : "e.g. Write release notes"} />
          </div>
          <div>
            <Label hint="tells the agent when to use this skill">Description</Label>
            <Input value={form.description} onChange={(e) => set("description", e.target.value)} placeholder="Use when the user asks to…" />
          </div>
          <div>
            <Label>{isSub ? "Sub-agent system prompt" : "Instructions (markdown)"}</Label>
            <Textarea
              rows={8}
              className="font-mono text-xs"
              value={form.instructions}
              onChange={(e) => set("instructions", e.target.value)}
              placeholder={isSub ? "You are a meticulous research analyst. Gather facts, cite sources…" : "## Steps\n1. …\n2. …\n\n## Output format\n…"}
            />
          </div>
          {isSub && (
            <>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <Label>Provider</Label>
                  <Select value={form.provider} onChange={(e) => set("provider", e.target.value)}>
                    <option value="">Same as parent agent</option>
                    <option value="anthropic">Anthropic (Claude)</option>
                    <option value="openai">OpenAI</option>
                  </Select>
                </div>
                <div>
                  <Label hint="blank = default">Model</Label>
                  <Input value={form.model} onChange={(e) => set("model", e.target.value)} placeholder={form.provider ? config?.default_models[form.provider as "anthropic" | "openai"] : "inherit"} />
                </div>
              </div>
              <div>
                <Label>Sub-agent tools</Label>
                <PickList items={tools} selected={form.tool_ids} onChange={(v) => set("tool_ids", v)} empty="No tools in the library yet." />
              </div>
              <div>
                <Label>Sub-agent knowledge bases</Label>
                <PickList items={kbs} selected={form.kb_ids} onChange={(v) => set("kb_ids", v)} empty="No knowledge bases yet." />
              </div>
            </>
          )}
          <ErrorText error={error} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!form.name.trim()}>
              {editing ? "Save" : "Create skill"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
