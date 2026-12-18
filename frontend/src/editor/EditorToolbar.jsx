import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Clock3,
  Command,
  Download,
  Keyboard,
  MoreHorizontal,
  Play,
  PlugZap,
  Save,
  Upload,
} from "lucide-react";
import { UserMenu } from "../components/AppTopbar";
import { BrandMark } from "../components/BrandMark";
import { ThemeToggle } from "../components/ThemeToggle";
import { Button, IconButton, Tooltip } from "../ui";

export default function EditorToolbar({
  user,
  onLogout,
  name,
  description,
  dirty,
  record,
  saving,
  running,
  hasInvalidFields,
  importInputRef,
  onBack,
  onNameChange,
  onDescriptionChange,
  onToggleActive,
  onOpenHistory,
  onExport,
  onImportFile,
  onOpenMcpDialog,
  onOpenPalette,
  onOpenShortcuts,
  onSave,
  onRun,
}) {
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef(null);

  useEffect(() => {
    if (!moreOpen) return undefined;
    const onPointerDown = (event) => {
      if (moreRef.current && !moreRef.current.contains(event.target)) {
        setMoreOpen(false);
      }
    };
    const onKeyDown = (event) => {
      if (event.key === "Escape") setMoreOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [moreOpen]);

  return (
    <header className="ed-topbar">
      <div className="ed-topbar-left">
        <Tooltip label="Back to workflows" side="bottom">
          <IconButton
            size="sm"
            variant="ghost"
            onClick={onBack}
            aria-label="Back to workflows"
          >
            <ArrowLeft size={16} />
          </IconButton>
        </Tooltip>

        <BrandMark size={26} />

        <div className="ed-title-stack">
          <div className="ed-title-row">
            <input
              className="ed-name-input"
              aria-label="Workflow name"
              value={name}
              onChange={(event) => onNameChange(event.target.value)}
            />
            {record?.version && (
              <span className="ed-version-tag">v{record.version}</span>
            )}
          </div>
          <input
            className="ed-desc-input"
            aria-label="Workflow description"
            placeholder="Add a short description…"
            value={description}
            onChange={(event) => onDescriptionChange(event.target.value)}
          />
        </div>
      </div>

      <div className="ed-topbar-right">
        {record?.id && onToggleActive && (
          <button
            type="button"
            role="switch"
            aria-checked={Boolean(record.is_active)}
            aria-label={record.is_active ? "Deactivate workflow" : "Activate workflow"}
            className={`ed-active-switch ${record.is_active ? "is-on" : ""}`}
            onClick={onToggleActive}
          >
            <span className="ed-switch-track" aria-hidden="true">
              <span className="ed-switch-thumb" />
            </span>
            <span>{record.is_active ? "Active" : "Inactive"}</span>
          </button>
        )}

        <input
          ref={importInputRef}
          type="file"
          accept=".json,application/json"
          aria-label="Import workflow JSON"
          style={{ display: "none" }}
          onChange={onImportFile}
        />

        <div className="ed-tool-group">
          {record?.id && (
            <Tooltip label="Export workflow JSON" side="bottom">
              <Button variant="ghost" size="sm" leftIcon={<Download size={14} />} onClick={onExport}>
                Export
              </Button>
            </Tooltip>
          )}
          <Tooltip label="Import workflow JSON" side="bottom">
            <Button
              variant="ghost"
              size="sm"
              leftIcon={<Upload size={14} />}
              onClick={() => importInputRef.current?.click()}
            >
              Import
            </Button>
          </Tooltip>
          <Tooltip label="Manage MCP servers" side="bottom">
            <Button variant="ghost" size="sm" leftIcon={<PlugZap size={14} />} onClick={onOpenMcpDialog}>
              MCP servers
            </Button>
          </Tooltip>
        </div>

        <div ref={moreRef} className="fb-menu-anchor">
          <Tooltip label="More actions" side="bottom">
            <IconButton
              size="sm"
              variant="ghost"
              aria-label="More actions"
              aria-haspopup="menu"
              aria-expanded={moreOpen}
              onClick={() => setMoreOpen((v) => !v)}
            >
              <MoreHorizontal size={16} />
            </IconButton>
          </Tooltip>
          {moreOpen && (
            <div className="fb-popover-menu fb-popover-menu--wide" role="menu" aria-label="More editor actions">
              {record?.id && (
                <button
                  type="button"
                  role="menuitem"
                  className="fb-popover-item"
                  onClick={() => {
                    setMoreOpen(false);
                    onOpenHistory();
                  }}
                >
                  <Clock3 size={15} aria-hidden="true" />
                  <span>Run history</span>
                </button>
              )}
              {onOpenPalette && (
                <button
                  type="button"
                  role="menuitem"
                  className="fb-popover-item"
                  onClick={() => {
                    setMoreOpen(false);
                    onOpenPalette();
                  }}
                >
                  <Command size={15} aria-hidden="true" />
                  <span>Command palette</span>
                </button>
              )}
              {onOpenShortcuts && (
                <button
                  type="button"
                  role="menuitem"
                  className="fb-popover-item"
                  onClick={() => {
                    setMoreOpen(false);
                    onOpenShortcuts();
                  }}
                >
                  <Keyboard size={15} aria-hidden="true" />
                  <span>Keyboard shortcuts</span>
                </button>
              )}
            </div>
          )}
        </div>

        <span className="ed-topbar-sep" aria-hidden="true" />

        <Tooltip label={dirty ? "Unsaved changes" : "All changes saved"} shortcut="⌘S" side="bottom">
          <Button
            variant="secondary"
            size="sm"
            loading={saving}
            disabled={hasInvalidFields}
            leftIcon={<Save size={14} />}
            className="ed-save-btn"
            onClick={onSave}
          >
            {saving ? "Saving" : "Save"}
            {dirty && !saving && <span className="ed-dirty-dot" aria-hidden="true" />}
          </Button>
        </Tooltip>

        <Tooltip label="Run workflow" shortcut="⌘↵" side="bottom">
          <Button
            variant="primary"
            size="sm"
            loading={running}
            disabled={saving || hasInvalidFields}
            leftIcon={<Play size={13} fill="currentColor" />}
            onClick={onRun}
          >
            {running ? "Queueing…" : "Run"}
          </Button>
        </Tooltip>

        <ThemeToggle />
        <UserMenu user={user} onLogout={onLogout} />
      </div>
    </header>
  );
}
