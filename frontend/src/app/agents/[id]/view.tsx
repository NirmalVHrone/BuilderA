"use client";

import { Bot } from "lucide-react";
import { AgentNav } from "@/components/AgentNav";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Chat, ChatBackend } from "@/components/Chat";
import { ErrorText } from "@/components/ui";
import { Agent, api, streamChat } from "@/lib/api";

export function ChatPage() {
  const { id } = useParams<{ id: string }>();
  const [agent, setAgent] = useState<Agent | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getAgent(id).then(setAgent).catch((e) => setError(e.message));
  }, [id]);

  const backend = useMemo<ChatBackend>(
    () => ({
      listConversations: () => api.listConversations(id),
      loadConversation: async (cid) => {
        const [messages, pending] = await Promise.all([api.getMessages(cid), api.getPending(cid)]);
        return { messages, pending };
      },
      deleteConversation: (cid) => api.deleteConversation(cid),
      send: (message, cid, signal) => streamChat(id, message, cid, signal),
      resume: (cid, decisions, signal) => api.resumeAgent(id, cid, decisions, signal),
    }),
    [id],
  );

  if (error) return <div className="p-10"><ErrorText error={error} /></div>;

  return (
    <Chat
      backend={backend}
      placeholder={`Message ${agent?.name ?? "agent"}…`}
      header={
        <>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
            <Bot size={17} />
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate font-semibold">{agent?.name ?? "…"}</div>
            {agent && (
              <div className="truncate text-xs text-zinc-500">
                {agent.effective_model} · {agent.kb_ids.length} KB · {agent.skill_ids.length} skills · {agent.tool_ids.length} tools
              </div>
            )}
          </div>
          <AgentNav agentId={id} active="chat" compact />
        </>
      }
      empty={
        agent && (
          <>
            <h2 className="text-lg font-semibold">Chat with {agent.name}</h2>
            <p className="mx-auto mt-1 max-w-md text-sm text-zinc-500">{agent.description || "Ask anything to get started."}</p>
          </>
        )
      }
    />
  );
}
