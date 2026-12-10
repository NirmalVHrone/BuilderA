"use client";

import { Braces, Brain, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { Button, Card, Textarea } from "./ui";

const TEMPLATES: [string, Record<string, unknown>][] = [
  [
    "Ticket triage",
    {
      type: "object",
      properties: {
        category: { type: "string", enum: ["billing", "technical", "account", "other"] },
        priority: { type: "integer", minimum: 1, maximum: 4 },
        summary: { type: "string" },
      },
      required: ["category", "priority", "summary"],
      additionalProperties: false,
    },
  ],
  [
    "Answer + sources",
    {
      type: "object",
      properties: { answer: { type: "string" }, sources: { type: "array", items: { type: "string" } }, confident: { type: "boolean" } },
      required: ["answer", "sources", "confident"],
      additionalProperties: false,
    },
  ],
  [
    "Extract contact",
    {
      type: "object",
      properties: { name: { type: "string" }, email: { type: "string" }, company: { type: "string" } },
      required: ["name", "email", "company"],
      additionalProperties: false,
    },
  ],
];

type Memory = { id: string; content: string; created_at: string };

function MemoryList({ agentId }: { agentId: string }) {
  const [items, setItems] = useState<Memory[] | null>(null);
  const load = useCallback(() => {
    api.listMemories(agentId).then(setItems).catch(() => setItems([]));
  }, [agentId]);
  useEffect(() => {
    load();
  }, [load]);
  const remove = (id: string) => api.deleteMemory(id).then(load);
  if (!items) return null;
  return (
    <div className="rounded-lg border border-zinc-200 dark:border-zinc-800">
      <div className="flex items-center justify-between border-b border-zinc-200 px-3 py-2 text-xs text-zinc-500 dark:border-zinc-800">
        <span>{items.length} remembered fact{items.length === 1 ? "" : "s"}</span>
      </div>
      {items.length === 0 && <p className="px-3 py-2 text-sm text-zinc-500">Nothing yet — the agent saves facts as you chat.</p>}
      {items.map((m) => (
        <div key={m.id} className="flex items-start gap-2 border-b border-zinc-100 px-3 py-2 text-sm last:border-0 dark:border-zinc-800">
          <span className="flex-1">{m.content}</span>
          <span className="shrink-0 text-[11px] text-zinc-400">{fmtTime(m.created_at)}</span>
          <button type="button" onClick={() => remove(m.id)} aria-label="Forget" className="shrink-0 text-zinc-400 hover:text-red-600">
            <Trash2 size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}

/** Memory + structured output settings for the agent form. */
export function AdvancedSettings({
  agentId,
  memory,
  schema,
  onChange,
}: {
  agentId?: string;
  memory: boolean;
  schema: Record<string, unknown>;
  onChange: (patch: { memory?: boolean; response_schema?: Record<string, unknown> }) => void;
}) {
  const hasSchema = Object.keys(schema || {}).length > 0;
  const [text, setText] = useState(hasSchema ? JSON.stringify(schema, null, 2) : "");
  const [schemaError, setSchemaError] = useState<string | null>(null);

  const applyText = (t: string) => {
    setText(t);
    if (!t.trim()) {
      setSchemaError(null);
      return onChange({ response_schema: {} });
    }
    try {
      const parsed = JSON.parse(t);
      if (parsed?.type !== "object") throw new Error('The top level must be {"type": "object", …}');
      setSchemaError(null);
      onChange({ response_schema: parsed });
    } catch (e) {
      setSchemaError((e as Error).message);
    }
  };

  return (
    <Card className="space-y-5">
      <section className="space-y-2">
        <label className="flex cursor-pointer items-start gap-3">
          <input type="checkbox" checked={memory} onChange={(e) => onChange({ memory: e.target.checked })} className="mt-1 h-4 w-4 accent-indigo-600" />
          <span>
            <span className="flex items-center gap-2 font-semibold">
              <Brain size={16} className="text-pink-600" /> Long-term memory
            </span>
            <span className="block text-sm text-zinc-500">The agent remembers facts and preferences across conversations, and can recall or forget them.</span>
          </span>
        </label>
        {memory && agentId && <MemoryList agentId={agentId} />}
      </section>

      <section className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-2 font-semibold">
            <Braces size={16} className="text-sky-600" /> Structured output
          </span>
          <div className="flex flex-wrap gap-1">
            {TEMPLATES.map(([label, t]) => (
              <Button key={label} type="button" variant="ghost" className="px-2 py-1 text-xs" onClick={() => applyText(JSON.stringify(t, null, 2))}>
                {label}
              </Button>
            ))}
            {text && (
              <Button type="button" variant="ghost" className="px-2 py-1 text-xs text-red-600" onClick={() => applyText("")}>
                Clear
              </Button>
            )}
          </div>
        </div>
        <p className="text-sm text-zinc-500">Optional JSON Schema. When set, every final answer is a JSON object matching it — useful for the API, triggers and workflows.</p>
        <Textarea rows={text ? 10 : 3} className="font-mono text-xs" value={text} onChange={(e) => applyText(e.target.value)} placeholder='{"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}' />
        {schemaError && <p className="text-xs text-red-600">{schemaError}</p>}
      </section>
    </Card>
  );
}
