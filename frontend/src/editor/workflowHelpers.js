import { MarkerType } from "@xyflow/react";
import {
  Braces,
  GitBranch,
  Globe2,
  Mail,
  Play,
  PlugZap,
  Radio,
} from "lucide-react";

export const nodeIcons = {
  manual_trigger: Play,
  webhook: Radio,
  http_request: Globe2,
  data_processing: Braces,
  condition: GitBranch,
  send_email: Mail,
  mcp_tool: PlugZap,
};

export function createId(prefix) {
  return `${prefix}_${crypto.randomUUID().replaceAll("-", "").slice(0, 12)}`;
}

export function formatLastRefreshed(value) {
  if (!value) return "Never refreshed";
  return `Last refreshed ${new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}`;
}

export function defaultForSchema(schema) {
  if (Object.hasOwn(schema, "default")) return schema.default;
  if (schema.type === "object") return {};
  if (schema.type === "array") return [];
  if (schema.type === "boolean") return false;
  if (schema.type === "integer" || schema.type === "number") return 0;
  if (schema.enum?.length) return schema.enum[0];
  if (schema.anyOf?.some((choice) => choice.type === "null")) return null;
  return "";
}

export function defaultParams(spec) {
  return Object.fromEntries(
    Object.entries(spec.params_schema?.properties ?? {}).map(([key, schema]) => [
      key,
      defaultForSchema(schema),
    ]),
  );
}

export function schemaDefault(schema = {}) {
  if (schema.anyOf?.length) schema = schema.anyOf.find((candidate) => candidate.type !== "null") ?? schema.anyOf[0];
  if (schema.oneOf?.length) schema = schema.oneOf.find((candidate) => candidate.type !== "null") ?? schema.oneOf[0];
  if (Object.hasOwn(schema, "default")) return schema.default;
  if (schema.enum?.length) return schema.enum[0];
  if (schema.type === "object") {
    const required = new Set(schema.required ?? []);
    return Object.fromEntries(
      Object.entries(schema.properties ?? {})
        .filter(([key]) => required.has(key))
        .map(([key, value]) => [key, schemaDefault(value)]),
    );
  }
  if (schema.type === "array") return [];
  if (schema.type === "boolean") return false;
  if (["integer", "number"].includes(schema.type)) return 0;
  return "";
}

export function toFlowNodes(definition, catalog) {
  return definition.nodes.map((node) => {
    const spec = catalog.find((entry) => entry.type === node.type);
    return {
      id: node.id,
      type: "workflowNode",
      position: node.position ?? { x: 120, y: 120 },
      data: {
        nodeType: node.type,
        name: node.name,
        params: node.params ?? {},
        retry: node.retry ?? { max_attempts: 1, backoff_seconds: 2, backoff_multiplier: 2 },
        timeoutSeconds: node.timeout_seconds ?? 30,
        onError: node.on_error ?? "stop",
        category: spec?.category ?? "action",
        spec,
      },
    };
  });
}

export function toFlowEdges(definition) {
  return definition.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    sourceHandle: edge.source_handle ?? "main",
    target: edge.target,
    targetHandle: edge.target_handle ?? "main",
    type: "workflowEdge",
    markerEnd: {
      type: MarkerType.ArrowClosed,
      width: 16,
      height: 16,
    },
  }));
}

export function createDefinition(catalog) {
  const triggerSpec = catalog.find((entry) => entry.type === "manual_trigger");
  return {
    schema_version: 1,
    name: "Untitled workflow",
    description: "",
    nodes: [
      {
        id: "trigger",
        type: "manual_trigger",
        name: "Manual Trigger",
        params: defaultParams(triggerSpec ?? { params_schema: { properties: {} } }),
        position: { x: 340, y: 200 },
        retry: { max_attempts: 1, backoff_seconds: 2, backoff_multiplier: 2 },
        timeout_seconds: 30,
        on_error: "stop",
      },
    ],
    edges: [],
  };
}

export function layoutNodesLeftToRight(nodes, edges) {
  if (!nodes.length) return nodes;
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const incoming = new Map(nodes.map((node) => [node.id, []]));
  const outgoing = new Map(nodes.map((node) => [node.id, []]));

  for (const edge of edges) {
    if (!byId.has(edge.source) || !byId.has(edge.target) || edge.source === edge.target) continue;
    outgoing.get(edge.source).push(edge.target);
    incoming.get(edge.target).push(edge.source);
  }

  // Longest-path layering from root/trigger nodes (cycle-safe)
  const layer = new Map();
  const roots = nodes.filter((node) => incoming.get(node.id).length === 0);
  const queue = (roots.length ? roots : [nodes[0]]).map((node) => node.id);
  for (const id of queue) layer.set(id, 0);

  let guard = nodes.length * nodes.length + 10;
  while (queue.length > 0 && guard-- > 0) {
    const currentId = queue.shift();
    const currentLayer = layer.get(currentId) ?? 0;
    for (const nextId of outgoing.get(currentId) ?? []) {
      const candidate = currentLayer + 1;
      if ((layer.get(nextId) ?? -1) < candidate && candidate < nodes.length) {
        layer.set(nextId, candidate);
        queue.push(nextId);
      }
    }
  }

  for (const node of nodes) {
    if (!layer.has(node.id)) {
      layer.set(node.id, node.data?.category === "trigger" ? 0 : 1);
    }
  }

  const columns = new Map();
  for (const node of nodes) {
    const col = layer.get(node.id) ?? 0;
    if (!columns.has(col)) columns.set(col, []);
    columns.get(col).push(node);
  }

  const colSpacing = 320;
  const rowSpacing = 144;
  const startX = 80;
  const centerY = 220;
  const positioned = new Map();

  for (const [colIndex, colNodes] of [...columns.entries()].sort((a, b) => a[0] - b[0])) {
    colNodes.sort((a, b) => {
      const aParents = incoming.get(a.id) ?? [];
      const bParents = incoming.get(b.id) ?? [];
      const aAvg = aParents.length
        ? aParents.reduce((sum, pid) => sum + (positioned.get(pid)?.y ?? byId.get(pid)?.position.y ?? 0), 0) / aParents.length
        : a.position.y;
      const bAvg = bParents.length
        ? bParents.reduce((sum, pid) => sum + (positioned.get(pid)?.y ?? byId.get(pid)?.position.y ?? 0), 0) / bParents.length
        : b.position.y;
      if (aAvg !== bAvg) return aAvg - bAvg;
      return a.position.y - b.position.y;
    });

    const totalHeight = (colNodes.length - 1) * rowSpacing;
    const startY = centerY - totalHeight / 2;
    colNodes.forEach((node, idx) => {
      const x = Math.round((startX + colIndex * colSpacing) / 16) * 16;
      const y = Math.round((startY + idx * rowSpacing) / 16) * 16;
      positioned.set(node.id, { x, y });
    });
  }

  return nodes.map((node) => ({
    ...node,
    position: positioned.get(node.id) ?? node.position,
  }));
}

export function toDefinition(name, description, nodes, edges) {
  return {
    schema_version: 1,
    name: name.trim() || "Untitled workflow",
    description,
    nodes: nodes.map((node) => ({
      id: node.id,
      type: node.data.nodeType,
      name: node.data.name.trim() || node.data.spec?.label || node.data.nodeType,
      params: node.data.params,
      position: { x: node.position.x, y: node.position.y },
      retry: node.data.retry,
      timeout_seconds: node.data.timeoutSeconds,
      on_error: node.data.onError,
    })),
    edges: edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      source_handle: edge.sourceHandle ?? "main",
      target: edge.target,
      target_handle: edge.targetHandle ?? "main",
    })),
  };
}
