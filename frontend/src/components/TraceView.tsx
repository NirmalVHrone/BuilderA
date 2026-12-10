"use client";

import { Bot, ChevronRight, Wrench } from "lucide-react";
import { useState } from "react";
import { Run, RunStep } from "@/lib/api";
import { fmtCost, fmtMs, fmtTokens } from "@/lib/format";
import { Badge, cn } from "./ui";

function StepRow({ step, total }: { step: RunStep; total: number }) {
  const [open, setOpen] = useState(false);
  const left = total ? (step.start_ms / total) * 100 : 0;
  const width = total ? Math.max((step.duration_ms / total) * 100, 0.8) : 100;
  const isModel = step.type === "model";
  return (
    <div className="border-b border-zinc-100 last:border-0 dark:border-zinc-800">
      <button
        onClick={() => setOpen(!open)}
        className="grid w-full grid-cols-[minmax(0,2fr)_minmax(0,3fr)] items-center gap-3 px-3 py-2 text-left hover:bg-zinc-50 dark:hover:bg-zinc-900"
      >
        <div className="flex min-w-0 items-center gap-1.5" style={{ paddingLeft: step.depth * 16 }}>
          <ChevronRight size={12} className={cn("shrink-0 text-zinc-400 transition-transform", open && "rotate-90")} />
          {isModel ? <Bot size={13} className="shrink-0 text-indigo-500" /> : <Wrench size={13} className="shrink-0 text-amber-600" />}
          <span className="truncate font-mono text-xs">{step.name || step.type}</span>
          {step.error && <Badge color="red">error</Badge>}
          {isModel && step.tool_calls && step.tool_calls.length > 0 && (
            <span className="truncate text-[11px] text-zinc-500">→ {step.tool_calls.join(", ")}</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <div className="relative h-3 flex-1 rounded bg-zinc-100 dark:bg-zinc-800">
            <div className={cn("absolute inset-y-0 rounded", isModel ? "bg-indigo-400" : "bg-amber-400")} style={{ left: `${left}%`, width: `${width}%` }} />
          </div>
          <span className="w-14 shrink-0 text-right text-[11px] tabular-nums text-zinc-500">{fmtMs(step.duration_ms)}</span>
        </div>
      </button>
      {open && (
        <div className="space-y-2 bg-zinc-50 px-3 py-2 text-xs dark:bg-zinc-900/50" style={{ paddingLeft: 12 + step.depth * 16 }}>
          {isModel && (
            <div className="flex flex-wrap gap-3 text-zinc-600 dark:text-zinc-400">
              <span>in {fmtTokens(step.input_tokens ?? 0)} tok</span>
              <span>out {fmtTokens(step.output_tokens ?? 0)} tok</span>
              <span>{fmtCost(step.cost_usd)}</span>
              {step.agent && <span>agent: {step.agent}</span>}
            </div>
          )}
          {step.input_preview && (
            <div>
              <div className="mb-0.5 font-medium text-zinc-500">Input</div>
              <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono">{step.input_preview}</pre>
            </div>
          )}
          {step.output_preview && (
            <div>
              <div className="mb-0.5 font-medium text-zinc-500">Output</div>
              <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono">{step.output_preview}</pre>
            </div>
          )}
          {step.error && <pre className="whitespace-pre-wrap text-red-600">{step.error}</pre>}
        </div>
      )}
    </div>
  );
}

export function TraceView({ run }: { run: Run }) {
  const steps = run.steps ?? [];
  const total = Math.max(run.duration_ms, ...steps.map((s) => s.start_ms + s.duration_ms), 1);
  const models = steps.filter((s) => s.type === "model").length;
  const tools = steps.filter((s) => s.type === "tool").length;
  const tiles: [string, string][] = [
    ["Duration", fmtMs(run.duration_ms)],
    ["Model calls", String(models)],
    ["Tool calls", String(tools)],
    ["Tokens", `${fmtTokens(run.input_tokens)} in · ${fmtTokens(run.output_tokens)} out`],
    ["Cost", fmtCost(run.cost_usd)],
  ];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {tiles.map(([k, v]) => (
          <div key={k} className="rounded-lg border border-zinc-200 px-3 py-2 dark:border-zinc-800">
            <div className="text-[11px] uppercase tracking-wide text-zinc-500">{k}</div>
            <div className="mt-0.5 text-sm font-semibold tabular-nums">{v}</div>
          </div>
        ))}
      </div>
      {run.error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{run.error}</p>}
      <div className="rounded-lg border border-zinc-200 dark:border-zinc-800">
        <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-3 border-b border-zinc-200 px-3 py-1.5 text-[11px] uppercase tracking-wide text-zinc-500 dark:border-zinc-800">
          <span>Step</span>
          <span>Timeline</span>
        </div>
        {steps.length ? steps.map((s, i) => <StepRow key={i} step={s} total={total} />) : <p className="p-3 text-sm text-zinc-500">No steps recorded.</p>}
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <div>
          <div className="mb-1 text-xs font-medium text-zinc-500">Input</div>
          <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-zinc-50 p-3 text-sm dark:bg-zinc-900">{run.input || "–"}</pre>
        </div>
        <div>
          <div className="mb-1 text-xs font-medium text-zinc-500">Final answer</div>
          <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-zinc-50 p-3 text-sm dark:bg-zinc-900">{run.output || "–"}</pre>
        </div>
      </div>
    </div>
  );
}
