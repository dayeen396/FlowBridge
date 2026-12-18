import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Code2,
  PlugZap,
  RefreshCw,
  Server,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { Badge, Button, IconButton, Input, Select, useFocusTrap } from "../ui";
import { formatLastRefreshed } from "./workflowHelpers";

function McpServerCard({ server, onRefresh, onDelete }) {
  const [toolsOpen, setToolsOpen] = useState(false);
  const [expandedTool, setExpandedTool] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const tools = server.tools_cache ?? [];
  const hasRefreshed = Boolean(server.tools_refreshed_at);

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await onRefresh(server.id);
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <article className="mcp-card">
      <div className="mcp-card-top">
        <div className="mcp-card-title-row">
          <span
            className={`mcp-status-dot ${hasRefreshed ? "is-online" : "is-idle"}`}
            title={hasRefreshed ? "Connected" : "Not yet refreshed"}
          />
          <div className="mcp-card-heading">
            <strong>{server.name}</strong>
            <span className="mcp-card-url">{server.url}</span>
          </div>
        </div>
        <div className="mcp-card-actions">
          <IconButton
            size="sm"
            variant="secondary"
            aria-label={`Refresh ${server.name}`}
            disabled={refreshing}
            onClick={handleRefresh}
          >
            <RefreshCw size={13} className={refreshing ? "spin" : ""} />
          </IconButton>
          <IconButton
            size="sm"
            variant="danger-ghost"
            aria-label={`Delete ${server.name}`}
            onClick={() => onDelete(server.id)}
          >
            <Trash2 size={13} />
          </IconButton>
        </div>
      </div>

      <div className="mcp-card-meta">
        <Badge tone="accent">
          {server.transport === "streamable_http" ? "Streamable HTTP" : "SSE"}
        </Badge>
        <Badge tone="neutral">
          <Wrench size={11} aria-hidden="true" />
          {tools.length} {tools.length === 1 ? "tool" : "tools"}
        </Badge>
        <span className="mcp-refreshed-text">
          {formatLastRefreshed(server.tools_refreshed_at)}
        </span>
      </div>

      {tools.length > 0 && (
        <div className="mcp-tools-accordion">
          <button
            type="button"
            className="mcp-tools-toggle"
            aria-expanded={toolsOpen}
            onClick={() => setToolsOpen((v) => !v)}
          >
            {toolsOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            <span>{toolsOpen ? "Hide cached tools" : `Inspect ${tools.length} cached ${tools.length === 1 ? "tool" : "tools"}`}</span>
          </button>

          {toolsOpen && (
            <div className="mcp-tools-list">
              {tools.map((tool) => {
                const schemaExpanded = expandedTool === tool.name;
                return (
                  <div className="mcp-tool-item" key={tool.name}>
                    <div className="mcp-tool-head">
                      <div className="mcp-tool-info">
                        <code>{tool.name}</code>
                        {tool.description && <small>{tool.description}</small>}
                      </div>
                      <button
                        type="button"
                        className="mcp-schema-btn"
                        aria-expanded={schemaExpanded}
                        onClick={() =>
                          setExpandedTool(schemaExpanded ? null : tool.name)
                        }
                      >
                        <Code2 size={12} aria-hidden="true" />
                        <span>{schemaExpanded ? "Hide schema" : "Schema"}</span>
                      </button>
                    </div>
                    {schemaExpanded && (
                      <pre className="mcp-schema-pre">
                        {JSON.stringify(tool.input_schema ?? {}, null, 2)}
                      </pre>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </article>
  );
}

export default function McpServersDialog({
  open,
  onClose,
  mcpForm,
  setMcpForm,
  mcpSaving,
  onCreate,
  mcpServers,
  onRefresh,
  onDelete,
}) {
  const dialogRef = useRef(null);
  useFocusTrap(dialogRef, open);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="dialog-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        className="dialog-card mcp-dialog-v2"
        role="dialog"
        aria-modal="true"
        aria-label="Manage MCP servers"
      >
        <div className="dialog-heading">
          <div className="dialog-title-with-icon">
            <span className="flow-node-tile tone-integration" aria-hidden="true">
              <PlugZap size={17} />
            </span>
            <div>
              <span className="panel-kicker">INTEGRATIONS</span>
              <h2>MCP servers</h2>
            </div>
          </div>
          <IconButton size="sm" variant="ghost" onClick={onClose} aria-label="Close">
            <X size={16} />
          </IconButton>
        </div>

        <form className="mcp-connect-form" onSubmit={onCreate}>
          <div className="dialog-form-grid">
            <label className="field">
              <span>Server name</span>
              <Input
                required
                placeholder="Order Risk MCP"
                value={mcpForm.name}
                onChange={(event) =>
                  setMcpForm((form) => ({ ...form, name: event.target.value }))
                }
              />
            </label>
            <label className="field">
              <span>Transport</span>
              <Select
                value={mcpForm.transport}
                onChange={(event) =>
                  setMcpForm((form) => ({ ...form, transport: event.target.value }))
                }
              >
                <option value="streamable_http">Streamable HTTP</option>
                <option value="sse">Server-Sent Events (SSE)</option>
              </Select>
            </label>
          </div>
          <label className="field">
            <span>Server URL</span>
            <Input
              required
              mono
              placeholder="https://mcp.example.com/mcp"
              value={mcpForm.url}
              onChange={(event) =>
                setMcpForm((form) => ({ ...form, url: event.target.value }))
              }
            />
          </label>
          <label className="field">
            <span>Bearer token (optional)</span>
            <Input
              type="password"
              placeholder="Encrypted with Fernet before storage"
              value={mcpForm.bearer_token}
              onChange={(event) =>
                setMcpForm((form) => ({ ...form, bearer_token: event.target.value }))
              }
            />
          </label>
          <div className="dialog-actions">
            <Button variant="primary" type="submit" loading={mcpSaving}>
              {mcpSaving ? "Connecting…" : "Connect and fetch tools"}
            </Button>
          </div>
        </form>

        <div className="divider-label">
          <span>Connected servers ({mcpServers.length})</span>
        </div>

        <div className="mcp-cards-list">
          {mcpServers.length === 0 ? (
            <div className="mcp-empty">
              <Server size={18} aria-hidden="true" />
              <span>No MCP servers connected yet. Add one above to cache its tools.</span>
            </div>
          ) : (
            mcpServers.map((server) => (
              <McpServerCard
                key={server.id}
                server={server}
                onRefresh={onRefresh}
                onDelete={onDelete}
              />
            ))
          )}
        </div>
      </div>
    </div>
  );
}
