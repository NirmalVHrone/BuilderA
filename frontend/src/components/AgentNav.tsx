"use client";

import { Activity, FlaskConical, History, MessageSquare, Pencil, Rocket } from "lucide-react";
import Link from "next/link";
import { cn } from "./ui";

export type AgentTab = "chat" | "evals" | "history" | "runs" | "publish" | "edit";

const TABS: { key: AgentTab; label: string; href: (id: string) => string; icon: typeof Activity }[] = [
  { key: "chat", label: "Chat", href: (id) => `/agents/${id}`, icon: MessageSquare },
  { key: "evals", label: "Evals", href: (id) => `/agents/${id}/evals`, icon: FlaskConical },
  { key: "runs", label: "Runs", href: (id) => `/runs?agent=${id}`, icon: Activity },
  { key: "history", label: "History", href: (id) => `/agents/${id}/history`, icon: History },
  { key: "publish", label: "Publish", href: (id) => `/agents/${id}/publish`, icon: Rocket },
  { key: "edit", label: "Edit", href: (id) => `/agents/${id}/edit`, icon: Pencil },
];

/** Tabs for an agent's pages. `compact` = icon-only buttons for the chat header. */
export function AgentNav({ agentId, active, compact }: { agentId: string; active: AgentTab; compact?: boolean }) {
  return (
    <nav className={cn("flex gap-1", !compact && "border-b border-zinc-200 dark:border-zinc-800")} aria-label="Agent sections">
      {TABS.map(({ key, label, href, icon: Icon }) => (
        <Link
          key={key}
          href={href(agentId)}
          title={label}
          className={cn(
            "flex items-center gap-1.5 text-sm font-medium",
            compact ? "rounded-md px-2 py-1.5" : "-mb-px border-b-2 px-3 py-2",
            key === active
              ? compact
                ? "bg-zinc-100 text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100"
                : "border-indigo-600 text-indigo-700 dark:text-indigo-300"
              : compact
                ? "text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                : "border-transparent text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200",
          )}
        >
          <Icon size={15} />
          <span className={cn(compact && "hidden xl:inline")}>{label}</span>
        </Link>
      ))}
    </nav>
  );
}
