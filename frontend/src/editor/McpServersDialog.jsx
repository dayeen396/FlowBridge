import { X } from "lucide-react";
import { formatLastRefreshed } from "./workflowHelpers";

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
  if (!open) return null;
  return (
    <div
      className="dialog-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="dialog-card mcp-dialog" role="dialog" aria-modal="true" aria-label="Manage MCP servers">
        <div className="dialog-heading">
          <div>
            <span className="panel-kicker">INTEGRATIONS</span>
            <h2>MCP servers</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close"><X size={17} /></button>
        </div>
        <form onSubmit={onCreate}>
          {[
            ["name", "Server name"],
            ["url", "Server URL"],
            ["bearer_token", "Bearer token (optional)"],
          ].map(([key, label]) => (
            <label className="field" key={key}>
              <span>{label}</span>
              <input
                required={key !== "bearer_token"}
                type={key === "bearer_token" ? "password" : "text"}
                placeholder={key === "url" ? "https://mcp.example.com/mcp" : ""}
                value={mcpForm[key]}
                onChange={(event) => setMcpForm((form) => ({ ...form, [key]: event.target.value }))}
              />
            </label>
          ))}
          <label className="field">
            <span>Transport</span>
            <select value={mcpForm.transport} onChange={(event) => setMcpForm((form) => ({ ...form, transport: event.target.value }))}>
              <option value="streamable_http">Streamable HTTP</option>
              <option value="sse">Server-Sent Events (SSE)</option>
            </select>
          </label>
          <div className="dialog-actions">
            <button className="button primary" type="submit" disabled={mcpSaving}>
              {mcpSaving ? "Connecting…" : "Connect and fetch tools"}
            </button>
          </div>
        </form>
        <div className="divider-label"><span>Connected servers</span></div>
        <div className="mcp-server-list">
          {mcpServers.length === 0 ? (
            <p className="muted-copy">No MCP servers connected yet.</p>
          ) : (
            mcpServers.map((server) => (
              <div className="mcp-server-row" key={server.id}>
                <div>
                  <strong>{server.name}</strong>
                  <small>{server.transport} · {server.tools_cache.length} tools · {formatLastRefreshed(server.tools_refreshed_at)}</small>
                  <div className="mcp-tool-names">{server.tools_cache.map((tool) => tool.name).join(", ")}</div>
                </div>
                <button className="button secondary compact" type="button" onClick={() => onRefresh(server.id)}>Refresh</button>
                <button className="danger-quiet" type="button" onClick={() => onDelete(server.id)}>Delete</button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
