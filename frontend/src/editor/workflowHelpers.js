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
