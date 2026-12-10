"use client";

import { ArrowLeft, BookMarked, Plug, FileText, Globe, Link2, RefreshCw, Search, StickyNote, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { DragEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Badge, Button, Card, cn, ErrorText, Input, Label, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import { api, KnowledgeBase, KnowledgeSource, SearchHit } from "@/lib/api";

const ACCEPT = ".pdf,.docx,.txt,.md,.markdown,.csv,.json,.html,.htm,.xml,.yaml,.yml,.log,.py,.js,.ts";
type Tab = "file" | "url" | "text" | "connector";

function SourceIcon({ type }: { type: KnowledgeSource["type"] }) {
  if (type === "url") return <Globe size={16} className="text-sky-600" />;
  if (type === "text") return <StickyNote size={16} className="text-amber-600" />;
  if (type === "notion") return <BookMarked size={16} className="text-zinc-800 dark:text-zinc-200" />;
  if (type === "confluence") return <BookMarked size={16} className="text-blue-600" />;
  return <FileText size={16} className="text-indigo-600" />;
}

export function KnowledgeDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [kb, setKb] = useState<KnowledgeBase | null>(null);
  const [tab, setTab] = useState<Tab>("file");
  const [url, setUrl] = useState("");
  const [noteName, setNoteName] = useState("");
  const [noteText, setNoteText] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchHit[] | null>(null);
  const [mode, setMode] = useState<"hybrid" | "keyword" | "semantic">("hybrid");
  const [crawl, setCrawl] = useState(false);
  const [connector, setConnector] = useState<{ type: "notion" | "confluence"; ref: string; children: boolean }>({ type: "notion", ref: "", children: true });
  const [maxPages, setMaxPages] = useState(25);
  const [semantic, setSemantic] = useState<{ enabled: boolean; model: string; error: string } | null>(null);
  useEffect(() => {
    api.searchStatus().then(setSemantic).catch(() => {});
  }, []);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => api.getKb(id).then(setKb).catch((e) => setError(e.message)), [id]);
  useEffect(() => {
    load();
  }, [load]);

  // poll while any source is still being indexed
  useEffect(() => {
    if (!kb?.processing) return;
    const t = setTimeout(load, 1500);
    return () => clearTimeout(t);
  }, [kb, load]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const upload = (files: FileList | File[] | null) => {
    if (!files || !files.length) return;
    run(() => api.uploadFiles(id, Array.from(files)));
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    upload(e.dataTransfer.files);
  };

  const addUrl = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      await api.addUrl(id, url.trim(), crawl ? { max_pages: maxPages } : undefined);
      setUrl("");
    });
  };

  const addNote = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      await api.addText(id, noteName.trim() || "Note", noteText);
      setNoteName("");
      setNoteText("");
    });
  };

  const search = async (e: FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setResults(await api.searchKb(id, query, mode).catch(() => []));
  };

  const tabs: { key: Tab; label: string; icon: typeof Upload }[] = [
    { key: "file", label: "Upload files", icon: Upload },
    { key: "url", label: "Add URL", icon: Link2 },
    { key: "text", label: "Paste text", icon: StickyNote },
    { key: "connector", label: "Notion / Confluence", icon: Plug },
  ];

  return (
    <div className="mx-auto max-w-5xl p-6 md:p-10">
      <Link href="/knowledge" className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800">
        <ArrowLeft size={14} /> Knowledge bases
      </Link>
      <PageHeader
        title={kb?.name ?? "…"}
        subtitle={kb?.description}
        actions={
          kb && (
            <label className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-400">
              Re-fetch URLs
              <Select
                className="w-auto py-1.5"
                value={kb.refresh_hours}
                onChange={(e) => run(() => api.updateKb(id, { name: kb.name, description: kb.description, refresh_hours: Number(e.target.value) }))}
              >
                <option value={0}>never</option>
                <option value={6}>every 6 hours</option>
                <option value={24}>daily</option>
                <option value={168}>weekly</option>
              </Select>
            </label>
          )
        }
      />
      <ErrorText error={error} />

      <Card className="mt-4">
        <div className="mb-4 flex gap-1 rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800">
          {tabs.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={cn(
                "flex flex-1 items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium",
                tab === key ? "bg-white shadow-sm dark:bg-zinc-900" : "text-zinc-600 dark:text-zinc-400",
              )}
            >
              <Icon size={14} /> {label}
            </button>
          ))}
        </div>

        {tab === "file" && (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            onClick={() => fileRef.current?.click()}
            className={cn(
              "flex cursor-pointer flex-col items-center rounded-lg border-2 border-dashed px-6 py-10 text-center transition-colors",
              dragging ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-950/40" : "border-zinc-300 hover:border-zinc-400 dark:border-zinc-700",
            )}
          >
            {busy ? <Spinner size={24} /> : <Upload size={28} className="text-zinc-400" />}
            <p className="mt-2 text-sm font-medium">Drop files here or click to browse</p>
            <p className="mt-1 text-xs text-zinc-500">PDF, DOCX, TXT, MD, CSV, JSON, HTML, XML, YAML — up to 50 MB each</p>
            <input ref={fileRef} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => (upload(e.target.files), (e.target.value = ""))} />
          </div>
        )}

        {tab === "url" && (
          <form onSubmit={addUrl} className="space-y-3">
            <div className="flex gap-2">
              <Input type="url" required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://docs.example.com/policy" />
              <Button type="submit" disabled={busy}>
                {busy && <Spinner size={14} />} Add
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <label className="flex cursor-pointer items-center gap-2">
                <input type="checkbox" checked={crawl} onChange={(e) => setCrawl(e.target.checked)} className="h-4 w-4 accent-indigo-600" />
                Crawl the site section — follow links under the same path
              </label>
              {crawl && (
                <label className="flex items-center gap-2 text-zinc-600 dark:text-zinc-400">
                  up to
                  <Input type="number" min={1} max={200} value={maxPages} onChange={(e) => setMaxPages(Number(e.target.value) || 25)} className="w-20 py-1" />
                  pages
                </label>
              )}
            </div>
          </form>
        )}

        {tab === "connector" && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => {
                await api.addConnector(id, { type: connector.type, ref: connector.ref.trim(), include_children: connector.children });
                setConnector({ ...connector, ref: "" });
              });
            }}
            className="space-y-3"
          >
            <div className="flex flex-wrap gap-2">
              <Select className="w-auto" value={connector.type} onChange={(e) => setConnector({ ...connector, type: e.target.value as "notion" | "confluence" })}>
                <option value="notion">Notion page</option>
                <option value="confluence">Confluence page or space</option>
              </Select>
              <Input
                className="min-w-60 flex-1"
                required
                value={connector.ref}
                onChange={(e) => setConnector({ ...connector, ref: e.target.value })}
                placeholder={connector.type === "notion" ? "https://www.notion.so/…/Onboarding-1a2b3c…" : "https://you.atlassian.net/wiki/spaces/ENG/pages/12345  or  SPACE:ENG"}
              />
              <Button type="submit" disabled={busy}>
                {busy && <Spinner size={14} />} Import
              </Button>
            </div>
            {connector.type === "notion" && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={connector.children} onChange={(e) => setConnector({ ...connector, children: e.target.checked })} className="h-4 w-4 accent-indigo-600" />
                Include sub-pages
              </label>
            )}
            <p className="text-xs text-zinc-500">
              {connector.type === "notion"
                ? "Needs NOTION_TOKEN (Settings → Secrets) and the page shared with your Notion integration."
                : "Needs CONFLUENCE_BASE_URL, CONFLUENCE_EMAIL and CONFLUENCE_API_TOKEN (Settings → Secrets)."}{" "}
              Re-fetched on the schedule above, like URLs.
            </p>
          </form>
        )}

        {tab === "text" && (
          <form onSubmit={addNote} className="space-y-3">
            <div>
              <Label>Title</Label>
              <Input value={noteName} onChange={(e) => setNoteName(e.target.value)} placeholder="e.g. Refund FAQ" />
            </div>
            <div>
              <Label>Content</Label>
              <Textarea required rows={6} value={noteText} onChange={(e) => setNoteText(e.target.value)} />
            </div>
            <div className="flex justify-end">
              <Button type="submit" disabled={busy || !noteText.trim()}>
                Add text
              </Button>
            </div>
          </form>
        )}
      </Card>

      <h2 className="mt-8 mb-3 font-semibold">
        Sources <span className="font-normal text-zinc-500">({kb?.sources?.length ?? 0})</span>
      </h2>
      <Card className="divide-y divide-zinc-100 p-0 dark:divide-zinc-800">
        {kb?.sources?.length === 0 && <p className="p-5 text-sm text-zinc-500">No sources yet. Add files, URLs or text above.</p>}
        {kb?.sources?.map((s) => (
          <div key={s.id} className="flex items-center gap-3 px-5 py-3">
            <SourceIcon type={s.type} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium">{s.name}</div>
              {s.type === "url" && <div className="truncate text-xs text-zinc-500">{s.uri}</div>}
              {s.status === "error" && <div className="text-xs text-red-600">{s.error}</div>}
            </div>
            {s.status === "processing" && (
              <Badge color="amber">
                <Spinner size={10} /> indexing
              </Badge>
            )}
            {(s.options?.crawl || s.type === "notion" || s.type === "confluence") && s.status === "ready" && <Badge color="indigo">{s.options.pages ?? 0} pages</Badge>}
            {s.status === "ready" && <Badge color="green">{s.chunk_count} {s.chunk_count === 1 ? "chunk" : "chunks"}</Badge>}
            {s.status === "error" && <Badge color="red">failed</Badge>}
            {s.status !== "processing" && (
              <Button variant="ghost" className="px-2" aria-label="Re-index" title="Re-index" onClick={() => run(() => api.reindexSource(id, s.id))}>
                <RefreshCw size={14} />
              </Button>
            )}
            <Button variant="danger" className="px-2" aria-label="Delete source" onClick={() => run(() => api.deleteSource(id, s.id))}>
              <Trash2 size={14} />
            </Button>
          </div>
        ))}
      </Card>

      <h2 className="mt-8 mb-3 font-semibold">Test retrieval</h2>
      <Card>
        <form onSubmit={search} className="flex flex-wrap gap-2">
          <Input className="min-w-60 flex-1" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Ask something this knowledge base should answer…" />
          <Select className="w-auto" value={mode} onChange={(e) => setMode(e.target.value as typeof mode)} aria-label="Search type">
            <option value="hybrid">Hybrid (meaning + keywords)</option>
            <option value="semantic">Meaning only</option>
            <option value="keyword">Keywords only</option>
          </Select>
          <Button type="submit" variant="secondary">
            <Search size={15} /> Search
          </Button>
        </form>
        {semantic && (
          <p className="mt-2 text-xs text-zinc-500">
            {semantic.enabled ? `Semantic search on (${semantic.model}, runs locally).` : `Semantic search unavailable — using keywords only. ${semantic.error}`}
          </p>
        )}
        {results && (
          <div className="mt-4 space-y-3">
            {results.length === 0 && <p className="text-sm text-zinc-500">No matching passages.</p>}
            {results.map((r, i) => (
              <div key={i} className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
                <div className="mb-1 flex items-center justify-between text-xs text-zinc-500">
                  <span className="font-medium">{r.source}</span>
                  <span className="flex items-center gap-1">
                    {r.matched_by?.map((m) => (
                      <Badge key={m} color={m === "semantic" ? "indigo" : "zinc"}>
                        {m === "semantic" ? "meaning" : "keywords"}
                      </Badge>
                    ))}
                    <span className="ml-1">score {r.score}</span>
                  </span>
                </div>
                <p className="line-clamp-6 whitespace-pre-wrap text-sm">{r.content}</p>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
