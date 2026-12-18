import { lazy, Suspense, useEffect, useState } from "react";
import { LoaderCircle } from "lucide-react";
import EditorCanvas from "./editor/EditorCanvas";
import { CredentialDialog, HistoryDialog } from "./editor/EditorDialogs";
import EditorToolbar from "./editor/EditorToolbar";
import { LiveRunDrawer } from "./editor/LiveRunDrawer";
import NodeInspector from "./editor/NodeInspector";
import useWorkflowEditor from "./editor/useWorkflowEditor";
import { ConfirmDialog, EnsureToastProvider } from "./ui";

const McpServersDialog = lazy(() => import("./editor/McpServersDialog"));
const CommandPalette = lazy(() =>
  import("./editor/CommandPalette").then((mod) => ({ default: mod.CommandPalette })),
);
const ShortcutsDialog = lazy(() =>
  import("./editor/ShortcutsDialog").then((mod) => ({ default: mod.ShortcutsDialog })),
);

function WorkflowEditorInner({ workflowId, user, onLogout, onBack, onOpenRun, onWorkflowSaved }) {
  const editor = useWorkflowEditor({ workflowId, onBack, onOpenRun, onWorkflowSaved });
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);

  useEffect(() => {
    const onKeyDown = (event) => {
      const mod = event.metaKey || event.ctrlKey;
      const key = event.key.toLowerCase();
      const targetTag = event.target?.tagName;
      const isEditingText =
        targetTag === "INPUT" ||
        targetTag === "TEXTAREA" ||
        targetTag === "SELECT" ||
        event.target?.isContentEditable;

      if (mod && key === "k") {
        event.preventDefault();
        setPaletteOpen((current) => !current);
        return;
      }
      if (mod && key === "s") {
        event.preventDefault();
        if (!editor.saving && editor.invalidFields.length === 0) editor.saveWorkflow();
        return;
      }
      if (mod && event.key === "Enter") {
        event.preventDefault();
        if (!editor.running && !editor.saving && editor.invalidFields.length === 0) editor.runWorkflow();
        return;
      }
      if (isEditingText) return;

      if (event.key === "?") {
        event.preventDefault();
        setShortcutsOpen((current) => !current);
        return;
      }
      if (mod && key === "d" && editor.selectedNode) {
        event.preventDefault();
        editor.duplicateNode();
        return;
      }
      if (mod && key === "z" && !event.shiftKey) {
        event.preventDefault();
        editor.undo();
        return;
      }
      if (mod && (key === "y" || (key === "z" && event.shiftKey))) {
        event.preventDefault();
        editor.redo();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [editor]);

  if (editor.loading) {
    return <div className="center-state"><LoaderCircle className="spin" size={22} /> Loading workflow…</div>;
  }

  return (
    <div className="editor-page">
      <EditorToolbar
        user={user}
        onLogout={onLogout}
        name={editor.name}
        description={editor.description}
        dirty={editor.dirty}
        record={editor.record}
        saving={editor.saving}
        running={editor.running}
        hasInvalidFields={editor.invalidFields.length > 0}
        importInputRef={editor.importInputRef}
        onBack={editor.handleBack}
        onNameChange={editor.setName}
        onDescriptionChange={editor.setDescription}
        onToggleActive={editor.toggleWorkflowActive}
        onOpenHistory={editor.openHistory}
        onExport={editor.exportWorkflow}
        onImportFile={editor.handleImportFile}
        onOpenMcpDialog={() => editor.setMcpDialog(true)}
        onOpenPalette={() => setPaletteOpen(true)}
        onOpenShortcuts={() => setShortcutsOpen(true)}
        onSave={editor.saveWorkflow}
        onRun={editor.runWorkflow}
      />

      <div className={`editor-workspace ${editor.selectedNode ? "with-inspector" : ""}`}>
        <EditorCanvas
          groups={editor.groups}
          nodes={editor.nodes}
          edges={editor.edges}
          record={editor.record}
          libraryOpen={editor.libraryOpen}
          setLibraryOpen={editor.setLibraryOpen}
          onAddNode={editor.addNode}
          onDuplicateNode={editor.duplicateNode}
          onDeleteNode={editor.deleteNodeById}
          onDeleteEdge={editor.deleteEdgeById}
          onTidyLayout={editor.tidyLayout}
          onNodesChange={editor.markNodeChanges}
          onEdgesChange={editor.markEdgeChanges}
          onConnect={editor.onConnect}
          onSelectNode={editor.setSelectedId}
          onToggleActive={editor.toggleWorkflowActive}
          onCopyWebhookUrl={async () => {
            await navigator.clipboard.writeText(`${window.location.origin}${editor.record.webhook_url}`);
            editor.setNotice({ kind: "success", text: "Webhook URL copied" });
          }}
          onRotateWebhookToken={editor.rotateWebhookToken}
        />

        {editor.selectedNode && (
          <NodeInspector
            node={editor.selectedNode}
            nodes={editor.nodes}
            edges={editor.edges}
            lastNodeRun={editor.selectedNodeLastRun}
            onUpdate={(patch) => (patch === null ? editor.setSelectedId(null) : editor.updateSelected(patch))}
            onDelete={editor.deleteSelected}
            invalidFields={editor.invalidFields}
            onValidityChange={editor.setFieldValidity}
            credentials={editor.credentials}
            onManageCredentials={() => editor.setCredentialDialog(true)}
            mcpServers={editor.mcpServers}
            onManageMcpServers={() => editor.setMcpDialog(true)}
            onCopyExpression={async (expr) => {
              await navigator.clipboard.writeText(expr);
              editor.setNotice({ kind: "success", text: `Copied ${expr}` });
            }}
          />
        )}
      </div>

      <LiveRunDrawer
        liveRun={editor.liveRun}
        collapsed={editor.liveRunCollapsed}
        cancelling={editor.liveCancelling}
        onToggleCollapse={() => editor.setLiveRunCollapsed((v) => !v)}
        onCancel={editor.cancelLiveRun}
        onOpenFullRun={editor.openLiveRunPage}
        onSelectNode={editor.setSelectedId}
        onClose={editor.closeLiveRun}
      />

      <CredentialDialog
        open={editor.credentialDialog}
        onClose={() => editor.setCredentialDialog(false)}
        credentialForm={editor.credentialForm}
        setCredentialForm={editor.setCredentialForm}
        credentialSaving={editor.credentialSaving}
        onSave={editor.saveCredential}
      />

      {editor.mcpDialog && (
        <Suspense fallback={null}>
          <McpServersDialog
            open={editor.mcpDialog}
            onClose={() => editor.setMcpDialog(false)}
            mcpForm={editor.mcpForm}
            setMcpForm={editor.setMcpForm}
            mcpSaving={editor.mcpSaving}
            onCreate={editor.createMcpServer}
            mcpServers={editor.mcpServers}
            onRefresh={editor.refreshMcpServer}
            onDelete={editor.deleteMcpServer}
          />
        </Suspense>
      )}

      <HistoryDialog
        open={editor.historyDialog}
        onClose={() => editor.setHistoryDialog(false)}
        historyLoading={editor.historyLoading}
        historyItems={editor.historyItems}
        recordId={editor.record?.id}
        onOpenRun={onOpenRun}
      />

      {paletteOpen && (
        <Suspense fallback={null}>
          <CommandPalette
            open={paletteOpen}
            onClose={() => setPaletteOpen(false)}
            groups={editor.groups}
            canExport={Boolean(editor.record?.id)}
            onAddNode={editor.addNode}
            onSave={editor.saveWorkflow}
            onRun={editor.runWorkflow}
            onTidy={editor.tidyLayout}
            onBack={editor.handleBack}
            onOpenMcp={() => editor.setMcpDialog(true)}
            onExport={editor.exportWorkflow}
            onOpenHistory={editor.openHistory}
            onOpenShortcuts={() => setShortcutsOpen(true)}
          />
        </Suspense>
      )}

      {shortcutsOpen && (
        <Suspense fallback={null}>
          <ShortcutsDialog open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
        </Suspense>
      )}

      <ConfirmDialog
        open={editor.leaveConfirmOpen}
        title="Unsaved changes"
        description="You have unsaved changes. Leave without saving?"
        confirmLabel="Leave editor"
        cancelLabel="Stay"
        tone="danger"
        onConfirm={editor.confirmLeave}
        onCancel={() => editor.setLeaveConfirmOpen(false)}
      />
    </div>
  );
}

export default function WorkflowEditor(props) {
  return (
    <EnsureToastProvider>
      <WorkflowEditorInner {...props} />
    </EnsureToastProvider>
  );
}
