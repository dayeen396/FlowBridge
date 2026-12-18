import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  Ban,
  Braces,
  CheckCircle2,
  CircleDashed,
  Clock3,
  GitBranch,
  Globe2,
  LoaderCircle,
  Mail,
  Play,
  PlugZap,
  Radio,
  SkipForward,
  Timer,
  XCircle,
  Zap,
} from "lucide-react";
import { apiRequest, getErrorMessage } from "./api";
import { AppTopbar } from "./components/AppTopbar";
import { Badge, Button, Spinner, StatusPill } from "./ui";

const NODE_ICONS = {
  manual_trigger: Play,
  webhook: Radio,
  http_request: Globe2,
  data_processing: Braces,
  condition: GitBranch,
  send_email: Mail,
  mcp_tool: PlugZap,
};

const TERMINAL = new Set(["success", "failed", "cancelled"]);

export function StatusIcon({ status, size = 15 }) {
  if (status === "success") return <CheckCircle2 size={size} aria-hidden="true" />;
  if (status === "failed") return <XCircle size={size} aria-hidden="true" />;
  if (status === "cancelled") return <Ban size={size} aria-hidden="true" />;
  if (status === "skipped") return <SkipForward size={size} aria-hidden="true" />;
  if (status === "running") return <LoaderCircle className="spin" size={size} aria-hidden="true" />;
  return <CircleDashed size={size} aria-hidden="true" />;
}

export function formatTime(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

export function formatDuration(value) {
  if (value == null) return "—";
  return value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`;
}

function computeTotalDurationMs(execution) {
  if (!execution) return null;
  const start = execution.started_at ?? execution.queued_at;
  if (!start) return null;
  if (!execution.finished_at) return null;
  const diff = new Date(execution.finished_at).getTime() - new Date(start).getTime();
  return Number.isFinite(diff) && diff >= 0 ? diff : null;
}

export default function RunPage({ executionId, user, onLogout, onBack, onOpenWorkflow }) {
  const [execution, setExecution] = useState(null);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState(null);
  const [cancelling, setCancelling] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState(null);

  async function cancelRun() {
    setCancelling(true);
    try {
      const updated = await apiRequest(`/executions/${executionId}/cancel`, { method: "POST" });
      setExecution((current) => (current ? { ...current, ...updated } : updated));
      setError("");
      setLastUpdated(new Date());
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setCancelling(false);
    }
  }

  useEffect(() => {
    let active = true;
    let timer;
    async function poll() {
      try {
        const current = await apiRequest(`/executions/${executionId}`);
        if (!active) return;
        setExecution(current);
        setError("");
        setLastUpdated(new Date());
        if (!TERMINAL.has(current.status)) timer = window.setTimeout(poll, 2000);
      } catch (requestError) {
        if (!active) return;
        setError(getErrorMessage(requestError));
        timer = window.setTimeout(poll, 2000);
      }
    }
    poll();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [executionId]);

  const groupedRuns = useMemo(() => {
    const groups = new Map();
    for (const run of execution?.node_runs ?? []) {
      if (!groups.has(run.node_id)) groups.set(run.node_id, []);
      groups.get(run.node_id).push(run);
    }
    return [...groups.entries()].map(([nodeId, attempts]) => {
      const latest = attempts[attempts.length - 1];
      const totalDurationMs = attempts.reduce((sum, a) => sum + (a.duration_ms ?? 0), 0);
      const hasDuration = attempts.some((a) => a.duration_ms != null);
      return {
        nodeId,
        attempts,
        run: attempts[0],
        latest,
        totalDurationMs: hasDuration ? totalDurationMs : null,
      };
    });
  }, [execution?.node_runs]);

  const effectiveSelectedId = useMemo(() => {
    if (selectedNodeId && groupedRuns.some((g) => g.nodeId === selectedNodeId)) {
      return selectedNodeId;
    }
    const failed = groupedRuns.find((g) => g.latest.status === "failed");
    return failed?.nodeId ?? groupedRuns[0]?.nodeId ?? null;
  }, [groupedRuns, selectedNodeId]);

  const selectedGroup = groupedRuns.find((g) => g.nodeId === effectiveSelectedId) ?? null;
  const isLive = Boolean(execution && !TERMINAL.has(execution.status));
  const totalDurationMs = computeTotalDurationMs(execution);

  return (
    <div className="run-page-v2">
      <AppTopbar
        breadcrumbs={[
          { label: "Workflows", onClick: onBack },
          { label: `Run ${executionId.slice(0, 8)}` },
        ]}
        user={user}
        onLogout={onLogout}
        onNavigateHome={onBack}
        actions={
          isLive ? (
            <Button
              variant="danger-ghost"
              size="sm"
              loading={cancelling}
              leftIcon={<Ban size={14} />}
              onClick={cancelRun}
            >
              {cancelling ? "Cancelling…" : "Cancel run"}
            </Button>
          ) : null
        }
      />

      <main className="run-v2-main">
        <section className="run-v2-header">
          <div className="run-v2-header-left">
            <button
              type="button"
              className="run-back-link"
              onClick={() => onOpenWorkflow(execution?.workflow_id)}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              <span>Back to workflow</span>
            </button>
            <div className="run-v2-title-row">
              <h1>Execution details</h1>
              {execution && <StatusPill status={execution.status} />}
              {isLive && (
                <span className="run-polling-badge" aria-live="polite">
                  <span className="run-polling-dot" aria-hidden="true" />
                  Live polling
                </span>
              )}
            </div>
            <p className="run-v2-id">{executionId}</p>
          </div>

          {execution && (
            <div className="run-v2-stats">
              <div className="run-stat-chip">
                <Timer size={14} aria-hidden="true" />
                <div>
                  <small>Duration</small>
                  <strong>{totalDurationMs != null ? formatDuration(totalDurationMs) : isLive ? "Running…" : "—"}</strong>
                </div>
              </div>
              <div className="run-stat-chip">
                <Zap size={14} aria-hidden="true" />
                <div>
                  <small>Trigger</small>
                  <strong>{execution.trigger_type || "manual"}</strong>
                </div>
              </div>
              <div className="run-stat-chip">
                <Clock3 size={14} aria-hidden="true" />
                <div>
                  <small>Started</small>
                  <strong>{formatTime(execution.started_at ?? execution.queued_at)}</strong>
                </div>
              </div>
            </div>
          )}
        </section>

        {error && (
          <div className="run-v2-banner is-error" role="alert">
            <AlertCircle size={16} aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {execution?.error && (
          <div className="run-v2-banner is-error" role="alert">
            <AlertCircle size={17} aria-hidden="true" />
            <div>
              <strong>{execution.error.code}</strong>
              <p>{execution.error.message}</p>
            </div>
          </div>
        )}

        {!execution && !error ? (
          <div className="run-v2-center">
            <Spinner size={20} label="Loading execution…" />
          </div>
        ) : execution && groupedRuns.length === 0 ? (
          <div className="run-v2-empty">
            <StatusIcon status={execution.status} size={22} />
            <strong>
              {TERMINAL.has(execution.status)
                ? "No node results were recorded"
                : "Waiting for the worker"}
            </strong>
            <p>
              {TERMINAL.has(execution.status)
                ? "The execution finished without node-level output."
                : "This page updates automatically every 2 seconds as steps run."}
            </p>
          </div>
        ) : (
          <section className="run-v2-columns">
            <div className="run-timeline-col">
              <div className="run-col-header">
                <h2>Node timeline</h2>
                <Badge tone="neutral">{groupedRuns.length} nodes</Badge>
              </div>
              <div className="run-timeline-list" role="listbox" aria-label="Node runs">
                {groupedRuns.map(({ nodeId, run, latest, attempts, totalDurationMs: nodeDur }) => {
                  const Icon = NODE_ICONS[run.node_type] ?? Braces;
                  const active = nodeId === effectiveSelectedId;
                  return (
                    <button
                      key={nodeId}
                      type="button"
                      role="option"
                      aria-selected={active}
                      className={`run-tl-item status-${latest.status} ${active ? "is-selected" : ""}`}
                      onClick={() => setSelectedNodeId(nodeId)}
                    >
                      <span className={`run-tl-icon status-${latest.status}`} aria-hidden="true">
                        <StatusIcon status={latest.status} size={14} />
                      </span>
                      <div className="run-tl-body">
                        <div className="run-tl-top">
                          <strong>{run.node_name}</strong>
                          <span className="run-tl-dur">{formatDuration(nodeDur)}</span>
                        </div>
                        <div className="run-tl-sub">
                          <Icon size={12} aria-hidden="true" />
                          <span>{run.node_type.replaceAll("_", " ")}</span>
                          <StatusPill status={latest.status} />
                          {attempts.length > 1 && (
                            <Badge tone="warning">{attempts.length} attempts</Badge>
                          )}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
              {lastUpdated && (
                <div className="run-tl-footer">
                  {isLive ? "Refreshing every 2 seconds" : `Last updated ${formatTime(lastUpdated)}`}
                </div>
              )}
            </div>

            <div className="run-detail-col">
              {selectedGroup ? (
                <div className="run-detail-card">
                  <div className="run-detail-header">
                    <div>
                      <span className="panel-kicker">
                        {selectedGroup.run.node_type.replaceAll("_", " ")}
                      </span>
                      <h2>{selectedGroup.run.node_name}</h2>
                    </div>
                    <StatusPill status={selectedGroup.latest.status} />
                  </div>

                  {selectedGroup.latest.status === "skipped" && (
                    <p className="skipped-note">No active input reached this node.</p>
                  )}

                  {selectedGroup.attempts.map((attempt) => (
                    <section className="run-attempt-section" key={attempt.id}>
                      <div className="run-attempt-head">
                        <strong>Attempt {attempt.attempt}</strong>
                        <span>{formatDuration(attempt.duration_ms)}</span>
                      </div>

                      {attempt.error && (
                        <div className="node-error">
                          <AlertCircle size={15} aria-hidden="true" />
                          <div>
                            <strong>{attempt.error.code}</strong>
                            <p>{attempt.error.message}</p>
                          </div>
                        </div>
                      )}

                      {attempt.input && Object.keys(attempt.input).length > 0 && (
                        <div className="node-output">
                          <div className="output-label">
                            <span>INPUT</span>
                          </div>
                          <pre>{JSON.stringify(attempt.input, null, 2)}</pre>
                        </div>
                      )}

                      {attempt.output && Object.keys(attempt.output).length > 0 && (
                        <div className="node-output">
                          <div className="output-label">
                            <span>OUTPUT</span>
                            <span>{Object.keys(attempt.output).join(", ")}</span>
                          </div>
                          <pre>{JSON.stringify(attempt.output, null, 2)}</pre>
                        </div>
                      )}
                    </section>
                  ))}
                </div>
              ) : null}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
