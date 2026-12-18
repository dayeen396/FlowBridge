import { useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  Braces,
  ChevronDown,
  Code2,
  Copy,
  SlidersHorizontal,
  Sparkles,
  Terminal,
  Trash2,
  X,
} from "lucide-react";
import { Button, IconButton, Input, Select, StatusPill, Textarea } from "../ui";
import { getCategoryTone } from "../WorkflowNode";
import { defaultForSchema, nodeIcons, schemaDefault } from "./workflowHelpers";

const WIDTH_STORAGE_KEY = "flowbridge-inspector-width";
const DEFAULT_WIDTH = 376;
const MIN_WIDTH = 310;
const MAX_WIDTH = 560;

function readSavedWidth() {
  try {
    const raw = Number(window.localStorage.getItem(WIDTH_STORAGE_KEY));
    if (Number.isFinite(raw) && raw >= MIN_WIDTH && raw <= MAX_WIDTH) return raw;
  } catch {
    // ignore storage errors
  }
  return DEFAULT_WIDTH;
}

function extractExpressions(value) {
  if (typeof value !== "string" || !value.includes("{{")) return [];
  const matches = value.match(/\{\{[^}]+\}\}/g);
  return matches ? [...new Set(matches)] : [];
}

function JsonField({ name, label, value, isArray, isAny, onChange, onValidityChange }) {
  const [draft, setDraft] = useState(() => JSON.stringify(value, null, 2));
  const [error, setError] = useState("");

  function validate(text) {
    setDraft(text);
    try {
      const parsed = JSON.parse(text);
      if (isArray && !Array.isArray(parsed)) throw new Error("Expected a JSON array.");
      if (!isArray && (parsed === null || Array.isArray(parsed) || typeof parsed !== "object")) {
        if (!isAny) throw new Error("Expected a JSON object.");
      }
      setError("");
      onValidityChange(name, false);
      onChange(parsed);
    } catch (parseError) {
      setError(parseError instanceof SyntaxError ? "Enter valid JSON." : parseError.message);
      onValidityChange(name, true);
    }
  }

  return (
    <label className={`field json-field ${error ? "has-error" : ""}`}>
      <span>
        {label} <small>JSON</small>
      </span>
      <Textarea
        mono
        error={Boolean(error)}
        spellCheck="false"
        rows={Math.min(7, Math.max(3, draft.split("\n").length))}
        value={draft}
        onChange={(event) => validate(event.target.value)}
      />
      {error && <small className="field-error">{error}</small>}
    </label>
  );
}

function ExpressionChipPreview({ value }) {
  const tokens = extractExpressions(value);
  if (tokens.length === 0) return null;
  return (
    <div className="insp-expr-detected" aria-label="Detected expressions">
      {tokens.map((token) => (
        <span key={token} className="insp-expr-pill">
          {token}
        </span>
      ))}
    </div>
  );
}

function ParamField({ name, schema, value, nodeType, onChange, onValidityChange, onFocusField }) {
  const label = name.replaceAll("_", " ");
  if (schema.enum) {
    return (
      <label className="field">
        <span>{label}</span>
        <Select
          value={value ?? schema.default ?? schema.enum[0]}
          onChange={(event) => onChange(event.target.value)}
        >
          {schema.enum.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </Select>
      </label>
    );
  }
  if (schema.type === "boolean") {
    return (
      <label className="toggle-field">
        <span>{label}</span>
        <input
          type="checkbox"
          checked={Boolean(value)}
          onChange={(event) => onChange(event.target.checked)}
        />
      </label>
    );
  }
  if (
    schema.type === "object" ||
    schema.type === "array" ||
    (nodeType === "http_request" && name === "body")
  ) {
    return (
      <JsonField
        name={name}
        label={label}
        value={value}
        isArray={schema.type === "array"}
        isAny={schema.type !== "object" && schema.type !== "array"}
        onChange={onChange}
        onValidityChange={onValidityChange}
      />
    );
  }
  if (!schema.type && nodeType === "condition") {
    const strVal = value ?? "";
    const hasExpr = typeof strVal === "string" && strVal.includes("{{");
    return (
      <label className="field">
        <span>{label}</span>
        <Input
          type="text"
          mono={hasExpr}
          value={strVal}
          placeholder={name === "left" ? "{{ item.amount }}" : "100"}
          onFocus={() => onFocusField?.(name)}
          onChange={(event) => {
            const text = event.target.value;
            try {
              onChange(JSON.parse(text));
            } catch {
              onChange(text);
            }
          }}
        />
        <ExpressionChipPreview value={strVal} />
        {schema.description && <small>{schema.description}</small>}
      </label>
    );
  }
  if (schema.type === "integer" || schema.type === "number") {
    return (
      <label className="field">
        <span>{label}</span>
        <Input
          type="number"
          value={value ?? ""}
          min={schema.minimum}
          max={schema.maximum}
          step={schema.type === "integer" ? "1" : "any"}
          onChange={(event) =>
            onChange(event.target.value === "" ? "" : Number(event.target.value))
          }
        />
      </label>
    );
  }

  const strVal = value ?? "";
  const isExpr = typeof strVal === "string" && strVal.includes("{{");
  const isMono = isExpr || name === "url" || schema.description?.includes("{{");

  return (
    <label className="field">
      <span>{label}</span>
      {name === "body" || name === "subject" ? (
        <Textarea
          mono={isMono}
          rows={name === "body" ? 5 : 2}
          value={strVal}
          onFocus={() => onFocusField?.(name)}
          onChange={(event) => onChange(event.target.value)}
        />
      ) : (
        <Input
          type="text"
          mono={isMono}
          value={strVal}
          placeholder={schema.description?.includes("{{") ? "{{ item.value }}" : ""}
          onFocus={() => onFocusField?.(name)}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
      <ExpressionChipPreview value={strVal} />
      {schema.description && <small>{schema.description}</small>}
    </label>
  );
}

function SchemaArgumentField({ name, schema = {}, value, onChange }) {
  if (schema.anyOf?.length) {
    schema = schema.anyOf.find((candidate) => candidate.type !== "null") ?? schema.anyOf[0];
  }
  if (schema.oneOf?.length) {
    schema = schema.oneOf.find((candidate) => candidate.type !== "null") ?? schema.oneOf[0];
  }
  const label = schema.title ?? name.replaceAll("_", " ");
  if (schema.enum) {
    return (
      <label className="field">
        <span>{label}</span>
        <Select
          value={JSON.stringify(value)}
          onChange={(event) => onChange(JSON.parse(event.target.value))}
        >
          {schema.enum.map((item, index) => (
            <option key={index} value={JSON.stringify(item)}>
              {String(item)}
            </option>
          ))}
        </Select>
        {schema.description && <small>{schema.description}</small>}
      </label>
    );
  }
  if (schema.type === "object") {
    return (
      <fieldset className="schema-object">
        <legend>{label}</legend>
        {schema.description && <small>{schema.description}</small>}
        {Object.entries(schema.properties ?? {}).map(([child, childSchema]) => (
          <SchemaArgumentField
            key={child}
            name={child}
            schema={childSchema}
            value={value?.[child] ?? schemaDefault(childSchema)}
            onChange={(next) => onChange({ ...(value ?? {}), [child]: next })}
          />
        ))}
      </fieldset>
    );
  }
  if (schema.type === "array") {
    return (
      <div className="schema-array">
        <span>{label}</span>
        {schema.description && <small>{schema.description}</small>}
        {(Array.isArray(value) ? value : []).map((item, index) => (
          <div className="schema-array-item" key={index}>
            <SchemaArgumentField
              name={`${name} ${index + 1}`}
              schema={schema.items ?? {}}
              value={item}
              onChange={(next) =>
                onChange(value.map((entry, itemIndex) => (itemIndex === index ? next : entry)))
              }
            />
            <Button
              variant="danger-ghost"
              size="sm"
              onClick={() => onChange(value.filter((_, itemIndex) => itemIndex !== index))}
            >
              Remove
            </Button>
          </div>
        ))}
        <Button
          variant="secondary"
          size="sm"
          onClick={() =>
            onChange([...(Array.isArray(value) ? value : []), schemaDefault(schema.items ?? {})])
          }
        >
          Add item
        </Button>
      </div>
    );
  }
  if (schema.type === "boolean") {
    return (
      <label className="toggle-field">
        <span>{label}</span>
        <input
          type="checkbox"
          checked={Boolean(value)}
          onChange={(event) => onChange(event.target.checked)}
        />
      </label>
    );
  }
  if (["integer", "number"].includes(schema.type)) {
    return (
      <label className="field">
        <span>{label}</span>
        <Input
          type="number"
          min={schema.minimum}
          max={schema.maximum}
          step={schema.type === "integer" ? 1 : "any"}
          value={value ?? ""}
          onChange={(event) =>
            onChange(event.target.value === "" ? null : Number(event.target.value))
          }
        />
        {schema.description && <small>{schema.description}</small>}
      </label>
    );
  }
  const strVal = value ?? "";
  return (
    <label className="field">
      <span>{label}</span>
      {schema.format === "textarea" || schema.description?.length > 100 ? (
        <Textarea
          mono={typeof strVal === "string" && strVal.includes("{{")}
          rows={3}
          value={strVal}
          onChange={(event) => onChange(event.target.value)}
        />
      ) : (
        <Input
          type="text"
          mono={typeof strVal === "string" && strVal.includes("{{")}
          value={strVal}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
      <ExpressionChipPreview value={strVal} />
      {schema.description && <small>{schema.description}</small>}
    </label>
  );
}

function findUpstreamNodes(nodeId, nodes = [], edges = []) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const visited = new Set();
  const queue = [nodeId];
  const upstream = [];
  while (queue.length > 0) {
    const current = queue.shift();
    for (const edge of edges) {
      if (edge.target === current && !visited.has(edge.source) && edge.source !== nodeId) {
        visited.add(edge.source);
        const src = byId.get(edge.source);
        if (src) upstream.push(src);
        queue.push(edge.source);
      }
    }
  }
  return upstream;
}

export default function NodeInspector({
  node,
  nodes = [],
  edges = [],
  lastNodeRun = null,
  onUpdate,
  onDelete,
  invalidFields,
  onValidityChange,
  credentials,
  onManageCredentials,
  mcpServers,
  onManageMcpServers,
  onCopyExpression,
}) {
  const [activeTab, setActiveTab] = useState("parameters");
  const [drawerWidth, setDrawerWidth] = useState(readSavedWidth);
  const [rawArgsMode, setRawArgsMode] = useState(false);
  const [varPickerOpen, setVarPickerOpen] = useState(false);
  const lastFocusedFieldRef = useRef(null);

  const spec = node.data.spec;
  const Icon = nodeIcons[node.data.nodeType] ?? Braces;
  const tone = getCategoryTone(node.data.category, node.data.nodeType);
  const properties = spec?.params_schema?.properties ?? {};
  const selectedServer = mcpServers.find((server) => server.id === node.data.params.server_id);
  const selectedTool = selectedServer?.tools_cache?.find(
    (tool) => tool.name === node.data.params.tool_name,
  );
  const toolProperties = selectedTool?.input_schema?.properties ?? {};
  const hasToolProperties = Object.keys(toolProperties).length > 0;
  const showRawArgs = !hasToolProperties || rawArgsMode;

  const upstreamVariables = useMemo(() => {
    const upstream = findUpstreamNodes(node.id, nodes, edges);
    const items = [
      { label: "Current item", expr: "{{ item }}" },
      { label: "Trigger payload", expr: "{{ trigger }}" },
      { label: "Execution ID", expr: "{{ execution.id }}" },
    ];
    for (const up of upstream) {
      const sampleKeys =
        up.data?.nodeType === "manual_trigger" && up.data?.params?.sample_data
          ? Object.keys(up.data.params.sample_data)
          : up.data?.nodeType === "data_processing" && up.data?.params?.fields
            ? Object.keys(up.data.params.fields)
            : [];
      if (sampleKeys.length > 0) {
        for (const key of sampleKeys.slice(0, 4)) {
          items.push({ label: `${up.data.name} → ${key}`, expr: `{{ item.${key} }}` });
        }
      } else {
        items.push({ label: `${up.data.name} output`, expr: `{{ nodes.${up.id}.main }}` });
      }
    }
    return items;
  }, [node.id, nodes, edges]);

  function startResize(event) {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = drawerWidth;
    const onMove = (moveEvent) => {
      const next = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, startWidth + (startX - moveEvent.clientX)));
      setDrawerWidth(next);
    };
    const onUp = (upEvent) => {
      const finalW = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, startWidth + (startX - upEvent.clientX)));
      try {
        window.localStorage.setItem(WIDTH_STORAGE_KEY, String(Math.round(finalW)));
      } catch {
        // ignore storage errors
      }
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }

  function handleInsertVariable(expr) {
    const targetField = lastFocusedFieldRef.current;
    if (targetField && typeof node.data.params[targetField] === "string") {
      onUpdate({
        params: {
          ...node.data.params,
          [targetField]: `${node.data.params[targetField]}${expr}`,
        },
      });
    }
    onCopyExpression?.(expr);
  }

  return (
    <aside
      className="inspector insp-drawer"
      style={{ width: `${drawerWidth}px` }}
      aria-label="Node inspector"
    >
      <div
        className="insp-resize-handle"
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize inspector panel"
        onMouseDown={startResize}
      />

      <div className="insp-header">
        <span className={`flow-node-tile tone-${tone}`} aria-hidden="true">
          <Icon size={16} />
        </span>
        <div className="insp-header-copy">
          <span className="panel-kicker">{spec?.label ?? node.data.nodeType}</span>
          <h2>Configure node</h2>
        </div>
        <IconButton size="sm" variant="ghost" aria-label="Close settings" onClick={() => onUpdate(null)}>
          <X size={16} />
        </IconButton>
      </div>

      <div className="insp-tabs" role="tablist" aria-label="Inspector sections">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "parameters"}
          className={`insp-tab ${activeTab === "parameters" ? "is-active" : ""}`}
          onClick={() => setActiveTab("parameters")}
        >
          <Code2 size={13} aria-hidden="true" />
          <span>Parameters</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "settings"}
          className={`insp-tab ${activeTab === "settings" ? "is-active" : ""}`}
          onClick={() => setActiveTab("settings")}
        >
          <SlidersHorizontal size={13} aria-hidden="true" />
          <span>Settings</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "output"}
          className={`insp-tab ${activeTab === "output" ? "is-active" : ""}`}
          onClick={() => setActiveTab("output")}
        >
          <Terminal size={13} aria-hidden="true" />
          <span>Output</span>
          {lastNodeRun && <span className={`insp-tab-dot status-${lastNodeRun.status}`} />}
        </button>
      </div>

      <div className="inspector-body insp-body">
        {(node.data.validationError || invalidFields.length > 0) && (
          <div className="insp-validation-banner" role="alert">
            <AlertCircle size={15} aria-hidden="true" />
            <span>
              {node.data.validationError || "Fix invalid JSON fields before saving."}
            </span>
          </div>
        )}

        {activeTab === "parameters" && (
          <>
            <label className="field">
              <span>Node name</span>
              <Input
                value={node.data.name}
                onChange={(event) => onUpdate({ name: event.target.value })}
              />
            </label>

            {node.data.category !== "trigger" && (
              <div className="insp-var-helper">
                <button
                  type="button"
                  className="insp-var-toggle"
                  aria-expanded={varPickerOpen}
                  onClick={() => setVarPickerOpen((v) => !v)}
                >
                  <Sparkles size={13} aria-hidden="true" />
                  <span>Insert variable</span>
                  <ChevronDown
                    size={13}
                    className={varPickerOpen ? "is-rotated" : ""}
                    aria-hidden="true"
                  />
                </button>
                {varPickerOpen && (
                  <div className="insp-var-list">
                    {upstreamVariables.map((item) => (
                      <button
                        key={`${item.label}-${item.expr}`}
                        type="button"
                        className="insp-var-item"
                        onClick={() => handleInsertVariable(item.expr)}
                      >
                        <span className="insp-var-label">{item.label}</span>
                        <code>{item.expr}</code>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="divider-label">
              <span>Parameters</span>
            </div>

            {Object.entries(properties).map(([name, schema]) =>
              name === "credential_id" ? (
                <label className="field" key={name}>
                  <span>SMTP credential</span>
                  <Select
                    value={node.data.params[name] ?? ""}
                    onChange={(event) =>
                      onUpdate({ params: { ...node.data.params, [name]: event.target.value } })
                    }
                  >
                    <option value="">Choose a credential</option>
                    {credentials
                      .filter((credential) => credential.type === "smtp")
                      .map((credential) => (
                        <option key={credential.id} value={credential.id}>
                          {credential.name}
                        </option>
                      ))}
                  </Select>
                  <Button variant="secondary" size="sm" onClick={onManageCredentials}>
                    Manage email credentials
                  </Button>
                </label>
              ) : node.data.nodeType === "mcp_tool" && name === "server_id" ? (
                <label className="field" key={name}>
                  <span>MCP server</span>
                  <Select
                    value={node.data.params.server_id ?? ""}
                    onChange={(event) => {
                      const server = mcpServers.find((item) => item.id === event.target.value);
                      const firstTool = server?.tools_cache?.[0];
                      onUpdate({
                        params: {
                          ...node.data.params,
                          server_id: event.target.value,
                          tool_name: firstTool?.name ?? "",
                          arguments: schemaDefault(
                            firstTool?.input_schema ?? { type: "object", properties: {} },
                          ),
                        },
                      });
                    }}
                  >
                    <option value="">Choose a server</option>
                    {mcpServers.map((server) => (
                      <option key={server.id} value={server.id}>
                        {server.name}
                      </option>
                    ))}
                  </Select>
                  <Button variant="secondary" size="sm" onClick={onManageMcpServers}>
                    Manage MCP servers
                  </Button>
                </label>
              ) : node.data.nodeType === "mcp_tool" && name === "tool_name" ? (
                <label className="field" key={name}>
                  <span>MCP tool</span>
                  <Select
                    value={node.data.params.tool_name ?? ""}
                    disabled={!selectedServer}
                    onChange={(event) => {
                      const tool = selectedServer?.tools_cache?.find(
                        (item) => item.name === event.target.value,
                      );
                      onUpdate({
                        params: {
                          ...node.data.params,
                          tool_name: event.target.value,
                          arguments: schemaDefault(
                            tool?.input_schema ?? { type: "object", properties: {} },
                          ),
                        },
                      });
                    }}
                  >
                    <option value="">Choose a tool</option>
                    {(selectedServer?.tools_cache ?? []).map((tool) => (
                      <option key={tool.name} value={tool.name}>
                        {tool.name}
                      </option>
                    ))}
                  </Select>
                  {selectedTool?.description && <small>{selectedTool.description}</small>}
                </label>
              ) : node.data.nodeType === "mcp_tool" && name === "arguments" ? null : (
                <ParamField
                  key={`${node.id}:${name}`}
                  name={name}
                  schema={schema}
                  value={
                    Object.hasOwn(node.data.params, name)
                      ? node.data.params[name]
                      : defaultForSchema(schema)
                  }
                  nodeType={node.data.nodeType}
                  onFocusField={(fieldName) => {
                    lastFocusedFieldRef.current = fieldName;
                  }}
                  onChange={(value) =>
                    onUpdate({ params: { ...node.data.params, [name]: value } })
                  }
                  onValidityChange={(fieldName, invalid) =>
                    onValidityChange(`${node.id}:${fieldName}`, invalid)
                  }
                />
              ),
            )}

            {node.data.nodeType === "mcp_tool" && selectedTool && (
              <div className="tool-arguments">
                <div className="divider-label tool-args-header">
                  <span>Tool arguments</span>
                  {hasToolProperties && (
                    <button
                      type="button"
                      className="text-toggle"
                      onClick={() => setRawArgsMode((current) => !current)}
                    >
                      {rawArgsMode ? "Form view" : "Raw JSON"}
                    </button>
                  )}
                </div>
                {showRawArgs ? (
                  <JsonField
                    key={`${node.id}:${selectedServer?.id}:${selectedTool.name}:raw-args`}
                    name="arguments"
                    label="Arguments"
                    value={node.data.params.arguments ?? {}}
                    onChange={(parsed) =>
                      onUpdate({ params: { ...node.data.params, arguments: parsed } })
                    }
                    onValidityChange={(fieldName, invalid) =>
                      onValidityChange(`${node.id}:${fieldName}`, invalid)
                    }
                  />
                ) : (
                  Object.entries(toolProperties).map(([argName, schema]) => (
                    <SchemaArgumentField
                      key={`${selectedServer.id}:${selectedTool.name}:${argName}`}
                      name={argName}
                      schema={schema}
                      value={node.data.params.arguments?.[argName] ?? schemaDefault(schema)}
                      onChange={(value) =>
                        onUpdate({
                          params: {
                            ...node.data.params,
                            arguments: { ...(node.data.params.arguments ?? {}), [argName]: value },
                          },
                        })
                      }
                    />
                  ))
                )}
              </div>
            )}

            {Object.keys(properties).length === 0 && (
              <p className="muted-copy">This node has no configurable parameters.</p>
            )}
          </>
        )}

        {activeTab === "settings" && (
          <div className="insp-settings-grid">
            <div className="divider-label">
              <span>Execution policy</span>
            </div>
            <label className="field">
              <span>Timeout (seconds)</span>
              <Input
                type="number"
                min="1"
                max="3600"
                value={node.data.timeoutSeconds}
                onChange={(event) => onUpdate({ timeoutSeconds: Number(event.target.value) })}
              />
              <small>Maximum time allowed for a single attempt (1–3600s).</small>
            </label>
            <label className="field">
              <span>On error</span>
              <Select
                value={node.data.onError}
                onChange={(event) => onUpdate({ onError: event.target.value })}
              >
                <option value="stop">Stop workflow</option>
                <option value="continue">Continue workflow</option>
              </Select>
              <small>Choose whether a node failure halts downstream steps.</small>
            </label>
            <div className="divider-label">
              <span>Retry strategy</span>
            </div>
            <label className="field">
              <span>Maximum attempts</span>
              <Input
                type="number"
                min="1"
                max="10"
                value={node.data.retry.max_attempts}
                onChange={(event) =>
                  onUpdate({
                    retry: { ...node.data.retry, max_attempts: Number(event.target.value) },
                  })
                }
              />
            </label>
            <label className="field">
              <span>Initial backoff (seconds)</span>
              <Input
                type="number"
                min="0"
                max="300"
                value={node.data.retry.backoff_seconds ?? 2}
                onChange={(event) =>
                  onUpdate({
                    retry: { ...node.data.retry, backoff_seconds: Number(event.target.value) },
                  })
                }
              />
            </label>
          </div>
        )}

        {activeTab === "output" && (
          <div className="insp-output-panel">
            {lastNodeRun ? (
              <>
                <div className="insp-output-meta">
                  <StatusPill status={lastNodeRun.status} />
                  {lastNodeRun.duration_ms != null && (
                    <span className="insp-output-dur">{lastNodeRun.duration_ms} ms</span>
                  )}
                  {lastNodeRun.output && (
                    <IconButton
                      size="sm"
                      variant="ghost"
                      aria-label="Copy output JSON"
                      onClick={() =>
                        onCopyExpression?.(JSON.stringify(lastNodeRun.output, null, 2))
                      }
                    >
                      <Copy size={13} />
                    </IconButton>
                  )}
                </div>
                {lastNodeRun.error && (
                  <div className="insp-validation-banner" role="alert">
                    <AlertCircle size={15} aria-hidden="true" />
                    <div>
                      <strong>{lastNodeRun.error.code}</strong>
                      <p style={{ margin: "2px 0 0" }}>{lastNodeRun.error.message}</p>
                    </div>
                  </div>
                )}
                {lastNodeRun.output ? (
                  <pre className="insp-output-pre">
                    {JSON.stringify(lastNodeRun.output, null, 2)}
                  </pre>
                ) : (
                  <p className="muted-copy">No output payload recorded for this attempt.</p>
                )}
              </>
            ) : (
              <div className="insp-output-empty">
                <Terminal size={20} aria-hidden="true" />
                <strong>No run output yet</strong>
                <p>Run this workflow to inspect this node&rsquo;s latest result right here.</p>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="inspector-footer">
        <Button variant="danger-ghost" size="sm" leftIcon={<Trash2 size={14} />} onClick={onDelete}>
          Delete node
        </Button>
      </div>
    </aside>
  );
}
