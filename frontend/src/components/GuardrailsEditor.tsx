"use client";

import { ShieldCheck } from "lucide-react";
import { Card, Input, Label, Select, Textarea } from "./ui";

export interface Guardrails {
  approval_tools?: string[];
  approval_http_methods?: string[];
  pii?: string[];
  pii_strategy?: "redact" | "mask" | "hash" | "block";
  pii_tool_results?: boolean;
  max_tool_calls?: number | null;
  max_model_calls?: number | null;
  blocked_topics?: string[];
  blocked_message?: string;
}

const METHODS = ["POST", "PUT", "PATCH", "DELETE"];
const PII = [
  ["email", "Email addresses"],
  ["phone", "Phone numbers"],
  ["credit_card", "Card numbers"],
  ["ip", "IP addresses"],
] as const;

const list = (s: string) =>
  s
    .split(/[\n,]/)
    .map((x) => x.trim())
    .filter(Boolean);

function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4 accent-indigo-600" />
      {children}
    </label>
  );
}

/** Edits Agent.guardrails: approvals, personal-data protection, limits, blocked topics. */
export function GuardrailsEditor({ value, onChange }: { value: Guardrails; onChange: (g: Guardrails) => void }) {
  const g = value || {};
  const set = <K extends keyof Guardrails>(k: K, v: Guardrails[K]) => onChange({ ...g, [k]: v });
  const toggle = (k: "approval_http_methods" | "pii", item: string, on: boolean) =>
    set(k, on ? [...(g[k] ?? []), item] : (g[k] ?? []).filter((x) => x !== item));
  const active =
    (g.approval_tools?.length ?? 0) + (g.approval_http_methods?.length ?? 0) + (g.pii?.length ?? 0) + (g.blocked_topics?.length ?? 0) +
    (g.max_tool_calls ? 1 : 0) + (g.max_model_calls ? 1 : 0);

  return (
    <Card className="space-y-5">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 font-semibold">
          <ShieldCheck size={17} className="text-emerald-600" /> Guardrails
        </h2>
        <span className="text-xs text-zinc-500">{active ? `${active} active` : "none"}</span>
      </div>

      <section className="space-y-2">
        <Label hint="the chat pauses and asks you before these run">Require approval</Label>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {METHODS.map((m) => (
            <Check key={m} checked={g.approval_http_methods?.includes(m) ?? false} onChange={(on) => toggle("approval_http_methods", m, on)}>
              HTTP {m} tools
            </Check>
          ))}
        </div>
        <Input
          value={(g.approval_tools ?? []).join(", ")}
          onChange={(e) => set("approval_tools", list(e.target.value))}
          placeholder="Tool name patterns, e.g. delete_*, github__create_*  (use * for all tools)"
        />
      </section>

      <section className="space-y-2">
        <Label hint="removed from the user's message before the model sees it">Protect personal data</Label>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {PII.map(([k, label]) => (
            <Check key={k} checked={g.pii?.includes(k) ?? false} onChange={(on) => toggle("pii", k, on)}>
              {label}
            </Check>
          ))}
        </div>
        {(g.pii?.length ?? 0) > 0 && (
          <div className="flex flex-wrap items-center gap-4">
            <Select className="w-auto" value={g.pii_strategy ?? "redact"} onChange={(e) => set("pii_strategy", e.target.value as Guardrails["pii_strategy"])}>
              <option value="redact">Replace with [REDACTED_…]</option>
              <option value="mask">Mask (keep last digits)</option>
              <option value="hash">Replace with a hash</option>
              <option value="block">Refuse the message</option>
            </Select>
            <Check checked={g.pii_tool_results ?? false} onChange={(on) => set("pii_tool_results", on)}>
              Also in tool results
            </Check>
          </div>
        )}
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        <div>
          <Label hint="per message">Max tool calls</Label>
          <Input type="number" min={1} value={g.max_tool_calls ?? ""} onChange={(e) => set("max_tool_calls", e.target.value ? Number(e.target.value) : null)} placeholder="no limit" />
        </div>
        <div>
          <Label hint="per message">Max model calls</Label>
          <Input type="number" min={1} value={g.max_model_calls ?? ""} onChange={(e) => set("max_model_calls", e.target.value ? Number(e.target.value) : null)} placeholder="no limit" />
        </div>
      </section>

      <section className="space-y-2">
        <Label hint="one per line; messages containing these get a fixed reply, without calling the model">Blocked topics</Label>
        <Textarea rows={2} className="min-h-0" value={(g.blocked_topics ?? []).join("\n")} onChange={(e) => set("blocked_topics", list(e.target.value))} placeholder={"salary of\nlegal advice"} />
        {(g.blocked_topics?.length ?? 0) > 0 && (
          <Input value={g.blocked_message ?? ""} onChange={(e) => set("blocked_message", e.target.value)} placeholder="Reply, e.g. “I can't help with that — please contact HR directly.”" />
        )}
      </section>
    </Card>
  );
}
