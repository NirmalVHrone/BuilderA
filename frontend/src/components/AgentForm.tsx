"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { Agent, AgentInput, api, AppConfig, KnowledgeBase, Provider, ProviderCheck, Skill, Tool } from "@/lib/api";
import { AdvancedSettings } from "./AdvancedSettings";
import { Guardrails, GuardrailsEditor } from "./GuardrailsEditor";
import { fromDisabledPlugin, PluginBadge, usePlugins } from "./plugins";
import { Badge, Button, Card, ErrorText, Input, Label, PickList, Select, Spinner, Textarea } from "./ui";

const EMPTY: AgentInput = { name: "", description: "", system_prompt: "", provider: "anthropic", model: "", kb_ids: [], skill_ids: [], tool_ids: [], guardrails: {}, memory: false, response_schema: {} };

export function AgentForm({ agent }: { agent?: Agent }) {
  const router = useRouter();
  const [form, setForm] = useState<AgentInput>(agent ? { ...agent } : EMPTY);
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [tools, setTools] = useState<Tool[]>([]);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [checks, setChecks] = useState<Record<Provider, ProviderCheck> | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.checkProviders().then(setChecks).catch(() => {});
    Promise.all([api.listKbs(), api.listSkills(), api.listTools(), api.config()])
      .then(([k, s, t, c]) => {
        setKbs(k);
        setSkills(s);
        setTools(t);
        setConfig(c);
        if (!agent) setForm((f) => ({ ...f, provider: c.default_provider }));
      })
      .catch((e) => setError(e.message));
  }, [agent]);

  const plugins = usePlugins();
  const visible = <T extends { id: string; plugin_id: string | null }>(items: T[], selected: string[]) =>
    items.filter((x) => !fromDisabledPlugin(x, plugins) || selected.includes(x.id));

  const providerNote = (p: Provider) => {
    const c = checks?.[p];
    if (c) return !c.configured ? " — no key" : !c.reachable ? " — unreachable" : "";
    return config && !config.providers[p] ? " — no key" : "";
  };

  const set = <K extends keyof AgentInput>(k: K, v: AgentInput[K]) => setForm((f) => ({ ...f, [k]: v }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const saved = agent ? await api.updateAgent(agent.id, form) : await api.createAgent(form);
      router.push(`/agents/${saved.id}`);
    } catch (err) {
      setError((err as Error).message);
      setSaving(false);
    }
  };

  const libraryLink = (href: string, label: string) => (
    <>
      Your library is empty. <Link href={href} className="text-indigo-600 underline">{label}</Link>
    </>
  );

  return (
    <form onSubmit={submit} className="space-y-6">
      <Card className="space-y-4">
        <h2 className="font-semibold">Basics</h2>
        <div>
          <Label>Name</Label>
          <Input required value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. HR Policy Assistant" />
        </div>
        <div>
          <Label hint="What does this agent do? Also shown to the model as its role.">Description</Label>
          <Textarea rows={2} className="min-h-0" value={form.description} onChange={(e) => set("description", e.target.value)} placeholder="Answers employee questions about leave, travel and benefits." />
        </div>
        <div>
          <Label hint="optional">Instructions / system prompt</Label>
          <Textarea rows={5} value={form.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} placeholder="You are a friendly HR assistant. Keep answers short and always cite the policy you used." />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label>Provider</Label>
            <Select value={form.provider} onChange={(e) => set("provider", e.target.value as Provider)}>
              <option value="anthropic">Anthropic (Claude){providerNote("anthropic")}</option>
              <option value="openai">OpenAI{providerNote("openai")}</option>
            </Select>
          </div>
          <div>
            <Label hint="blank = default">Model</Label>
            <Input value={form.model} onChange={(e) => set("model", e.target.value)} placeholder={config?.default_models[form.provider] ?? ""} />
          </div>
        </div>
        {checks && !checks[form.provider].reachable && (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-300">
            {form.provider === "openai" ? "OpenAI" : "Anthropic"} can&apos;t be used right now: {checks[form.provider].error}
          </p>
        )}
      </Card>

      <Card className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Knowledge bases</h2>
          <span className="text-xs text-zinc-500">{form.kb_ids.length} selected</span>
        </div>
        <PickList
          items={visible(kbs, form.kb_ids)}
          selected={form.kb_ids}
          onChange={(v) => set("kb_ids", v)}
          empty={libraryLink("/knowledge", "Create a knowledge base")}
          meta={(kb) => (
            <>
              <Badge>{kb.source_count} sources</Badge>
              <PluginBadge pluginId={kb.plugin_id} plugins={plugins} />
            </>
          )}
        />
      </Card>

      <Card className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Skills</h2>
          <span className="text-xs text-zinc-500">{form.skill_ids.length} selected</span>
        </div>
        <PickList
          items={visible(skills, form.skill_ids)}
          selected={form.skill_ids}
          onChange={(v) => set("skill_ids", v)}
          empty={libraryLink("/skills", "Create a skill")}
          meta={(s) => (
            <>
              <Badge color={s.type === "subagent" ? "amber" : "indigo"}>{s.type === "subagent" ? "sub-agent" : "instructions"}</Badge>
              <PluginBadge pluginId={s.plugin_id} plugins={plugins} />
            </>
          )}
        />
      </Card>

      <Card className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Tools</h2>
          <span className="text-xs text-zinc-500">{form.tool_ids.length} selected</span>
        </div>
        <PickList
          items={visible(tools, form.tool_ids)}
          selected={form.tool_ids}
          onChange={(v) => set("tool_ids", v)}
          empty={libraryLink("/tools", "Add a tool")}
          meta={(t) => (
            <>
              <Badge color={t.type === "builtin" ? "green" : t.type === "mcp" ? "amber" : "zinc"}>{t.type === "builtin" ? "built-in" : t.type === "mcp" ? `MCP · ${t.config.enabled_tools?.length || t.config.discovered?.length || 0} tools` : "HTTP"}</Badge>
              <PluginBadge pluginId={t.plugin_id} plugins={plugins} />
            </>
          )}
        />
      </Card>

      <GuardrailsEditor value={(form.guardrails ?? {}) as Guardrails} onChange={(g) => set("guardrails", g as Record<string, unknown>)} />

      <AdvancedSettings
        agentId={agent?.id}
        memory={form.memory ?? false}
        schema={form.response_schema ?? {}}
        onChange={(patch) => setForm((f) => ({ ...f, ...patch }))}
      />

      <ErrorText error={error} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={() => router.back()}>
          Cancel
        </Button>
        <Button type="submit" disabled={saving || !form.name.trim()}>
          {saving && <Spinner size={14} />} {agent ? "Save changes" : "Create agent"}
        </Button>
      </div>
    </form>
  );
}
