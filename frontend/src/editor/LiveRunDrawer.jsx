import { Ban, ChevronDown, ChevronUp, ExternalLink, X } from "lucide-react";
import { TimelineStatusIcon } from "../components/NodeTimeline";
import { Button, IconButton, StatusPill } from "../ui";

const TERMINAL = new Set(["success", "failed", "cancelled"]);

export function LiveRunDrawer({
  liveRun,
  collapsed,
  cancelling,
  onToggleCollapse,
  onCancel,
  onOpenFullRun,
  onSelectNode,
  onClose,
}) {
  if (!liveRun) return null;
  const execution = liveRun.execution;
  const status = execution?.status ?? "queued";
  const isLive = !TERMINAL.has(status);

  const latestByNode = new Map();
  for (const nr of execution?.node_runs ?? []) {
    latestByNode.set(nr.node_id, nr);
  }
  const nodeRuns = [...latestByNode.values()];

  return (
    <section
      className={`live-run-drawer ${collapsed ? "is-collapsed" : ""}`}
      aria-label="Live execution drawer"
      aria-live="polite"
    >
      <div className="live-run-bar">
        <div className="live-run-left">
          <StatusPill status={status} />
          <strong className="live-run-title">
            {isLive ? "Live execution" : "Last execution"}
          </strong>
          <code className="live-run-id">{liveRun.executionId.slice(0, 8)}</code>
          <span className="live-run-count">
            {nodeRuns.length} {nodeRuns.length === 1 ? "step" : "steps"}
          </span>
        </div>

        <div className="live-run-actions">
          {isLive && (
            <Button
              variant="danger-ghost"
              size="sm"
              loading={cancelling}
              leftIcon={<Ban size={13} />}
              onClick={onCancel}
            >
              Cancel
            </Button>
          )}
          <Button
            variant="secondary"
            size="sm"
            rightIcon={<ExternalLink size={13} />}
            onClick={onOpenFullRun}
          >
            Full details
          </Button>
          <IconButton
            size="sm"
            variant="ghost"
            aria-label={collapsed ? "Expand run drawer" : "Collapse run drawer"}
            onClick={onToggleCollapse}
          >
            {collapsed ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          </IconButton>
          <IconButton
            size="sm"
            variant="ghost"
            aria-label="Close live run drawer"
            onClick={onClose}
          >
            <X size={15} />
          </IconButton>
        </div>
      </div>

      {!collapsed && (
        <div className="live-run-body">
          {execution?.error && (
            <div className="live-run-error" role="alert">
              <strong>{execution.error.code}</strong>: {execution.error.message}
            </div>
          )}

          {nodeRuns.length === 0 ? (
            <p className="live-run-waiting">
              {isLive
                ? "Queued on worker — watching for step updates every 2s…"
                : "No node results were recorded."}
            </p>
          ) : (
            <div className="live-run-chips">
              {nodeRuns.map((nr) => (
                <button
                  key={nr.node_id}
                  type="button"
                  className={`live-node-pill status-${nr.status}`}
                  onClick={() => onSelectNode(nr.node_id)}
                >
                  <TimelineStatusIcon status={nr.status} size={13} />
                  <span className="live-node-name">{nr.node_name}</span>
                  {nr.duration_ms != null && (
                    <span className="live-node-dur">{nr.duration_ms}ms</span>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
