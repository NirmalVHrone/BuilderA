"use client";

import { Puzzle } from "lucide-react";
import { useEffect, useState } from "react";
import { api, Plugin } from "@/lib/api";
import { Badge } from "./ui";

/** Installed plugins keyed by id, for tagging library items. */
export function usePlugins() {
  const [plugins, setPlugins] = useState<Record<string, Plugin>>({});
  useEffect(() => {
    api
      .listPlugins()
      .then((list) => setPlugins(Object.fromEntries(list.map((p) => [p.id, p]))))
      .catch(() => {});
  }, []);
  return plugins;
}

/** True if the item comes from a plugin that is currently disabled. */
export function fromDisabledPlugin(item: { plugin_id: string | null }, plugins: Record<string, Plugin>) {
  return !!item.plugin_id && plugins[item.plugin_id]?.enabled === false;
}

export function PluginBadge({ pluginId, plugins }: { pluginId: string | null; plugins: Record<string, Plugin> }) {
  if (!pluginId) return null;
  const p = plugins[pluginId];
  if (!p) return null;
  return (
    <Badge color={p.enabled ? "indigo" : "zinc"}>
      <Puzzle size={11} /> {p.name}
      {!p.enabled && " (disabled)"}
    </Badge>
  );
}
