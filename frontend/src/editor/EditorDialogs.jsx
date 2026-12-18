import { useEffect, useRef } from "react";
import { Mail, ShieldCheck, X } from "lucide-react";
import { Button, IconButton, Input, Spinner, StatusPill, useFocusTrap } from "../ui";

export function CredentialDialog({
  open,
  onClose,
  credentialForm,
  setCredentialForm,
  credentialSaving,
  onSave,
}) {
  const formRef = useRef(null);
  useFocusTrap(formRef, open);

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
      <form ref={formRef} className="dialog-card cred-dialog-v2" onSubmit={onSave}>
        <div className="dialog-heading">
          <div className="dialog-title-with-icon">
            <span className="flow-node-tile tone-action" aria-hidden="true">
              <Mail size={17} />
            </span>
            <div>
              <span className="panel-kicker">EMAIL DELIVERY</span>
              <h2>Add SMTP credential</h2>
            </div>
          </div>
          <IconButton size="sm" variant="ghost" onClick={onClose} aria-label="Close">
            <X size={16} />
          </IconButton>
        </div>

        <label className="field">
          <span>Credential name</span>
          <Input
            required
            placeholder="Ops Postmark SMTP"
            value={credentialForm.name}
            onChange={(event) => setCredentialForm((form) => ({ ...form, name: event.target.value }))}
          />
        </label>

        <div className="dialog-form-grid dialog-form-grid--host">
          <label className="field">
            <span>SMTP host</span>
            <Input
              required
              mono
              placeholder="smtp.postmarkapp.com"
              value={credentialForm.host}
              onChange={(event) => setCredentialForm((form) => ({ ...form, host: event.target.value }))}
            />
          </label>
          <label className="field">
            <span>Port</span>
            <Input
              required
              type="number"
              value={credentialForm.port}
              onChange={(event) => setCredentialForm((form) => ({ ...form, port: event.target.value }))}
            />
          </label>
        </div>

        <div className="dialog-form-grid">
          <label className="field">
            <span>Username</span>
            <Input
              required
              value={credentialForm.username}
              onChange={(event) => setCredentialForm((form) => ({ ...form, username: event.target.value }))}
            />
          </label>
          <label className="field">
            <span>Password</span>
            <Input
              required
              type="password"
              value={credentialForm.password}
              onChange={(event) => setCredentialForm((form) => ({ ...form, password: event.target.value }))}
            />
          </label>
        </div>

        <label className="field">
          <span>Default from address</span>
          <Input
            placeholder="alerts@example.com"
            value={credentialForm.from_address}
            onChange={(event) => setCredentialForm((form) => ({ ...form, from_address: event.target.value }))}
          />
        </label>

        <label className="toggle-field">
          <span>Use STARTTLS</span>
          <input
            type="checkbox"
            checked={credentialForm.starttls}
            onChange={(event) => setCredentialForm((form) => ({ ...form, starttls: event.target.checked }))}
          />
        </label>

        <div className="cred-security-note">
          <ShieldCheck size={14} aria-hidden="true" />
          <span>Secrets are encrypted before storage and are never returned by the API.</span>
        </div>

        <div className="dialog-actions">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" loading={credentialSaving}>
            {credentialSaving ? "Saving…" : "Save credential"}
          </Button>
        </div>
      </form>
    </div>
  );
}

export function HistoryDialog({
  open,
  onClose,
  historyLoading,
  historyItems,
  recordId,
  onOpenRun,
}) {
  const historyRef = useRef(null);
  useFocusTrap(historyRef, open);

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
      <div ref={historyRef} className="dialog-card mcp-dialog" role="dialog" aria-modal="true" aria-label="Workflow execution history">
        <div className="dialog-heading">
          <div>
            <span className="panel-kicker">EXECUTIONS</span>
            <h2>Run history</h2>
          </div>
          <IconButton onClick={onClose} aria-label="Close"><X size={17} /></IconButton>
        </div>
        {historyLoading ? (
          <p className="muted-copy"><Spinner size={15} label="Loading runs…" /></p>
        ) : historyItems.length === 0 ? (
          <p className="muted-copy">No executions recorded for this workflow yet.</p>
        ) : (
          <div className="history-list">
            {historyItems.map((item) => (
              <button
                key={item.id}
                type="button"
                className="history-row"
                onClick={() => {
                  onClose();
                  onOpenRun(item.id, recordId);
                }}
              >
                <StatusPill status={item.status} />
                <span className="history-meta">
                  <strong>{item.trigger_type} trigger</strong>
                  <small>{new Date(item.queued_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</small>
                </span>
                <span className="history-id">{item.id.slice(0, 8)}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
