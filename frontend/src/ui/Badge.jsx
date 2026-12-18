export function Badge({ tone = "neutral", className = "", children, ...rest }) {
  return (
    <span className={`ui-badge ui-badge--${tone} ${className}`.trim()} {...rest}>
      {children}
    </span>
  );
}

const STATUS_MAP = {
  active: { tone: "success", label: "Active", dot: true },
  inactive: { tone: "neutral", label: "Inactive", dot: true },
  paused: { tone: "neutral", label: "Paused", dot: true },
  queued: { tone: "info", label: "queued", dot: true, pulse: true },
  running: { tone: "accent", label: "running", dot: true, pulse: true },
  success: { tone: "success", label: "success", dot: true },
  failed: { tone: "danger", label: "failed", dot: true },
  skipped: { tone: "neutral", label: "skipped", dot: true },
  cancelled: { tone: "warning", label: "cancelled", dot: true },
};

export function StatusPill({ status, label, className = "", children, ...rest }) {
  const cfg = STATUS_MAP[status] ?? { tone: "neutral", label: status, dot: true };
  return (
    <Badge tone={cfg.tone} className={className} {...rest}>
      {cfg.dot && <span className={`ui-status-dot ${cfg.pulse ? "ui-status-dot--pulse" : ""}`} aria-hidden="true" />}
      {children ?? label ?? cfg.label}
    </Badge>
  );
}
