import { useState } from "react";
import { Trash2, X } from "lucide-react";
import { defaultForSchema, schemaDefault } from "./workflowHelpers";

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
      <span>{label} <small>JSON</small></span>
      <textarea
        className="code-input"
        spellCheck="false"
        rows={Math.min(7, Math.max(3, draft.split("\n").length))}
        value={draft}
        onChange={(event) => validate(event.target.value)}
      />
      {error && <small className="field-error">{error}</small>}
    </label>
  );
}

function ParamField({ name, schema, value, nodeType, onChange, onValidityChange }) {
  const label = name.replaceAll("_", " ");
  if (schema.enum) {
    return (
      <label className="field">
        <span>{label}</span>
        <select value={value ?? schema.default ?? schema.enum[0]} onChange={(event) => onChange(event.target.value)}>
          {schema.enum.map((option) => <option key={option} value={option}>{option}</option>)}
        </select>
      </label>
    );
  }
  if (schema.type === "boolean") {
    return (
      <label className="toggle-field">
        <span>{label}</span>
        <input type="checkbox" checked={Boolean(value)} onChange={(event) => onChange(event.target.checked)} />
      </label>
    );
  }
  if (schema.type === "object" || schema.type === "array" || (nodeType === "http_request" && name === "body")) {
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
    return (
      <label className="field">
        <span>{label}</span>
        <input
          type="text"
          value={value ?? ""}
          placeholder={name === "left" ? "{{ item.amount }}" : "100"}
          onChange={(event) => {
            const text = event.target.value;
            try {
              onChange(JSON.parse(text));
            } catch {
              onChange(text);
            }
          }}
        />
        {schema.description && <small>{schema.description}</small>}
      </label>
    );
  }
  if (schema.type === "integer" || schema.type === "number") {
    return (
      <label className="field">
        <span>{label}</span>
        <input
          type="number"
          value={value ?? ""}
          min={schema.minimum}
          max={schema.maximum}
          step={schema.type === "integer" ? "1" : "any"}
          onChange={(event) => onChange(event.target.value === "" ? "" : Number(event.target.value))}
        />
      </label>
    );
  }
  return (
    <label className="field">
      <span>{label}</span>
      {name === "body" || name === "subject" ? (
        <textarea rows={name === "body" ? 5 : 2} value={value ?? ""} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <input
          type="text"
          value={value ?? ""}
          placeholder={schema.description?.includes("{{") ? "{{ item.value }}" : ""}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
      {schema.description && <small>{schema.description}</small>}
    </label>
  );
}

function SchemaArgumentField({ name, schema = {}, value, onChange }) {
  if (schema.anyOf?.length) schema = schema.anyOf.find((candidate) => candidate.type !== "null") ?? schema.anyOf[0];
  if (schema.oneOf?.length) schema = schema.oneOf.find((candidate) => candidate.type !== "null") ?? schema.oneOf[0];
  const label = schema.title ?? name.replaceAll("_", " ");
  if (schema.enum) {
    return (
      <label className="field">
        <span>{label}</span>
        <select value={JSON.stringify(value)} onChange={(event) => onChange(JSON.parse(event.target.value))}>
          {schema.enum.map((item, index) => <option key={index} value={JSON.stringify(item)}>{String(item)}</option>)}
        </select>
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
              onChange={(next) => onChange(value.map((entry, itemIndex) => (itemIndex === index ? next : entry)))}
            />
            <button className="danger-quiet" type="button" onClick={() => onChange(value.filter((_, itemIndex) => itemIndex !== index))}>
              Remove
            </button>
          </div>
        ))}
        <button className="button secondary compact" type="button" onClick={() => onChange([...(Array.isArray(value) ? value : []), schemaDefault(schema.items ?? {})])}>
          Add item
        </button>
      </div>
    );
  }
  if (schema.type === "boolean") {
    return (
      <label className="toggle-field">
        <span>{label}</span>
        <input type="checkbox" checked={Boolean(value)} onChange={(event) => onChange(event.target.checked)} />
      </label>
    );
  }
  if (["integer", "number"].includes(schema.type)) {
    return (
      <label className="field">
        <span>{label}</span>
        <input
          type="number"
          min={schema.minimum}
          max={schema.maximum}
          step={schema.type === "integer" ? 1 : "any"}
          value={value ?? ""}
          onChange={(event) => onChange(event.target.value === "" ? null : Number(event.target.value))}
        />
        {schema.description && <small>{schema.description}</small>}
      </label>
    );
  }
  return (
    <label className="field">
      <span>{label}</span>
      {schema.format === "textarea" || schema.description?.length > 100 ? (
        <textarea rows={3} value={value ?? ""} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <input type="text" value={value ?? ""} onChange={(event) => onChange(event.target.value)} />
      )}
      {schema.description && <small>{schema.description}</small>}
    </label>
  );
}

export default function NodeInspector({
  node,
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
  const spec = node.data.spec;
  const properties = spec?.params_schema?.properties ?? {};
  const selectedServer = mcpServers.find((server) => server.id === node.data.params.server_id);
  const selectedTool = selectedServer?.tools_cache?.find((tool) => tool.name === node.data.params.tool_name);
  const toolProperties = selectedTool?.input_schema?.properties ?? {};
  const hasToolProperties = Object.keys(toolProperties).length > 0;
  const [rawArgsMode, setRawArgsMode] = useState(false);
  const showRawArgs = !hasToolProperties || rawArgsMode;

  return (
    <aside className="inspector">
      <div className="inspector-header">
        <div>
          <span className="panel-kicker">NODE SETTINGS</span>
          <h2>Configure node</h2>
        </div>
        <button className="icon-button" aria-label="Close settings" onClick={() => onUpdate(null)}><X size={17} /></button>
      </div>
      <div className="inspector-body">
        <div className="node-type-chip">
          <span className={`category-dot ${node.data.category}`} />
          {spec?.label ?? node.data.nodeType}
        </div>
        {node.data.validationError && <p className="inline-error">{node.data.validationError}</p>}
        <label className="field">
          <span>Node name</span>
          <input value={node.data.name} onChange={(event) => onUpdate({ name: event.target.value })} />
        </label>
        <div className="divider-label"><span>Parameters</span></div>
        {Object.entries(properties).map(([name, schema]) => (
          name === "credential_id" ? (
            <label className="field" key={name}>
              <span>SMTP credential</span>
              <select value={node.data.params[name] ?? ""} onChange={(event) => onUpdate({ params: { ...node.data.params, [name]: event.target.value } })}>
                <option value="">Choose a credential</option>
                {credentials.filter((credential) => credential.type === "smtp").map((credential) => (
                  <option key={credential.id} value={credential.id}>{credential.name}</option>
                ))}
              </select>
              <button className="button secondary compact" type="button" onClick={onManageCredentials}>Manage email credentials</button>
            </label>
          ) : node.data.nodeType === "mcp_tool" && name === "server_id" ? (
            <label className="field" key={name}>
              <span>MCP server</span>
              <select
                value={node.data.params.server_id ?? ""}
                onChange={(event) => {
                  const server = mcpServers.find((item) => item.id === event.target.value);
                  const firstTool = server?.tools_cache?.[0];
                  onUpdate({
                    params: {
                      ...node.data.params,
                      server_id: event.target.value,
                      tool_name: firstTool?.name ?? "",
                      arguments: schemaDefault(firstTool?.input_schema ?? { type: "object", properties: {} }),
                    },
                  });
                }}
              >
                <option value="">Choose a server</option>
                {mcpServers.map((server) => <option key={server.id} value={server.id}>{server.name}</option>)}
              </select>
              <button className="button secondary compact" type="button" onClick={onManageMcpServers}>Manage MCP servers</button>
            </label>
          ) : node.data.nodeType === "mcp_tool" && name === "tool_name" ? (
            <label className="field" key={name}>
              <span>MCP tool</span>
              <select
                value={node.data.params.tool_name ?? ""}
                disabled={!selectedServer}
                onChange={(event) => {
                  const tool = selectedServer?.tools_cache?.find((item) => item.name === event.target.value);
                  onUpdate({
                    params: {
                      ...node.data.params,
                      tool_name: event.target.value,
                      arguments: schemaDefault(tool?.input_schema ?? { type: "object", properties: {} }),
                    },
                  });
                }}
              >
                <option value="">Choose a tool</option>
                {(selectedServer?.tools_cache ?? []).map((tool) => <option key={tool.name} value={tool.name}>{tool.name}</option>)}
              </select>
              {selectedTool?.description && <small>{selectedTool.description}</small>}
            </label>
          ) : node.data.nodeType === "mcp_tool" && name === "arguments" ? null : (
            <ParamField
              key={`${node.id}:${name}`}
              name={name}
              schema={schema}
              value={Object.hasOwn(node.data.params, name) ? node.data.params[name] : defaultForSchema(schema)}
              nodeType={node.data.nodeType}
              onChange={(value) => onUpdate({ params: { ...node.data.params, [name]: value } })}
              onValidityChange={(fieldName, invalid) => onValidityChange(`${node.id}:${fieldName}`, invalid)}
            />
          )
        ))}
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
                onChange={(parsed) => onUpdate({ params: { ...node.data.params, arguments: parsed } })}
                onValidityChange={(fieldName, invalid) => onValidityChange(`${node.id}:${fieldName}`, invalid)}
              />
            ) : (
              Object.entries(toolProperties).map(([argName, schema]) => (
                <SchemaArgumentField
                  key={`${selectedServer.id}:${selectedTool.name}:${argName}`}
                  name={argName}
                  schema={schema}
                  value={node.data.params.arguments?.[argName] ?? schemaDefault(schema)}
                  onChange={(value) => onUpdate({ params: { ...node.data.params, arguments: { ...(node.data.params.arguments ?? {}), [argName]: value } } })}
                />
              ))
            )}
          </div>
        )}
        {Object.keys(properties).length === 0 && <p className="muted-copy">This node has no configurable parameters.</p>}
        {node.data.category !== "trigger" && (
          <div className="expression-helper">
            <span className="expression-helper-label">Expressions (click to copy)</span>
            <div className="expression-chips">
              {["{{ item }}", "{{ trigger }}", "{{ execution.id }}"].map((expr) => (
                <button key={expr} type="button" className="expression-chip" onClick={() => onCopyExpression(expr)}>
                  {expr}
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="divider-label"><span>Execution</span></div>
        <label className="field">
          <span>Timeout · seconds</span>
          <input
            type="number"
            min="1"
            max="3600"
            value={node.data.timeoutSeconds}
            onChange={(event) => onUpdate({ timeoutSeconds: Number(event.target.value) })}
          />
        </label>
        <label className="field">
          <span>On error</span>
          <select value={node.data.onError} onChange={(event) => onUpdate({ onError: event.target.value })}>
            <option value="stop">Stop workflow</option>
            <option value="continue">Continue workflow</option>
          </select>
        </label>
        <label className="field">
          <span>Maximum attempts</span>
          <input
            type="number"
            min="1"
            max="10"
            value={node.data.retry.max_attempts}
            onChange={(event) => onUpdate({ retry: { ...node.data.retry, max_attempts: Number(event.target.value) } })}
          />
        </label>
        {invalidFields.length > 0 && <p className="inline-error">Fix invalid JSON fields before saving.</p>}
      </div>
      <div className="inspector-footer">
        <button className="danger-quiet" onClick={onDelete}><Trash2 size={15} /> Delete node</button>
      </div>
    </aside>
  );
}
