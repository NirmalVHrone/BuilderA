"use client";

import { BookOpen, Bot, MessageSquare, Pencil, Plus, Sparkles, Trash2, Wrench } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorText, PageHeader } from "@/components/ui";
import { BuildWithAIButton, useLibraryChanged } from "@/components/BuilderPanel";
import { PluginBadge, usePlugins } from "@/components/plugins";
import { Agent, api } from "@/lib/api";

export default function AgentsPage() {
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const plugins = usePlugins();

  const load = () => api.listAgents().then(setAgents).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);
  useLibraryChanged(load);

  const remove = async (a: Agent) => {
    if (!confirm(`Delete agent "${a.name}" and all its conversations?`)) return;
    await api.deleteAgent(a.id).catch((e) => setError(e.message));
    load();
  };

  const newButton = (
    <div className="flex gap-2">
      <BuildWithAIButton page="agents" />
      <Link href="/agents/new">
        <Button>
          <Plus size={16} /> New agent
        </Button>
      </Link>
    </div>
  );

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader title="Agents" subtitle="Create agents and give them knowledge, skills and tools." actions={newButton} />
      <ErrorText error={error} />
      {agents && agents.length === 0 && (
        <EmptyState
          icon={<Bot size={36} />}
          title="No agents yet"
          body="Start by adding knowledge bases, skills or tools to your library, then create an agent that uses them."
          action={newButton}
        />
      )}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {agents?.map((a) => (
          <Card key={a.id} className="flex flex-col">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
                <Bot size={20} />
              </div>
              <div className="min-w-0">
                <h3 className="truncate font-semibold text-zinc-900 dark:text-zinc-50">{a.name}</h3>
                <p className="truncate text-xs text-zinc-500">
                  {a.provider} · {a.effective_model}
                </p>
              </div>
            </div>
            <p className="mt-3 line-clamp-3 flex-1 text-sm text-zinc-600 dark:text-zinc-400">{a.description || "No description"}</p>
            <div className="mt-4 flex flex-wrap gap-1.5">
              <Badge>
                <BookOpen size={12} /> {a.kb_ids.length}
              </Badge>
              <Badge>
                <Sparkles size={12} /> {a.skill_ids.length}
              </Badge>
              <Badge>
                <Wrench size={12} /> {a.tool_ids.length}
              </Badge>
              <PluginBadge pluginId={a.plugin_id} plugins={plugins} />
              {a.version ? <Badge>v{a.version}</Badge> : null}
            </div>
            <div className="mt-4 flex items-center gap-1 border-t border-zinc-100 pt-3 dark:border-zinc-800">
              <Link href={`/agents/${a.id}`} className="flex-1">
                <Button className="w-full">
                  <MessageSquare size={15} /> Chat
                </Button>
              </Link>
              <Link href={`/agents/${a.id}/edit`}>
                <Button variant="ghost" aria-label="Edit">
                  <Pencil size={15} />
                </Button>
              </Link>
              <Button variant="danger" aria-label="Delete" onClick={() => remove(a)}>
                <Trash2 size={15} />
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
