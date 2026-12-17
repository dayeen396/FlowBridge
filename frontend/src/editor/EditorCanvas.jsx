import { useEffect } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  useReactFlow,
} from "@xyflow/react";
import { CircleHelp, Plus, X } from "lucide-react";
import WorkflowNode from "../WorkflowNode";
import { nodeIcons } from "./workflowHelpers";

const nodeTypes = { workflowNode: WorkflowNode };

function FitViewOnNodeCount({ count }) {
  const { fitView } = useReactFlow();

  useEffect(() => {
    if (!count) return undefined;
    const timer = window.setTimeout(() => {
      fitView({ padding: 0.15, maxZoom: 1.15 });
    }, 60);
    return () => window.clearTimeout(timer);
  }, [count, fitView]);

  return null;
}

function LibraryGroups({ groups, onAddNode }) {
  return groups.map((group) => (
    <section className="library-group" key={group.category}>
      <h3>{group.category}</h3>
      {group.entries.map((spec) => {
        const Icon = nodeIcons[spec.type] ?? CircleHelp;
        return (
          <button className="library-node" key={spec.type} onClick={() => onAddNode(spec)}>
            <span className={`library-node-icon ${group.category}`}><Icon size={16} /></span>
            <span className="library-node-label">{spec.label}<small>{spec.description}</small></span>
            <Plus className="library-add" size={14} />
          </button>
        );
      })}
    </section>
  ));
}

export default function EditorCanvas({
  groups,
  nodes,
  edges,
  record,
  libraryOpen,
  setLibraryOpen,
  onAddNode,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onSelectNode,
  onToggleActive,
  onCopyWebhookUrl,
  onRotateWebhookToken,
}) {
  return (
    <>
      <aside className="node-library">
        <div className="library-heading">
          <div><span className="panel-kicker">BUILD</span><h2>Node library</h2></div>
          <button className="icon-button mobile-library-close" aria-label="Close node library" onClick={() => setLibraryOpen(false)}><X size={16} /></button>
        </div>
        <p className="library-copy">Add a step to your workflow, then connect it on the canvas.</p>
        <LibraryGroups groups={groups} onAddNode={onAddNode} />
        <div className="library-tip"><CircleHelp size={15} /><span>Connect the trigger to every step. Branches can use true / false handles.</span></div>
      </aside>

      <main className="canvas-area">
        <div className="canvas-toolbar">
          <button className="canvas-tool active"><span className="canvas-tool-dot" /> Workflow</button>
          <div className="canvas-toolbar-right">
            {record?.webhook_url && nodes.some((node) => node.data.nodeType === "webhook") && (
              <div className={`webhook-chip ${record.is_active ? "" : "is-paused"}`}>
                <button
                  type="button"
                  className={`webhook-state ${record.is_active ? "active" : "paused"}`}
                  onClick={onToggleActive}
                  title={record.is_active ? "Pause webhook" : "Activate webhook"}
                >
                  {record.is_active ? "Active" : "Paused"}
                </button>
                <code>{window.location.origin}{record.webhook_url}</code>
                <button type="button" onClick={onCopyWebhookUrl}>Copy URL</button>
                <button type="button" onClick={onRotateWebhookToken}>Rotate</button>
              </div>
            )}
            <span className="canvas-count">{nodes.length} nodes <span>·</span> {edges.length} connections</span>
            <button className="button secondary compact add-node-mobile" onClick={() => setLibraryOpen(true)}><Plus size={15} /> Add node</button>
          </div>
        </div>
        <div className="canvas-inner">
          <ReactFlow
            className="light"
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_event, node) => onSelectNode(node.id)}
            onPaneClick={() => onSelectNode(null)}
            deleteKeyCode={["Backspace", "Delete"]}
            fitView
            fitViewOptions={{ padding: 0.15, maxZoom: 1.15 }}
            minZoom={0.25}
            maxZoom={1.5}
            defaultEdgeOptions={{ type: "smoothstep", animated: true }}
          >
            <FitViewOnNodeCount count={nodes.length} />
            <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#cbd5e1" />
            <Controls position="bottom-left" showInteractive={false} />
            <MiniMap
              position="top-right"
              pannable
              zoomable
              nodeColor={(node) => (node.data?.category === "trigger" ? "#8b5cf6" : node.data?.category === "logic" ? "#10b981" : "#3b82f6")}
            />
          </ReactFlow>
          {nodes.length === 1 && edges.length === 0 && (
            <div className="canvas-hint"><span className="hint-line" /> Add a node and connect it to start building</div>
          )}
        </div>
      </main>

      {libraryOpen && (
        <div className="library-mobile-backdrop" onClick={() => setLibraryOpen(false)}>
          <div className="library-mobile-sheet" role="dialog" aria-modal="true" aria-label="Add a workflow node" onClick={(event) => event.stopPropagation()}>
            <div className="library-heading">
              <div><span className="panel-kicker">BUILD</span><h2>Add a step</h2></div>
              <button className="icon-button" aria-label="Close node picker" onClick={() => setLibraryOpen(false)}><X size={16} /></button>
            </div>
            <p className="library-copy">Choose a node to add it to the canvas.</p>
            <LibraryGroups groups={groups} onAddNode={onAddNode} />
          </div>
        </div>
      )}
    </>
  );
}
