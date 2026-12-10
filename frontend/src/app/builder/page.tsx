"use client";

import { ShieldCheck, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useBuilderPanel } from "@/components/BuilderPanel";
import { Chat, ChatBackend } from "@/components/Chat";
import { Badge } from "@/components/ui";
import { builderApi } from "@/lib/api";

const SUGGESTIONS = [
  "Create an agent that answers employee questions about our HR policies",
  "Make a skill that turns a list of changes into release notes",
  "Build a research agent with a web-researcher sub-agent",
  "Review my agents and suggest improvements",
];

export default function BuilderPage() {
  const [status, setStatus] = useState<{ available: boolean; provider: string; model: string; error: string } | null>(null);
  const { isOpen, close } = useBuilderPanel();
  useEffect(() => {
    if (isOpen) close();
  }, [isOpen, close]);
  useEffect(() => {
    builderApi.status().then(setStatus).catch(() => {});
  }, []);

  const backend = useMemo<ChatBackend>(
    () => ({
      listConversations: builderApi.listConversations,
      loadConversation: builderApi.getConversation,
      deleteConversation: builderApi.deleteConversation,
      send: builderApi.send,
      resume: builderApi.resume,
    }),
    [],
  );

  return (
    <Chat
      backend={backend}
      placeholder="Describe what you want to build…"
      suggestions={SUGGESTIONS}
      header={
        <>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Wand2 size={16} />
          </div>
          <div className="min-w-0 flex-1">
            <div className="font-semibold">Builder Assistant</div>
            <div className="truncate text-xs text-zinc-500">
              Creates skills, agents, knowledge bases and plugins with you{status?.available ? ` · ${status.model}` : ""}
            </div>
          </div>
          <Badge color="green">
            <ShieldCheck size={11} /> you approve every change
          </Badge>
        </>
      }
      empty={
        <>
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
            <Wand2 size={22} />
          </div>
          <h2 className="text-lg font-semibold">What would you like to build?</h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-zinc-500">
            Describe your goal. I&apos;ll ask a few questions, reuse what&apos;s in your library, and draft the skills, agents, knowledge bases or plugin — nothing is
            created until you approve it.
          </p>
          {status && !status.available && (
            <p className="mx-auto mt-4 max-w-md rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950 dark:text-amber-300">
              The assistant can&apos;t reach a model: {status.error || "no provider is configured"}. Add a working ANTHROPIC_API_KEY or OPENAI_API_KEY to
              backend/.env and restart the backend.
            </p>
          )}
        </>
      }
    />
  );
}
