"use client";

import { BookOpen, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorText, Input, Label, Modal, PageHeader, Spinner, Textarea } from "@/components/ui";
import { BuildWithAIButton, useLibraryChanged } from "@/components/BuilderPanel";
import { PluginBadge, usePlugins } from "@/components/plugins";
import { api, KnowledgeBase } from "@/lib/api";

export default function KnowledgePage() {
  const router = useRouter();
  const [kbs, setKbs] = useState<KnowledgeBase[] | null>(null);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const plugins = usePlugins();

  const load = () => api.listKbs().then(setKbs).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const kb = await api.createKb({ name, description });
      router.push(`/knowledge/${kb.id}`);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const remove = async (kb: KnowledgeBase) => {
    if (!confirm(`Delete knowledge base "${kb.name}"? Agents using it will lose access.`)) return;
    await api.deleteKb(kb.id).catch((e) => setError(e.message));
    load();
  };

  useLibraryChanged(load);

  const newButton = (
    <Button onClick={() => setOpen(true)}>
      <Plus size={16} /> New knowledge base
    </Button>
  );

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-10">
      <PageHeader title="Knowledge bases" subtitle="Collections of files, web pages and notes your agents can search."
        actions={
          <>
            <BuildWithAIButton page="knowledge" />
            {newButton}
          </>
        }
      />
      <ErrorText error={error} />
      {kbs?.length === 0 && (
        <EmptyState icon={<BookOpen size={36} />} title="No knowledge bases" body="Create one and add PDFs, Word docs, text, CSV, JSON, Markdown files or URLs." action={newButton} />
      )}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {kbs?.map((kb) => (
          <Card key={kb.id} className="flex flex-col">
            <Link href={`/knowledge/${kb.id}`} className="flex-1">
              <div className="flex items-center gap-2">
                <BookOpen size={18} className="text-indigo-600" />
                <h3 className="truncate font-semibold">{kb.name}</h3>
              </div>
              <p className="mt-2 line-clamp-2 text-sm text-zinc-500">{kb.description || "No description"}</p>
            </Link>
            {kb.plugin_id && (
              <div className="mt-2">
                <PluginBadge pluginId={kb.plugin_id} plugins={plugins} />
              </div>
            )}
            <div className="mt-4 flex items-center gap-1.5">
              <Badge>{kb.source_count} sources</Badge>
              <Badge>{kb.chunk_count} chunks</Badge>
              {kb.processing && (
                <Badge color="amber">
                  <Spinner size={10} /> indexing
                </Badge>
              )}
              <Button variant="danger" className="ml-auto px-2" aria-label="Delete" onClick={() => remove(kb)}>
                <Trash2 size={15} />
              </Button>
            </div>
          </Card>
        ))}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title="New knowledge base">
        <form onSubmit={create} className="space-y-4">
          <div>
            <Label>Name</Label>
            <Input required autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Company handbook" />
          </div>
          <div>
            <Label hint="helps the agent decide when to search it">Description</Label>
            <Textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="HR policies: leave, travel, expenses, benefits." />
          </div>
          <div className="flex justify-end">
            <Button type="submit" disabled={!name.trim()}>
              Create
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
