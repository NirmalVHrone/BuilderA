"use client";

import { Handle, NodeProps, Position, type Node } from "@xyflow/react";
import { Bot, CheckCircle2, CircleDot, Flag, GitBranch, MessageSquareText, Split, XCircle } from "lucide-react";
import { cn } from "../ui";

export type WFNodeType = "input" | "agent" | "llm" | "router" | "condition" | "output";

export interface WFNodeData extends Record<string, unknown> {
  type: WFNodeType;
  label: string;
  config: Record<string, unknown>;
  summary?: string;
  status?: "done" | "error" | "skipped";
  output?: string;
}

export const NODE_META: Record<WFNodeType, { label: string; icon: typeof Bot; color: string; hint: string }> = {
  input: { label: "Input", icon: CircleDot, color: "text-zinc-600 bg-zinc-100 dark:bg-zinc-800 dark:text-zinc-300", hint: "Where the run starts" },
  agent: { label: "Agent", icon: Bot, color: "text-indigo-700 bg-indigo-100 dark:bg-indigo-950 dark:text-indigo-300", hint: "Run one of your agents" },
  llm: { label: "Prompt", icon: MessageSquareText, color: "text-sky-700 bg-sky-100 dark:bg-sky-950 dark:text-sky-300", hint: "One model call, no tools" },
  router: { label: "Router", icon: Split, color: "text-amber-700 bg-amber-100 dark:bg-amber-950 dark:text-amber-300", hint: "A model picks a branch" },
  condition: { label: "Condition", icon: GitBranch, color: "text-violet-700 bg-violet-100 dark:bg-violet-950 dark:text-violet-300", hint: "If / else on text" },
  output: { label: "Output", icon: Flag, color: "text-emerald-700 bg-emerald-100 dark:bg-emerald-950 dark:text-emerald-300", hint: "The final result" },
};

export type WFNode = Node<WFNodeData, "wf">;

export function FlowNode({ id, data, selected }: NodeProps<WFNode>) {
  const meta = NODE_META[data.type];
  const Icon = meta.icon;
  return (
    <div
      className={cn(
        "w-56 rounded-xl border bg-white shadow-sm transition-shadow dark:bg-zinc-900",
        selected ? "border-indigo-500 ring-2 ring-indigo-500/30" : "border-zinc-200 dark:border-zinc-700",
        data.status === "error" && "border-red-400 ring-2 ring-red-400/30",
        data.status === "done" && !selected && "border-emerald-400",
        data.status === "skipped" && "opacity-50",
      )}
    >
      {data.type !== "input" && <Handle type="target" position={Position.Left} className="!h-3 !w-3 !border-2 !border-white !bg-zinc-400" />}
      <div className="flex items-center gap-2 px-3 pt-2.5">
        <span className={cn("flex h-6 w-6 shrink-0 items-center justify-center rounded-md", meta.color)}>
          <Icon size={13} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold">{data.label}</div>
          <div className="truncate font-mono text-[10px] text-zinc-400">{`{{${id}}}`}</div>
        </div>
        {data.status === "done" && <CheckCircle2 size={15} className="shrink-0 text-emerald-600" />}
        {data.status === "error" && <XCircle size={15} className="shrink-0 text-red-600" />}
      </div>
      <div className="px-3 pt-1 pb-2.5">
        <p className="line-clamp-2 text-xs text-zinc-500">{data.output ? `→ ${data.output}` : data.summary || meta.hint}</p>
      </div>
      {data.type !== "output" && <Handle type="source" position={Position.Right} className="!h-3 !w-3 !border-2 !border-white !bg-indigo-500" />}
    </div>
  );
}
