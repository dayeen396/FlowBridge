import { LoaderCircle, X } from "lucide-react";

export function CredentialDialog({
  open,
  onClose,
  credentialForm,
  setCredentialForm,
  credentialSaving,
  onSave,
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
      <form className="dialog-card" onSubmit={onSave}>
        <div className="dialog-heading">
          <div>
            <span className="panel-kicker">EMAIL DELIVERY</span>
            <h2>Add SMTP credential</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close"><X size={17} /></button>
        </div>
        {[
          ["name", "Credential name"],
          ["host", "SMTP host"],
          ["port", "Port"],
          ["username", "Username"],
          ["password", "Password"],
          ["from_address", "Default from address"],
        ].map(([key, label]) => (
          <label className="field" key={key}>
            <span>{label}</span>
            <input
              required={key !== "from_address"}
              type={key === "password" ? "password" : key === "port" ? "number" : "text"}
              value={credentialForm[key]}
              onChange={(event) => setCredentialForm((form) => ({ ...form, [key]: event.target.value }))}
            />
          </label>
        ))}
        <label className="toggle-field">
          <span>Use STARTTLS</span>
          <input
            type="checkbox"
            checked={credentialForm.starttls}
            onChange={(event) => setCredentialForm((form) => ({ ...form, starttls: event.target.checked }))}
          />
        </label>
        <p className="muted-copy">Secrets are encrypted before they are stored and are never shown again.</p>
        <div className="dialog-actions">
          <button className="button secondary" type="button" onClick={onClose}>Cancel</button>
          <button className="button primary" type="submit" disabled={credentialSaving}>
            {credentialSaving ? "Saving…" : "Save credential"}
          </button>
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
  if (!open) return null;
  return (
    <div
      className="dialog-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="dialog-card mcp-dialog" role="dialog" aria-modal="true" aria-label="Workflow execution history">
        <div className="dialog-heading">
          <div>
            <span className="panel-kicker">EXECUTIONS</span>
            <h2>Run history</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close"><X size={17} /></button>
        </div>
        {historyLoading ? (
          <p className="muted-copy"><LoaderCircle className="spin" size={15} /> Loading runs…</p>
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
                <span className={`run-status ${item.status}`}>{item.status}</span>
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
