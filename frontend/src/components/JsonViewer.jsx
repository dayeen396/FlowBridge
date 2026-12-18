import { useState } from "react";
import { AlertCircle, Check, ChevronDown, ChevronRight, Copy, Scissors } from "lucide-react";
import { Badge, IconButton } from "../ui";

function isTruncatedPayload(data) {
  if (!data || typeof data !== "object") return false;
  if (data._truncated === true || data.truncated === true) return true;
  if (typeof data.meta === "object" && (data.meta?._truncated || data.meta?.truncated)) return true;
  for (const val of Object.values(data)) {
    if (val && typeof val === "object" && (val._truncated || val.truncated || val.meta?.truncated)) {
      return true;
    }
  }
  return false;
}

function JsonNode({ name, value, depth = 0, defaultExpanded = true }) {
  const [expanded, setExpanded] = useState(defaultExpanded && depth < 6);

  if (value === null) {
    return (
      <div className="jv-line">
        {name !== undefined && <span className="jv-key">&ldquo;{name}&rdquo;: </span>}
        <span className="jv-null">null</span>
      </div>
    );
  }

  if (typeof value === "boolean") {
    return (
      <div className="jv-line">
        {name !== undefined && <span className="jv-key">&ldquo;{name}&rdquo;: </span>}
        <span className="jv-bool">{String(value)}</span>
      </div>
    );
  }

  if (typeof value === "number") {
    return (
      <div className="jv-line">
        {name !== undefined && <span className="jv-key">&ldquo;{name}&rdquo;: </span>}
        <span className="jv-num">{value}</span>
      </div>
    );
  }

  if (typeof value === "string") {
    return (
      <div className="jv-line">
        {name !== undefined && <span className="jv-key">&ldquo;{name}&rdquo;: </span>}
        <span className="jv-str">&ldquo;{value}&rdquo;</span>
      </div>
    );
  }

  const isArray = Array.isArray(value);
  const entries = isArray ? value.map((v, i) => [String(i), v]) : Object.entries(value);
  const openBracket = isArray ? "[" : "{";
  const closeBracket = isArray ? "]" : "}";

  if (entries.length === 0) {
    return (
      <div className="jv-line">
        {name !== undefined && <span className="jv-key">&ldquo;{name}&rdquo;: </span>}
        <span className="jv-punct">{openBracket}{closeBracket}</span>
      </div>
    );
  }

  return (
    <div className="jv-branch">
      <button
        type="button"
        className="jv-toggle"
        aria-expanded={expanded}
        onClick={() => setExpanded((current) => !current)}
      >
        {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
        {name !== undefined && <span className="jv-key">&ldquo;{name}&rdquo;: </span>}
        <span className="jv-punct">{openBracket}</span>
        {!expanded && (
          <span className="jv-summary">
            {entries.length} {entries.length === 1 ? "item" : "items"} {closeBracket}
          </span>
        )}
      </button>
      {expanded && (
        <div className="jv-children">
          {entries.map(([childKey, childVal]) => (
            <JsonNode
              key={childKey}
              name={isArray ? undefined : childKey}
              value={childVal}
              depth={depth + 1}
              defaultExpanded={defaultExpanded}
            />
          ))}
          <div className="jv-punct">{closeBracket}</div>
        </div>
      )}
    </div>
  );
}

export function JsonViewer({ title, subtitle, data }) {
  const [collapsed, setCollapsed] = useState(false);
  const [copied, setCopied] = useState(false);

  if (!data || (typeof data === "object" && Object.keys(data).length === 0)) {
    return null;
  }

  const truncated = isTruncatedPayload(data);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(data, null, 2));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore clipboard restrictions
    }
  }

  return (
    <div className="jv-card">
      <div className="jv-header">
        <button
          type="button"
          className="jv-header-toggle"
          aria-expanded={!collapsed}
          onClick={() => setCollapsed((v) => !v)}
        >
          {collapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
          <span className="jv-title">{title}</span>
          {subtitle && <span className="jv-subtitle">{subtitle}</span>}
        </button>

        <div className="jv-header-actions">
          {truncated && (
            <Badge tone="warning">
              <Scissors size={11} aria-hidden="true" />
              Truncated
            </Badge>
          )}
          <IconButton
            size="sm"
            variant="ghost"
            aria-label={`Copy ${title.toLowerCase()} JSON`}
            onClick={handleCopy}
          >
            {copied ? <Check size={13} /> : <Copy size={13} />}
          </IconButton>
        </div>
      </div>

      {!collapsed && (
        <div className="jv-body">
          <JsonNode value={data} defaultExpanded />
        </div>
      )}
    </div>
  );
}

export function ErrorPanel({ error }) {
  if (!error) return null;
  const hasDetails = error.details && Object.keys(error.details).length > 0;

  return (
    <div className="err-panel" role="alert">
      <div className="err-panel-head">
        <AlertCircle size={16} aria-hidden="true" />
        <strong className="err-panel-code">{error.code || "ERROR"}</strong>
        {typeof error.retryable === "boolean" && (
          <Badge tone={error.retryable ? "warning" : "danger"}>
            {error.retryable ? "Retryable" : "Non-retryable"}
          </Badge>
        )}
      </div>
      <p className="err-panel-msg">{error.message}</p>
      {hasDetails && <JsonViewer title="Error details" data={error.details} />}
    </div>
  );
}
