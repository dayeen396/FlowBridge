import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowUpRight,
  Clock3,
  Download,
  ExternalLink,
  Layers,
  LayoutGrid,
  List,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Workflow as WorkflowIcon,
  X,
} from "lucide-react";
import { apiRequest, getErrorMessage } from "../api";
import {
  Badge,
  Button,
  ConfirmDialog,
  IconButton,
  Input,
  Select,
  Skeleton,
  StatusPill,
  Tooltip,
  useToast,
} from "../ui";
import { AppTopbar } from "./AppTopbar";

export function formatRelativeTime(value) {
  if (!value) return "Just created";
  const date = new Date(value);
  const diffMs = Date.now() - date.getTime();
  if (Number.isNaN(diffMs)) return "Recently";
  const diffSec = Math.floor(diffMs / 1000);
  if (diffSec < 60) return "Just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDays = Math.floor(diffHr / 24);
  if (diffDays < 30) return `${diffDays}d ago`;
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

function EmptyWorkflowsIllustration() {
  return (
    <svg width="160" height="96" viewBox="0 0 160 96" fill="none" aria-hidden="true" className="home-empty-svg">
      <rect x="6" y="30" width="40" height="36" rx="10" fill="var(--color-raised)" stroke="var(--cat-trigger)" strokeWidth="1.5" />
      <circle cx="26" cy="48" r="7" fill="var(--cat-trigger-soft)" />
      <circle cx="26" cy="48" r="3" fill="var(--cat-trigger)" />

      <path d="M46 48 H64" stroke="var(--color-border-strong)" strokeWidth="2" strokeDasharray="4 4" />

      <rect x="64" y="24" width="44" height="48" rx="11" fill="var(--color-raised)" stroke="var(--color-accent)" strokeWidth="1.5" />
      <rect x="74" y="38" width="24" height="5" rx="2.5" fill="var(--color-accent-soft)" />
      <rect x="74" y="48" width="16" height="5" rx="2.5" fill="var(--color-border-strong)" />

      <path d="M108 42 C118 42 118 28 126 28" stroke="var(--color-border-strong)" strokeWidth="1.8" />
      <path d="M108 54 C118 54 118 68 126 68" stroke="var(--color-border-strong)" strokeWidth="1.8" />

      <rect x="126" y="14" width="28" height="28" rx="8" fill="var(--color-raised)" stroke="var(--cat-action)" strokeWidth="1.5" />
      <rect x="126" y="54" width="28" height="28" rx="8" fill="var(--color-raised)" stroke="var(--cat-logic)" strokeWidth="1.5" />
    </svg>
  );
}

function WorkflowCardItem({ workflow, viewMode, exportingId, onOpen, onExport, onDelete }) {
  const nodeCount = workflow.definition?.nodes?.length ?? workflow.node_count ?? null;
  const isActive = workflow.is_active !== false;

  return (
    <article
      className={`wf-card wf-card--${viewMode}`}
      onClick={onOpen}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onOpen();
        }
      }}
      role="button"
      tabIndex={0}
    >
      <div className="wf-card-head">
        <span className="wf-card-icon" aria-hidden="true">
          <WorkflowIcon size={17} />
        </span>
        <div className="wf-card-title-wrap">
          <h3>{workflow.name}</h3>
          <p>{workflow.description || "Ready for triggers, logic, and connected steps."}</p>
        </div>
        <StatusPill status={isActive ? "active" : "inactive"} />
      </div>

      <div className="wf-card-meta">
        {nodeCount != null && (
          <span className="wf-meta-item">
            <Layers size={13} aria-hidden="true" />
            {nodeCount} {nodeCount === 1 ? "node" : "nodes"}
          </span>
        )}
        <span className="wf-meta-item">
          <Clock3 size={13} aria-hidden="true" />
          {formatRelativeTime(workflow.updated_at)}
        </span>
        <span className="wf-meta-version">v{workflow.version}</span>
      </div>

      <div
        className="wf-card-actions"
        onClick={(event) => event.stopPropagation()}
        onKeyDown={(event) => event.stopPropagation()}
      >
        <Tooltip label="Open editor">
          <IconButton
            size="sm"
            variant="ghost"
            aria-label={`Open ${workflow.name}`}
            onClick={onOpen}
          >
            <ExternalLink size={14} />
          </IconButton>
        </Tooltip>
        <Tooltip label="Export JSON">
          <IconButton
            size="sm"
            variant="ghost"
            aria-label={`Export ${workflow.name}`}
            disabled={exportingId === workflow.id}
            onClick={onExport}
          >
            <Download size={14} />
          </IconButton>
        </Tooltip>
        <Tooltip label="Delete workflow">
          <IconButton
            size="sm"
            variant="danger-ghost"
            aria-label={`Delete ${workflow.name}`}
            onClick={onDelete}
          >
            <Trash2 size={14} />
          </IconButton>
        </Tooltip>
      </div>
    </article>
  );
}

export function HomePage({ user, onCreate, onOpen, onLogout, refreshKey }) {
  const [workflows, setWorkflows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState("updated");
  const [viewMode, setViewMode] = useState("grid");
  const [guideOpen, setGuideOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [exportingId, setExportingId] = useState(null);
  const [reloadTick, setReloadTick] = useState(0);
  const toast = useToast();

  const fetchWorkflows = useCallback(async () => {
    setLoading(true);
    try {
      const result = await apiRequest("/workflows?limit=100");
      setWorkflows(result.items ?? []);
      setError("");
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest("/workflows?limit=100")
      .then((result) => {
        if (!active) return;
        setWorkflows(result.items ?? []);
        setError("");
      })
      .catch((requestError) => {
        if (!active) return;
        setError(getErrorMessage(requestError));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [refreshKey, reloadTick]);

  async function confirmDeleteWorkflow() {
    if (!pendingDelete) return;
    setDeleting(true);
    try {
      await apiRequest(`/workflows/${pendingDelete.id}`, { method: "DELETE" });
      setWorkflows((current) => current.filter((entry) => entry.id !== pendingDelete.id));
      toast.success(`Deleted "${pendingDelete.name}"`);
      setPendingDelete(null);
    } catch (deleteError) {
      toast.error(getErrorMessage(deleteError));
    } finally {
      setDeleting(false);
    }
  }

  async function handleExportWorkflow(workflow) {
    setExportingId(workflow.id);
    try {
      const exported = await apiRequest(`/workflows/${workflow.id}/export`);
      const slug =
        (workflow.name || "workflow")
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, "-")
          .replace(/^-|-$/g, "") || "workflow";
      const blob = new Blob([JSON.stringify(exported, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${slug}.flowbridge.json`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      toast.success(`Exported "${workflow.name}"`);
    } catch (exportError) {
      toast.error(getErrorMessage(exportError));
    } finally {
      setExportingId(null);
    }
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? workflows.filter(
          (w) =>
            w.name.toLowerCase().includes(q) ||
            (w.description || "").toLowerCase().includes(q),
        )
      : workflows;

    return [...list].sort((a, b) => {
      if (sortBy === "name") return a.name.localeCompare(b.name);
      if (sortBy === "status") {
        const aActive = a.is_active === false ? 1 : 0;
        const bActive = b.is_active === false ? 1 : 0;
        if (aActive !== bActive) return aActive - bActive;
      }
      return new Date(b.updated_at || 0).getTime() - new Date(a.updated_at || 0).getTime();
    });
  }, [workflows, query, sortBy]);

  return (
    <div className="fb-page-shell">
      <AppTopbar
        breadcrumbs={[{ label: "Workflows" }]}
        user={user}
        onLogout={onLogout}
        onOpenGuide={() => setGuideOpen(true)}
      />

      <main className="home-container">
        <div className="home-header">
          <div>
            <div className="home-title-row">
              <h1>Workflows</h1>
              {!loading && <Badge tone="neutral">{workflows.length}</Badge>}
            </div>
            <p className="home-subtitle">
              Build, test, and monitor automated flows across webhooks, APIs, and MCP tools.
            </p>
          </div>
          <Button variant="primary" size="md" leftIcon={<Plus size={16} />} onClick={onCreate}>
            New workflow
          </Button>
        </div>

        <div className="home-toolbar">
          <div className="home-search-wrap">
            <Search size={15} className="home-search-icon" aria-hidden="true" />
            <Input
              aria-label="Search workflows"
              placeholder="Search workflows…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className="home-search-input"
            />
            {query && (
              <button
                type="button"
                className="home-search-clear"
                aria-label="Clear search"
                onClick={() => setQuery("")}
              >
                <X size={14} />
              </button>
            )}
          </div>

          <div className="home-toolbar-controls">
            <Select
              aria-label="Sort workflows"
              value={sortBy}
              onChange={(event) => setSortBy(event.target.value)}
              className="home-sort-select"
            >
              <option value="updated">Recently updated</option>
              <option value="name">Name (A–Z)</option>
              <option value="status">Active first</option>
            </Select>

            <div className="home-view-toggle" role="group" aria-label="View layout">
              <button
                type="button"
                className={`home-view-btn ${viewMode === "grid" ? "is-active" : ""}`}
                aria-label="Grid view"
                aria-pressed={viewMode === "grid"}
                onClick={() => setViewMode("grid")}
              >
                <LayoutGrid size={15} />
              </button>
              <button
                type="button"
                className={`home-view-btn ${viewMode === "list" ? "is-active" : ""}`}
                aria-label="List view"
                aria-pressed={viewMode === "list"}
                onClick={() => setViewMode("list")}
              >
                <List size={15} />
              </button>
            </div>
          </div>
        </div>

        {error && !loading ? (
          <div className="home-error-state" role="alert">
            <AlertCircle size={22} aria-hidden="true" />
            <div>
              <h2>Could not load workflows</h2>
              <p>{error}</p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<RefreshCw size={14} />}
              onClick={() => {
                setReloadTick((v) => v + 1);
                fetchWorkflows();
              }}
            >
              Retry
            </Button>
          </div>
        ) : loading ? (
          <div className={`wf-collection wf-collection--${viewMode}`} aria-label="Loading workflows">
            {Array.from({ length: 6 }).map((_, idx) => (
              <div className="wf-skeleton-card" key={idx}>
                <div className="wf-skeleton-top">
                  <Skeleton width={36} height={36} radius={10} />
                  <div style={{ flex: 1 }}>
                    <Skeleton width="62%" height={15} />
                    <Skeleton width="88%" height={12} className="wf-sk-gap" />
                  </div>
                </div>
                <Skeleton width="45%" height={12} />
              </div>
            ))}
          </div>
        ) : filtered.length > 0 ? (
          <div className={`wf-collection wf-collection--${viewMode}`}>
            {filtered.map((workflow) => (
              <WorkflowCardItem
                key={workflow.id}
                workflow={workflow}
                viewMode={viewMode}
                exportingId={exportingId}
                onOpen={() => onOpen(workflow.id)}
                onExport={() => handleExportWorkflow(workflow)}
                onDelete={() => setPendingDelete(workflow)}
              />
            ))}
          </div>
        ) : workflows.length > 0 ? (
          <div className="home-empty-state">
            <h3>No workflows match &ldquo;{query}&rdquo;</h3>
            <p>Try a different keyword or clear your search filter.</p>
            <Button variant="secondary" size="sm" onClick={() => setQuery("")}>
              Clear search
            </Button>
          </div>
        ) : (
          <div className="home-empty-state">
            <EmptyWorkflowsIllustration />
            <h3>Create your first workflow</h3>
            <p>
              Start with a manual or webhook trigger, connect HTTP, logic, or MCP steps, and run it in seconds.
            </p>
            <div className="home-empty-actions">
              <Button variant="primary" leftIcon={<Plus size={16} />} onClick={onCreate}>
                New workflow
              </Button>
              <Button
                variant="ghost"
                rightIcon={<ArrowUpRight size={14} />}
                onClick={() => setGuideOpen(true)}
              >
                Quick-start guide
              </Button>
            </div>
          </div>
        )}
      </main>

      {guideOpen && (
        <div
          className="dialog-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setGuideOpen(false);
          }}
        >
          <div className="dialog-card mcp-dialog" role="dialog" aria-modal="true" aria-label="Quick-start guide">
            <div className="dialog-heading">
              <div>
                <span className="panel-kicker">QUICK START</span>
                <h2>Build your first workflow</h2>
              </div>
              <IconButton onClick={() => setGuideOpen(false)} aria-label="Close">
                <X size={17} />
              </IconButton>
            </div>
            <ol className="guide-steps">
              <li><strong>Pick a trigger:</strong> Start with <em>Manual Trigger</em> (with sample JSON) or <em>Webhook</em> (copy the generated URL after saving).</li>
              <li><strong>Connect steps:</strong> Add <em>Data Processing</em>, <em>Condition</em> (<code>true</code> / <code>false</code> handles), <em>HTTP Request</em>, <em>Send Email</em>, or <em>MCP Tool</em> nodes.</li>
              <li><strong>Pass data with expressions:</strong> Use <code>{"{{ item.field }}"}</code>, <code>{"{{ trigger.body }}"}</code>, or <code>{"{{ execution.id }}"}</code> in parameters.</li>
              <li><strong>Save &amp; run:</strong> Click <em>Run workflow</em> or trigger the webhook, then inspect each node&rsquo;s input, output, attempts, and errors.</li>
            </ol>
            <div className="dialog-actions">
              <Button variant="primary" onClick={() => setGuideOpen(false)}>Got it</Button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(pendingDelete)}
        title="Delete workflow"
        description={pendingDelete ? `Delete "${pendingDelete.name}" and its execution history?` : ""}
        confirmLabel="Delete workflow"
        tone="danger"
        loading={deleting}
        onConfirm={confirmDeleteWorkflow}
        onCancel={() => setPendingDelete(null)}
      />
    </div>
  );
}
