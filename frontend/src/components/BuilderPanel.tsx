"use client";

import { Maximize2, Wand2, X } from "lucide-react";
import Link from "next/link";
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { builderApi } from "@/lib/api";
import { Chat, ChatBackend, LIBRARY_CHANGED } from "./Chat";
import { Button, cn } from "./ui";

export type BuilderPage = "agents" | "skills" | "tools" | "knowledge" | "plugins";

const PAGES: Record<BuilderPage, { label: string; suggestions: string[] }> = {
  agents: {
    label: "the Agents page",
    suggestions: [
      "Create an agent that answers employee questions about our HR policies",
      "Build a research agent with a web-researcher sub-agent",
      "Review my agents and suggest improvements",
    ],
  },
  skills: {
    label: "the Skills page",
    suggestions: [
      "Create a skill that turns a list of changes into release notes",
      "Create a sub-agent skill that reviews documents for missing information",
      "Improve the descriptions of my skills so agents pick them correctly",
    ],
  },
  tools: {
    label: "the Tools page",
    suggestions: [
      "Add an HTTP tool for the Tavily web search API",
      "Connect the filesystem MCP server for a folder on my machine",
      "Which of my tools aren't used by any agent?",
    ],
  },
  knowledge: {
    label: "the Knowledge bases page",
    suggestions: [
      "Create a knowledge base from our public docs pages",
      "I'll paste our FAQ — turn it into a knowledge base",
      "Which knowledge bases aren't used by any agent?",
    ],
  },
  plugins: {
    label: "the Plugins page",
    suggestions: ["Package my agents and everything they use as a plugin", "What would a good plugin for my HR setup contain?"],
  },
};

const PANEL_WIDTH = "sm:w-[440px]";

interface PanelApi {
  isOpen: boolean;
  /** Open the panel. `page` tailors suggestions and tells the assistant where the user is; `prompt` prefills the input. */
  open: (opts?: { page?: BuilderPage; prompt?: string }) => void;
  close: () => void;
}

const PanelContext = createContext<PanelApi>({ isOpen: false, open: () => {}, close: () => {} });

export const useBuilderPanel = () => useContext(PanelContext);

/** Re-run `reload` whenever the Builder Assistant creates or changes something. */
export function useLibraryChanged(reload: () => void) {
  const ref = useRef(reload);
  useEffect(() => {
    ref.current = reload;
  });
  useEffect(() => {
    const handler = () => ref.current();
    window.addEventListener(LIBRARY_CHANGED, handler);
    return () => window.removeEventListener(LIBRARY_CHANGED, handler);
  }, []);
}

/** Wraps the main content: provides the panel, and makes room for it on wide screens. */
export function BuilderShell({ children }: { children: ReactNode }) {
  const [isOpen, setOpen] = useState(false);
  const [page, setPage] = useState<BuilderPage>("agents");
  const [prefill, setPrefill] = useState<{ text: string; key: number } | undefined>();
  const pageRef = useRef(page);
  const [status, setStatus] = useState<{ available: boolean; error: string } | null>(null);
  useEffect(() => {
    if (isOpen) builderApi.status().then(setStatus).catch(() => {});
  }, [isOpen]);

  const open = useCallback((opts?: { page?: BuilderPage; prompt?: string }) => {
    if (opts?.page) {
      setPage(opts.page);
      pageRef.current = opts.page;
    }
    if (opts?.prompt) setPrefill({ text: opts.prompt, key: Date.now() });
    setOpen(true);
  }, []);
  const close = useCallback(() => setOpen(false), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const backend = useMemo<ChatBackend>(
    () => ({
      listConversations: builderApi.listConversations,
      loadConversation: builderApi.getConversation,
      deleteConversation: builderApi.deleteConversation,
      send: (message, cid, signal) => builderApi.send(message, cid, signal, PAGES[pageRef.current].label),
      resume: builderApi.resume,
    }),
    [],
  );

  const api = useMemo(() => ({ isOpen, open, close }), [isOpen, open, close]);

  return (
    <PanelContext.Provider value={api}>
      <main className={cn("min-w-0 flex-1 transition-[margin] duration-200 md:h-screen md:overflow-y-auto", isOpen && "lg:mr-[440px]")}>{children}</main>
      <aside
        aria-label="Build with AI"
        aria-hidden={!isOpen}
        inert={!isOpen}
        className={cn(
          "fixed inset-y-0 right-0 z-40 flex w-full flex-col border-l border-zinc-200 bg-white shadow-2xl transition-transform duration-200 dark:border-zinc-800 dark:bg-zinc-950 lg:shadow-none",
          PANEL_WIDTH,
          isOpen ? "translate-x-0" : "translate-x-full",
        )}
      >
        <Chat
          layout="panel"
          backend={backend}
          prefill={prefill}
          placeholder="Describe what you want to build…"
          suggestions={PAGES[page].suggestions}
          header={
            <>
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-white">
                <Wand2 size={14} />
              </div>
              <div className="shrink-0 text-sm font-semibold">Build with AI</div>
              <div className="flex-1" />
            </>
          }
          headerActions={
            <>
              <Link href="/builder" onClick={close} title="Open full page" aria-label="Open full page" className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800">
                <Maximize2 size={15} />
              </Link>
              <button onClick={close} title="Close (Esc)" aria-label="Close" className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800">
                <X size={16} />
              </button>
            </>
          }
          empty={
            <>
              <h2 className="font-semibold">What should we build?</h2>
              <p className="mx-auto mt-1 max-w-xs text-sm text-zinc-500">I&apos;ll ask a few questions and draft it. Nothing is created until you approve.</p>
              {status && !status.available && (
                <p className="mx-auto mt-3 max-w-sm rounded-lg bg-amber-50 px-3 py-2 text-left text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                  The assistant can&apos;t reach a model: {status.error || "no provider is configured"}
                </p>
              )}
            </>
          }
        />
      </aside>
    </PanelContext.Provider>
  );
}

/** The "Build with AI" button for page headers. */
export function BuildWithAIButton({ page, label = "Build with AI" }: { page: BuilderPage; label?: string }) {
  const { open } = useBuilderPanel();
  return (
    <Button variant="secondary" onClick={() => open({ page })}>
      <Wand2 size={16} className="text-indigo-600" /> {label}
    </Button>
  );
}
