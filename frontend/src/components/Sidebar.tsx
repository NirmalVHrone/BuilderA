"use client";

import { Activity, Bot, BookOpen, LogOut, Puzzle, Settings, Sparkles, Wand2, Workflow, Wrench } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, Provider, ProviderCheck } from "@/lib/api";
import { useAuth } from "./AuthGate";
import { cn } from "./ui";

const NAV = [
  { href: "/builder", label: "Build with AI", icon: Wand2, match: (p: string) => p.startsWith("/builder") },
  { href: "/", label: "Agents", icon: Bot, match: (p: string) => p === "/" || p.startsWith("/agents") },
  { href: "/workflows", label: "Workflows", icon: Workflow, match: (p: string) => p.startsWith("/workflows") },
  { href: "/knowledge", label: "Knowledge bases", icon: BookOpen, match: (p: string) => p.startsWith("/knowledge") },
  { href: "/skills", label: "Skills", icon: Sparkles, match: (p: string) => p.startsWith("/skills") },
  { href: "/tools", label: "Tools", icon: Wrench, match: (p: string) => p.startsWith("/tools") },
  { href: "/plugins", label: "Plugins", icon: Puzzle, match: (p: string) => p.startsWith("/plugins") },
  { href: "/runs", label: "Runs", icon: Activity, match: (p: string) => p.startsWith("/runs") },
  { href: "/settings", label: "Settings", icon: Settings, match: (p: string) => p.startsWith("/settings") },
];

export function Sidebar() {
  const pathname = usePathname();
  const { user, signOut } = useAuth();
  const [checks, setChecks] = useState<Record<Provider, ProviderCheck> | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    api.checkProviders().then(setChecks).catch(() => setOffline(true));
  }, []);

  return (
    <aside className="flex w-full shrink-0 flex-col border-b border-zinc-200 bg-zinc-50 md:h-screen md:w-60 md:border-r md:border-b-0 dark:border-zinc-800 dark:bg-zinc-950">
      <div className="flex items-center gap-2 px-5 py-4">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
          <Bot size={18} />
        </div>
        <span className="font-semibold text-zinc-900 dark:text-zinc-50">Agent Builder</span>
      </div>
      <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:pb-0">
        {NAV.map(({ href, label, icon: Icon, match }) => (
          <Link
            key={href}
            href={href}
            className={cn(
              "flex items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium",
              match(pathname)
                ? "bg-white text-indigo-700 shadow-sm ring-1 ring-zinc-200 dark:bg-zinc-900 dark:text-indigo-300 dark:ring-zinc-800"
                : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-900",
            )}
          >
            <Icon size={16} /> {label}
          </Link>
        ))}
      </nav>
      {user && (
        <div className="mt-auto hidden items-center gap-2 border-t border-zinc-200 px-5 py-3 text-xs md:flex dark:border-zinc-800">
          <div className="min-w-0 flex-1">
            <div className="truncate font-medium text-zinc-700 dark:text-zinc-300">{user.name || user.email}</div>
            <div className="text-zinc-500">{user.role}</div>
          </div>
          <button onClick={signOut} title="Sign out" aria-label="Sign out" className="rounded p-1.5 text-zinc-500 hover:bg-zinc-200 dark:hover:bg-zinc-800">
            <LogOut size={14} />
          </button>
        </div>
      )}
      <div className={cn("hidden border-t border-zinc-200 px-5 py-4 text-xs md:block dark:border-zinc-800", !user && "mt-auto")}>
        <div className="mb-2 font-medium text-zinc-500">Model providers</div>
        {offline && <div className="text-red-600">Backend not reachable</div>}
        {checks &&
          (Object.keys(checks) as Provider[]).map((p) => {
            const c = checks[p];
            const state = !c.configured ? "none" : c.reachable && !c.error ? "ok" : c.reachable ? "warn" : "bad";
            return (
              <div key={p} className="py-0.5">
                <div className="flex items-center justify-between text-zinc-600 dark:text-zinc-400">
                  <span>{p === "openai" ? "OpenAI" : "Anthropic"}</span>
                  <span
                    className={cn(
                      "h-2 w-2 rounded-full",
                      state === "ok" ? "bg-emerald-500" : state === "warn" ? "bg-amber-500" : state === "bad" ? "bg-red-500" : "bg-zinc-300 dark:bg-zinc-700",
                    )}
                    title={state === "ok" ? "Connected" : c.error}
                  />
                </div>
                {(state === "bad" || state === "warn") && <p className="mt-0.5 text-[11px] leading-snug text-red-600 dark:text-red-400">{c.error}</p>}
              </div>
            );
          })}
        {checks && !Object.values(checks).some((c) => c.reachable) && (
          <p className="mt-2 text-[11px] leading-snug text-zinc-500">No model provider is usable, so chats will fail. See docs/setup.md → Troubleshooting.</p>
        )}
      </div>
    </aside>
  );
}
