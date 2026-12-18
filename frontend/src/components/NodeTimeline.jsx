import {
  Ban,
  Braces,
  CheckCircle2,
  CircleDashed,
  GitBranch,
  Globe2,
  LoaderCircle,
  Mail,
  Play,
  PlugZap,
  Radio,
  RotateCw,
  SkipForward,
  XCircle,
} from "lucide-react";
import { Badge, StatusPill } from "../ui";

const NODE_ICONS = {
  manual_trigger: Play,
  webhook: Radio,
  http_request: Globe2,
  data_processing: Braces,
  condition: GitBranch,
  send_email: Mail,
  mcp_tool: PlugZap,
};

export function TimelineStatusIcon({ status, size = 15 }) {
  if (status === "success") return <CheckCircle2 size={size} aria-hidden="true" />;
  if (status === "failed") return <XCircle size={size} aria-hidden="true" />;
  if (status === "cancelled") return <Ban size={size} aria-hidden="true" />;
  if (status === "skipped") return <SkipForward size={size} aria-hidden="true" />;
  if (status === "running") return <LoaderCircle className="spin" size={size} aria-hidden="true" />;
  return <CircleDashed size={size} aria-hidden="true" />;
}

function formatDuration(value) {
  if (value == null) return "—";
  return value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`;
}

export function NodeTimeline({ groupedRuns, selectedNodeId, onSelect }) {
  const maxDurationMs = Math.max(
    1,
    ...groupedRuns.map((entry) => entry.totalDurationMs ?? 0),
  );

  return (
    <div className="run-timeline-list" role="listbox" aria-label="Node runs">
      {groupedRuns.map(({ nodeId, run, latest, attempts, totalDurationMs }, index) => {
        const TypeIcon = NODE_ICONS[run.node_type] ?? Braces;
        const active = nodeId === selectedNodeId;
        const isLast = index === groupedRuns.length - 1;
        const pct =
          totalDurationMs != null && maxDurationMs > 0
            ? Math.max(4, Math.min(100, Math.round((totalDurationMs / maxDurationMs) * 100)))
            : 0;
        const retryCount = Math.max(0, attempts.length - 1);
        const isPulsing = latest.status === "running" || latest.status === "queued";

        return (
          <button
            key={nodeId}
            type="button"
            role="option"
            aria-selected={active}
            className={`run-tl-item status-${latest.status} ${active ? "is-selected" : ""}`}
            onClick={() => onSelect(nodeId)}
          >
            <div className="run-tl-rail" aria-hidden="true">
              <span
                className={`run-tl-icon status-${latest.status} ${isPulsing ? "is-pulsing" : ""}`}
              >
                <TimelineStatusIcon status={latest.status} size={14} />
              </span>
              {!isLast && <span className="run-tl-spine" />}
            </div>

            <div className="run-tl-body">
              <div className="run-tl-top">
                <strong>{run.node_name}</strong>
                <span className="run-tl-dur">{formatDuration(totalDurationMs)}</span>
              </div>

              <div className="run-tl-sub">
                <span className="run-tl-type">
                  <TypeIcon size={12} aria-hidden="true" />
                  {run.node_type.replaceAll("_", " ")}
                </span>
                <StatusPill status={latest.status} />
                {retryCount > 0 && (
                  <Badge tone="warning" className="run-retry-badge">
                    <RotateCw size={10} aria-hidden="true" />
                    {retryCount} {retryCount === 1 ? "retry" : "retries"}
                  </Badge>
                )}
              </div>

              {totalDurationMs != null && (
                <div className="run-dur-track" aria-hidden="true">
                  <span
                    className={`run-dur-fill status-${latest.status}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              )}
            </div>
          </button>
        );
      })}
    </div>
  );
}
