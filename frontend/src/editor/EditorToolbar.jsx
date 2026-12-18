import {
  ArrowLeft,
  Clock3,
  Download,
  LoaderCircle,
  Play,
  PlugZap,
  Save,
  Upload,
} from "lucide-react";
import { BrandMark } from "../components/BrandMark";
import { ThemeToggle } from "../components/ThemeToggle";
import { UserMenu } from "../components/AppTopbar";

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
  onOpenHistory,
  onExport,
  onImportFile,
  onOpenMcpDialog,
  onSave,
  onRun,
}) {
  return (
    <header className="editor-topbar">
      <div className="editor-brand">
        <button className="icon-button back-button" onClick={onBack} aria-label="Back to workflows"><ArrowLeft size={18} /></button>
        <BrandMark size={26} />
        <span className="brand-word">flow<span>bridge</span></span>
        <span className="crumb-separator">/</span>
        <span className="crumb-current">Editor</span>
      </div>
      <div className="editor-title">
        <input aria-label="Workflow name" value={name} onChange={(event) => onNameChange(event.target.value)} />
        <input
          className="editor-description"
          aria-label="Workflow description"
          placeholder="Add a short description…"
          value={description}
          onChange={(event) => onDescriptionChange(event.target.value)}
        />
      </div>
      <div className="editor-save-state">
        <span className={`save-indicator ${dirty ? "unsaved" : ""}`}>
          <span /> {dirty ? "Unsaved changes" : record ? `Saved · v${record.version}` : "New workflow"}
        </span>
      </div>
      <div className="editor-actions">
        {record?.id && (
          <button className="button secondary save-button" onClick={onOpenHistory}><Clock3 size={16} /><span>History</span></button>
        )}
        {record?.id && (
          <button type="button" className="button secondary save-button" onClick={onExport}><Download size={16} /><span>Export</span></button>
        )}
        <input
          ref={importInputRef}
          type="file"
          accept=".json,application/json"
          aria-label="Import workflow JSON"
          style={{ display: "none" }}
          onChange={onImportFile}
        />
        <button type="button" className="button secondary save-button" onClick={() => importInputRef.current?.click()}>
          <Upload size={16} /><span>Import</span>
        </button>
        <button className="button secondary save-button" onClick={onOpenMcpDialog}><PlugZap size={16} /><span>MCP servers</span></button>
        <button className="button secondary save-button" onClick={onSave} disabled={saving || hasInvalidFields}>
          {saving ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
          <span>{saving ? "Saving" : "Save"}</span>
        </button>
        <button className="button primary run-button" onClick={onRun} disabled={running || saving || hasInvalidFields}>
          {running ? <LoaderCircle className="spin" size={16} /> : <Play size={15} fill="currentColor" />}
          <span>{running ? "Queueing…" : "Run workflow"}</span>
        </button>
        <ThemeToggle />
        <UserMenu user={user} onLogout={onLogout} />
      </div>
    </header>
  );
}
