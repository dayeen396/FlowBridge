import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  MarkerType,
  MiniMap,
  ReactFlow,
  useReactFlow,
  useViewport,
} from "@xyflow/react";
import { Copy, Lock, Map as MapIcon, Maximize2, Minus, Plus, SlidersHorizontal, Sparkles, Trash2, Unlock } from "lucide-react";
import { useTheme } from "../theme/ThemeProvider";
import { IconButton, Tooltip } from "../ui";
import WorkflowNode, { getCategoryTone } from "../WorkflowNode";
import { NodeLibrary } from "./NodeLibrary";
import WorkflowEdge, { WorkflowConnectionLine } from "./WorkflowEdge";

const nodeTypes = { workflowNode: WorkflowNode };
const edgeTypes = { workflowEdge: WorkflowEdge };

function FitViewOnNodeCount({ count }) {
  const { fitView } = useReactFlow();

  useEffect(() => {
    if (!count) return undefined;
    const timer = window.setTimeout(() => {
      fitView({ padding: 0.18, maxZoom: 1.15, duration: 220 });
    }, 60);
    return () => window.clearTimeout(timer);
  }, [count, fitView]);

  return null;
}

function CanvasControls({ locked, onToggleLock, onTidyLayout }) {
  const { zoomIn, zoomOut, fitView } = useReactFlow();
  const { zoom } = useViewport();

  function handleTidy() {
    onTidyLayout?.();
    window.setTimeout(() => {
      fitView({ padding: 0.18, maxZoom: 1.15, duration: 240 });
    }, 40);
  }

  return (
    <div className="canvas-controls-dock" role="toolbar" aria-label="Canvas zoom controls">
      <Tooltip label="Zoom out" side="top">
        <IconButton
          size="sm"
          variant="ghost"
          aria-label="Zoom out"
          onClick={() => zoomOut({ duration: 180 })}
        >
          <Minus size={15} />
        </IconButton>
      </Tooltip>
      <span className="canvas-zoom-readout" aria-label="Zoom level">
        {Math.round((zoom || 1) * 100)}%
      </span>
      <Tooltip label="Zoom in" side="top">
        <IconButton
          size="sm"
          variant="ghost"
          aria-label="Zoom in"
          onClick={() => zoomIn({ duration: 180 })}
        >
          <Plus size={15} />
        </IconButton>
      </Tooltip>
      <span className="canvas-controls-sep" aria-hidden="true" />
      <Tooltip label="Fit view" side="top">
        <IconButton
          size="sm"
          variant="ghost"
          aria-label="Fit view"
          onClick={() => fitView({ padding: 0.18, maxZoom: 1.15, duration: 240 })}
        >
          <Maximize2 size={14} />
        </IconButton>
      </Tooltip>
      <Tooltip label="Tidy up" side="top">
        <IconButton
          size="sm"
          variant="ghost"
          aria-label="Tidy up layout"
          onClick={handleTidy}
        >
          <Sparkles size={14} />
        </IconButton>
      </Tooltip>
      <Tooltip label={locked ? "Unlock canvas" : "Lock canvas"} side="top">
        <IconButton
          size="sm"
          variant="ghost"
          aria-label={locked ? "Unlock canvas" : "Lock canvas"}
          aria-pressed={locked}
          className={locked ? "is-locked" : ""}
          onClick={onToggleLock}
        >
          {locked ? <Lock size={14} /> : <Unlock size={14} />}
        </IconButton>
      </Tooltip>
    </div>
  );
}

export default function EditorCanvas({
  groups,
  nodes,
  edges,
  record,
  libraryOpen,
  setLibraryOpen,
  onAddNode,
  onDuplicateNode,
  onDeleteNode,
  onDeleteEdge,
  onTidyLayout,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onSelectNode,
  onToggleActive,
  onCopyWebhookUrl,
  onRotateWebhookToken,
}) {
  const { resolvedTheme } = useTheme();
  const [canvasLocked, setCanvasLocked] = useState(false);
  const [minimapOpen, setMinimapOpen] = useState(true);
  const [contextMenu, setContextMenu] = useState(null);
  const [draggingSpec, setDraggingSpec] = useState(null);
  const [dropGhost, setDropGhost] = useState(null);
  const [rfInstance, setRfInstance] = useState(null);
  const canvasWrapRef = useRef(null);

  useEffect(() => {
    if (!contextMenu) return undefined;
    const close = () => setContextMenu(null);
    const onKeyDown = (event) => {
      if (event.key === "Escape") setContextMenu(null);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [contextMenu]);

  const openContextMenu = useCallback((event, payload) => {
    event.preventDefault();
    const rect = canvasWrapRef.current?.getBoundingClientRect();
    const x = rect ? Math.min(event.clientX - rect.left, Math.max(12, rect.width - 210)) : event.clientX;
    const y = rect ? Math.min(event.clientY - rect.top, Math.max(12, rect.height - 220)) : event.clientY;
    const flowPos = rfInstance?.screenToFlowPosition
      ? rfInstance.screenToFlowPosition({ x: event.clientX, y: event.clientY })
      : null;
    setContextMenu({ ...payload, x, y, flowPos });
  }, [rfInstance]);

  const specByType = useMemo(() => {
    const map = new Map();
    for (const group of groups) {
      for (const entry of group.entries) {
        map.set(entry.type, entry);
      }
    }
    return map;
  }, [groups]);

  const handleDragOver = useCallback((event) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    const rect = canvasWrapRef.current?.getBoundingClientRect();
    if (rect) {
      setDropGhost({ x: event.clientX - rect.left, y: event.clientY - rect.top });
    }
  }, []);

  const handleDragLeave = useCallback(() => {
    setDropGhost(null);
  }, []);

  const handleDrop = useCallback(
    (event) => {
      event.preventDefault();
      setDropGhost(null);
      const nodeType = event.dataTransfer.getData("application/flowbridge-node");
      const spec = specByType.get(nodeType) ?? draggingSpec;
      setDraggingSpec(null);
      if (!spec) return;
      const pos = rfInstance?.screenToFlowPosition
        ? rfInstance.screenToFlowPosition({ x: event.clientX, y: event.clientY })
        : null;
      onAddNode(spec, pos ? { x: pos.x - 120, y: pos.y - 36 } : null);
    },
    [draggingSpec, onAddNode, rfInstance, specByType],
  );

  const isValidConnection = useCallback(
    (connection) => {
      if (!connection.source || !connection.target) return false;
      if (connection.source === connection.target) return false;
      const targetNode = nodes.find((node) => node.id === connection.target);
      if (targetNode?.data?.category === "trigger") return false;
      const sourceHandle = connection.sourceHandle ?? "main";
      const duplicate = edges.some(
        (edge) =>
          edge.source === connection.source &&
          (edge.sourceHandle ?? "main") === sourceHandle &&
          edge.target === connection.target,
      );
      return !duplicate;
    },
    [nodes, edges],
  );

  return (
    <>
      <aside className="node-library">
        <NodeLibrary
          groups={groups}
          onAddNode={onAddNode}
          onStartDrag={setDraggingSpec}
          onEndDrag={() => {
            setDraggingSpec(null);
            setDropGhost(null);
          }}
          onCloseMobile={() => setLibraryOpen(false)}
        />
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
        <div
          ref={canvasWrapRef}
          className={`canvas-inner ${draggingSpec ? "is-drop-active" : ""}`}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
        >
          <div className="canvas-vignette" aria-hidden="true" />
          <ReactFlow
            className={resolvedTheme}
            onInit={setRfInstance}
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            connectionLineComponent={WorkflowConnectionLine}
            isValidConnection={isValidConnection}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_event, node) => {
              setContextMenu(null);
              onSelectNode(node.id);
            }}
            onPaneClick={() => {
              setContextMenu(null);
              onSelectNode(null);
            }}
            onNodeContextMenu={(event, node) => openContextMenu(event, { kind: "node", node })}
            onEdgeContextMenu={(event, edge) => openContextMenu(event, { kind: "edge", edge })}
            onPaneContextMenu={(event) => openContextMenu(event, { kind: "pane" })}
            deleteKeyCode={["Backspace", "Delete"]}
            snapToGrid
            snapGrid={[16, 16]}
            nodesDraggable={!canvasLocked}
            nodesConnectable={!canvasLocked}
            elementsSelectable={!canvasLocked}
            fitView
            fitViewOptions={{ padding: 0.18, maxZoom: 1.15 }}
            minZoom={0.25}
            maxZoom={1.75}
            onlyRenderVisibleElements
            proOptions={{ hideAttribution: true }}
            defaultEdgeOptions={{
              type: "workflowEdge",
              markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
            }}
          >
            <FitViewOnNodeCount count={nodes.length} />
            <Background
              variant={BackgroundVariant.Dots}
              gap={16}
              size={1.25}
              color={resolvedTheme === "dark" ? "#262D3D" : "#CBD2E1"}
            />
            <CanvasControls
              locked={canvasLocked}
              onToggleLock={() => setCanvasLocked((current) => !current)}
              onTidyLayout={onTidyLayout}
            />
            {minimapOpen && (
              <MiniMap
                position="top-right"
                pannable
                zoomable
                bgColor={resolvedTheme === "dark" ? "#12151C" : "#FFFFFF"}
                maskColor={resolvedTheme === "dark" ? "rgba(11, 13, 18, 0.72)" : "rgba(245, 246, 250, 0.72)"}
                nodeBorderRadius={4}
                nodeColor={(node) => {
                  const tone = getCategoryTone(node.data?.category, node.data?.nodeType);
                  if (tone === "trigger") return "#14B8A6";
                  if (tone === "logic") return "#F59E0B";
                  if (tone === "data") return "#3B82F6";
                  if (tone === "integration") return "#7C5CFF";
                  return "#F97316";
                }}
              />
            )}
          </ReactFlow>
          <div className="canvas-minimap-toggle">
            <Tooltip label={minimapOpen ? "Hide minimap" : "Show minimap"} side="left">
              <IconButton
                size="sm"
                variant="secondary"
                aria-label={minimapOpen ? "Hide minimap" : "Show minimap"}
                aria-pressed={minimapOpen}
                onClick={() => setMinimapOpen((current) => !current)}
              >
                <MapIcon size={14} />
              </IconButton>
            </Tooltip>
          </div>
          {dropGhost && draggingSpec && (
            <div
              className="canvas-drop-ghost"
              style={{ left: dropGhost.x, top: dropGhost.y }}
              aria-hidden="true"
            >
              <span>Drop to add</span>
              <strong>{draggingSpec.label}</strong>
            </div>
          )}
          {contextMenu && (
            <div
              className="canvas-context-menu"
              role="menu"
              aria-label="Canvas context menu"
              style={{ left: contextMenu.x, top: contextMenu.y }}
              onMouseDown={(event) => event.stopPropagation()}
            >
              {contextMenu.kind === "node" && (
                <>
                  <button
                    type="button"
                    role="menuitem"
                    className="fb-popover-item"
                    onClick={() => {
                      onSelectNode(contextMenu.node.id);
                      setContextMenu(null);
                    }}
                  >
                    <SlidersHorizontal size={14} aria-hidden="true" />
                    <span>Configure node</span>
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    className="fb-popover-item"
                    onClick={() => {
                      onDuplicateNode?.(contextMenu.node.id);
                      setContextMenu(null);
                    }}
                  >
                    <Copy size={14} aria-hidden="true" />
                    <span>Duplicate</span>
                  </button>
                  <div className="fb-popover-divider" />
                  <button
                    type="button"
                    role="menuitem"
                    className="fb-popover-item fb-popover-item--danger"
                    onClick={() => {
                      onDeleteNode?.(contextMenu.node.id);
                      setContextMenu(null);
                    }}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                    <span>Delete node</span>
                  </button>
                </>
              )}

              {contextMenu.kind === "edge" && (
                <button
                  type="button"
                  role="menuitem"
                  className="fb-popover-item fb-popover-item--danger"
                  onClick={() => {
                    onDeleteEdge?.(contextMenu.edge.id);
                    setContextMenu(null);
                  }}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  <span>Delete connection</span>
                </button>
              )}

              {contextMenu.kind === "pane" && (
                <>
                  <div className="context-menu-label">Add node here</div>
                  {groups.flatMap((g) => g.entries).slice(0, 7).map((spec) => (
                    <button
                      key={spec.type}
                      type="button"
                      role="menuitem"
                      className="fb-popover-item"
                      onClick={() => {
                        onAddNode(spec, contextMenu.flowPos);
                        setContextMenu(null);
                      }}
                    >
                      <Plus size={14} aria-hidden="true" />
                      <span>{spec.label}</span>
                    </button>
                  ))}
                  <div className="fb-popover-divider" />
                  <button
                    type="button"
                    role="menuitem"
                    className="fb-popover-item"
                    onClick={() => {
                      onTidyLayout?.();
                      setContextMenu(null);
                    }}
                  >
                    <Sparkles size={14} aria-hidden="true" />
                    <span>Tidy up layout</span>
                  </button>
                </>
              )}
            </div>
          )}
          {nodes.length === 0 && (
            <div className="canvas-onboarding-card" role="region" aria-label="Start with a trigger">
              <span className="panel-kicker">GET STARTED</span>
              <h3>Start with a trigger</h3>
              <p>Every workflow begins with a trigger node. Pick one to drop onto the canvas.</p>
              <div className="canvas-onboarding-actions">
                {(groups.find((g) => g.category === "trigger")?.entries ?? []).map((spec) => (
                  <button
                    key={spec.type}
                    type="button"
                    className="ui-btn ui-btn--secondary ui-btn--sm"
                    onClick={() => onAddNode(spec, { x: 240, y: 200 })}
                  >
                    <Plus size={14} aria-hidden="true" />
                    <span>{spec.label}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {nodes.length === 1 && edges.length === 0 && (
            <div className="canvas-hint"><span className="hint-line" /> Add a node and connect it to start building</div>
          )}
        </div>
      </main>

      {libraryOpen && (
        <div className="library-mobile-backdrop" onClick={() => setLibraryOpen(false)}>
          <div className="library-mobile-sheet" role="dialog" aria-modal="true" aria-label="Add a workflow node" onClick={(event) => event.stopPropagation()}>
            <NodeLibrary
              groups={groups}
              onAddNode={onAddNode}
              onCloseMobile={() => setLibraryOpen(false)}
              isMobile
            />
          </div>
        </div>
      )}
    </>
  );
}
