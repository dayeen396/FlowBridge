import { memo } from "react";
import { Handle, Position } from "@xyflow/react";
import {
  AlertCircle,
  Braces,
  CheckCircle2,
  GitBranch,
  Globe2,
  LoaderCircle,
  Mail,
  Play,
  PlugZap,
  Radio,
  Server,
  SkipForward,
  XCircle,
} from "lucide-react";

const ICONS = {
  manual_trigger: Play,
  webhook: Radio,
  http_request: Globe2,
  data_processing: Braces,
  condition: GitBranch,
  send_email: Mail,
  mcp_tool: PlugZap,
};

export function getCategoryTone(category, nodeType) {
  if (category === "trigger") return "trigger";
  if (category === "data" || nodeType === "data_processing") return "data";
  if (category === "logic") return "logic";
  if (category === "integration") return "integration";
  return "action";
}

function buildSubtitle(data) {
  const params = data.params ?? {};
  switch (data.nodeType) {
    case "http_request": {
      const method = (params.method || "GET").toUpperCase();
      const url = params.url ? params.url.replace(/^https?:\/\//, "") : "Set request URL";
      return `${method} ${url}`;
    }
    case "condition": {
      const left = params.left !== undefined && params.left !== "" ? String(params.left) : "value";
      const op = params.operator ?? "equals";
      const right = params.right !== undefined && params.right !== null && params.right !== "" ? ` ${params.right}` : "";
      return `${left} ${op}${right}`;
    }
    case "data_processing": {
      const op = params.operation ?? "set";
      if (op === "parse_json") return `parse_json · ${params.source_key || "key"}`;
      if (op === "pick") return `pick · ${(params.keys?.length ?? 0)} keys`;
      return `${op} · ${Object.keys(params.fields ?? {}).length} fields`;
    }
    case "send_email":
      return params.to ? `To ${params.to}` : "Configure recipient";
    case "mcp_tool":
      return params.tool_name ? `tool: ${params.tool_name}` : "Choose an MCP tool";
    case "webhook":
      return `${(params.http_method || "POST").toUpperCase()} webhook trigger`;
    case "manual_trigger":
      return "Run manually on demand";
    default:
      return data.spec?.description ?? "Configure node";
  }
}

function RunStatusBadge({ status }) {
  if (!status) return null;
  if (status === "running") {
    return (
      <span className="flow-node-run-badge is-running" title="Running">
        <LoaderCircle size={12} className="spin" />
      </span>
    );
  }
  if (status === "success") {
    return (
      <span className="flow-node-run-badge is-success" title="Succeeded">
        <CheckCircle2 size={12} />
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="flow-node-run-badge is-failed" title="Failed">
        <XCircle size={12} />
      </span>
    );
  }
  if (status === "skipped") {
    return (
      <span className="flow-node-run-badge is-skipped" title="Skipped">
        <SkipForward size={12} />
      </span>
    );
  }
  return null;
}

function WorkflowNode({ data, selected }) {
  const Icon = ICONS[data.nodeType] ?? Braces;
  const tone = getCategoryTone(data.category, data.nodeType);
  const subtitle = buildSubtitle(data);
  const outputs = data.spec?.outputs ?? ["main"];
  const isCondition = outputs.length > 1;
  const runStatus = data.runStatus;
  const mcpServerName = data.mcpServerName;

  return (
    <article
      className={[
        "flow-node-card",
        `tone-${tone}`,
        isCondition ? "has-branches" : "",
        selected ? "is-selected" : "",
        data.validationError ? "has-error" : "",
        runStatus ? `run-${runStatus}` : "",
        data.justDropped ? "is-dropping" : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <div className="flow-node-accent" aria-hidden="true" />

      {data.category !== "trigger" && (
        <Handle
          className="flow-port flow-port--in"
          type="target"
          position={Position.Left}
          id="main"
        />
      )}

      <div className="flow-node-header">
        <span className={`flow-node-tile tone-${tone}`} aria-hidden="true">
          <Icon size={16} strokeWidth={2.1} />
        </span>
        <div className="flow-node-heading">
          <div className="flow-node-title" title={data.name || "Untitled node"}>
            {data.name || "Untitled node"}
          </div>
          <div className="flow-node-subtitle" title={subtitle}>
            {subtitle}
          </div>
        </div>
        <RunStatusBadge status={runStatus} />
      </div>

      {(data.category === "trigger" || data.nodeType === "mcp_tool" || data.validationError) && (
        <div className="flow-node-badges">
          {data.category === "trigger" && <span className="flow-chip flow-chip--trigger">Trigger</span>}
          {data.nodeType === "mcp_tool" && (
            <span className="flow-chip flow-chip--mcp" title={mcpServerName || "MCP server"}>
              <Server size={10} aria-hidden="true" />
              <span>{mcpServerName || "MCP"}</span>
            </span>
          )}
          {data.validationError && (
            <span className="flow-chip flow-chip--error" title={data.validationError}>
              <AlertCircle size={11} aria-hidden="true" />
              <span>{data.validationError}</span>
            </span>
          )}
        </div>
      )}

      {isCondition ? (
        <div className="flow-branch-ports">
          {outputs.map((output, index) => {
            const topPercent = index === 0 ? 38 : 74;
            return (
              <div key={output}>
                <span
                  className={`flow-branch-tag flow-branch-tag--${output}`}
                  style={{ top: `${topPercent}%` }}
                >
                  {output}
                </span>
                <Handle
                  className={`flow-port flow-port--out flow-port--${output}`}
                  type="source"
                  position={Position.Right}
                  id={output}
                  style={{ top: `${topPercent}%` }}
                />
              </div>
            );
          })}
        </div>
      ) : (
        <Handle
          className="flow-port flow-port--out"
          type="source"
          position={Position.Right}
          id={outputs[0] ?? "main"}
        />
      )}
    </article>
  );
}

export default memo(WorkflowNode);
