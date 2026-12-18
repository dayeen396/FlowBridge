import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { addEdge, MarkerType, useEdgesState, useNodesState } from "@xyflow/react";
import { apiRequest, getErrorMessage } from "../api";
import { useToast } from "../ui";
import {
  createDefinition,
  createId,
  defaultParams,
  layoutNodesLeftToRight,
  toDefinition,
  toFlowEdges,
  toFlowNodes,
} from "./workflowHelpers";

export default function useWorkflowEditor({ workflowId, onBack, onOpenRun, onWorkflowSaved }) {
  const [catalog, setCatalog] = useState([]);
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [name, setName] = useState("Untitled workflow");
  const [description, setDescription] = useState("");
  const [record, setRecord] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const toast = useToast();
  const [dirty, setDirty] = useState(false);
  const [leaveConfirmOpen, setLeaveConfirmOpen] = useState(false);
  const lastNoticeRef = useRef("");
  const setNotice = useCallback(
    (entry) => {
      if (!entry) return;
      lastNoticeRef.current = entry.text ?? "";
      toast.push({ kind: entry.kind ?? "info", text: entry.text ?? "" });
    },
    [toast],
  );
  const [jsonValidity, setJsonValidity] = useState({});
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [credentials, setCredentials] = useState([]);
  const [credentialDialog, setCredentialDialog] = useState(false);
  const [credentialForm, setCredentialForm] = useState({ name: "", host: "", port: "587", username: "", password: "", from_address: "", starttls: true });
  const [credentialSaving, setCredentialSaving] = useState(false);
  const [mcpServers, setMcpServers] = useState([]);
  const [mcpDialog, setMcpDialog] = useState(false);
  const [mcpSaving, setMcpSaving] = useState(false);
  const [mcpForm, setMcpForm] = useState({ name: "", url: "", transport: "streamable_http", bearer_token: "" });
  const [historyDialog, setHistoryDialog] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyItems, setHistoryItems] = useState([]);
  const [liveRun, setLiveRun] = useState(null);
  const [liveRunCollapsed, setLiveRunCollapsed] = useState(false);
  const [liveCancelling, setLiveCancelling] = useState(false);
  const importInputRef = useRef(null);
  const pastRef = useRef([]);
  const futureRef = useRef([]);
  const nodesRef = useRef(nodes);
  const edgesRef = useRef(edges);

  useEffect(() => {
    nodesRef.current = nodes;
  }, [nodes]);

  useEffect(() => {
    edgesRef.current = edges;
  }, [edges]);

  const pushHistory = useCallback(() => {
    pastRef.current = [
      ...pastRef.current.slice(-39),
      { nodes: nodesRef.current, edges: edgesRef.current },
    ];
    futureRef.current = [];
  }, []);

  const undo = useCallback(() => {
    const prev = pastRef.current.pop();
    if (!prev) return;
    futureRef.current.push({ nodes: nodesRef.current, edges: edgesRef.current });
    setNodes(prev.nodes);
    setEdges(prev.edges);
    setDirty(true);
    setNotice({ kind: "info", text: "Undid change" });
  }, [setNodes, setEdges, setNotice]);

  const redo = useCallback(() => {
    const next = futureRef.current.pop();
    if (!next) return;
    pastRef.current.push({ nodes: nodesRef.current, edges: edgesRef.current });
    setNodes(next.nodes);
    setEdges(next.edges);
    setDirty(true);
    setNotice({ kind: "info", text: "Redid change" });
  }, [setNodes, setEdges, setNotice]);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      try {
        const [nodeCatalog, saved, credentialResponse, mcpResponse] = await Promise.all([
          apiRequest("/node-types"),
          workflowId === "new" ? Promise.resolve(null) : apiRequest(`/workflows/${workflowId}`),
          apiRequest("/credentials"),
          apiRequest("/mcp-servers"),
        ]);
        if (!active) return;
        setCatalog(nodeCatalog);
        setCredentials(credentialResponse.items ?? []);
        setMcpServers(mcpResponse.items ?? []);
        if (saved) {
          setRecord(saved);
          setName(saved.name);
          setDescription(saved.description ?? "");
          setNodes(toFlowNodes(saved.definition, nodeCatalog));
          setEdges(toFlowEdges(saved.definition));
        } else {
          const definition = createDefinition(nodeCatalog);
          setRecord(null);
          setName(definition.name);
          setDescription(definition.description);
          setNodes(toFlowNodes(definition, nodeCatalog));
          setEdges([]);
        }
        setDirty(false);
        setSelectedId(null);
      } catch (error) {
        if (active) setNotice({ kind: "error", text: getErrorMessage(error) });
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => { active = false; };
  }, [workflowId, setEdges, setNodes, setNotice]);

  useEffect(() => {
    if (!dirty) return undefined;
    const onBeforeUnload = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  const liveExecutionId = liveRun?.executionId ?? null;

  useEffect(() => {
    if (!liveExecutionId) return undefined;
    let active = true;
    let timer;
    const terminal = new Set(["success", "failed", "cancelled"]);

    async function pollLive() {
      try {
        const current = await apiRequest(`/executions/${liveExecutionId}`);
        if (!active) return;
        setLiveRun((prev) =>
          prev && prev.executionId === liveExecutionId
            ? { ...prev, execution: current }
            : prev,
        );
        if (!terminal.has(current.status)) {
          timer = window.setTimeout(pollLive, 2000);
        }
      } catch {
        if (active) timer = window.setTimeout(pollLive, 2500);
      }
    }

    pollLive();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [liveExecutionId]);

  const liveNodeRunsMap = useMemo(() => {
    const map = new Map();
    for (const nr of liveRun?.execution?.node_runs ?? []) {
      map.set(nr.node_id, nr);
    }
    return map;
  }, [liveRun?.execution?.node_runs]);

  const mcpServerNames = useMemo(() => {
    const map = new Map();
    for (const server of mcpServers) {
      map.set(server.id, server.name);
    }
    return map;
  }, [mcpServers]);

  const liveIsPolling = Boolean(
    liveRun?.execution && !["success", "failed", "cancelled"].includes(liveRun.execution.status),
  );

  const decoratedNodes = useMemo(
    () =>
      nodes.map((node) => {
        const serverName =
          node.data?.nodeType === "mcp_tool"
            ? mcpServerNames.get(node.data?.params?.server_id) ?? ""
            : undefined;
        const nr = liveNodeRunsMap.get(node.id);
        const runStatus = nr?.status ?? (liveIsPolling && node.data?.category === "trigger" ? "running" : undefined);
        if (node.data.mcpServerName === serverName && node.data.runStatus === runStatus) {
          return node;
        }
        return {
          ...node,
          data: {
            ...node.data,
            ...(serverName !== undefined ? { mcpServerName: serverName } : {}),
            runStatus,
          },
        };
      }),
    [nodes, mcpServerNames, liveNodeRunsMap, liveIsPolling],
  );

  const decoratedEdges = useMemo(
    () =>
      edges.map((edge) => {
        if (!liveRun?.execution) {
          return edge.data?.runState ? { ...edge, data: { ...edge.data, runState: undefined } } : edge;
        }
        const srcStatus = liveNodeRunsMap.get(edge.source)?.status;
        const tgtStatus = liveNodeRunsMap.get(edge.target)?.status;
        let runState;
        if (liveIsPolling && (srcStatus === "running" || srcStatus === "success") && !tgtStatus) {
          runState = "running";
        } else if (tgtStatus === "running") {
          runState = "running";
        } else if (tgtStatus === "failed") {
          runState = "failed";
        } else if (srcStatus === "success" && tgtStatus === "success") {
          runState = "success";
        }
        if (edge.data?.runState === runState) return edge;
        return { ...edge, data: { ...edge.data, runState } };
      }),
    [edges, liveRun?.execution, liveNodeRunsMap, liveIsPolling],
  );

  const selectedNode = decoratedNodes.find((node) => node.id === selectedId) ?? null;
  const selectedNodeLastRun = selectedNode ? liveNodeRunsMap.get(selectedNode.id) ?? null : null;
  const invalidFields = Object.keys(jsonValidity).filter((key) => jsonValidity[key]);
  const groups = useMemo(() => {
    const order = ["trigger", "logic", "action", "integration"];
    return order.map((category) => ({
      category,
      entries: catalog.filter((entry) => entry.category === category),
    })).filter((group) => group.entries.length);
  }, [catalog]);

  const markNodeChanges = useCallback((changes) => {
    const changeList = changes.toArray();
    onNodesChange(changes);
    if (changeList.some((change) => ["position", "add", "remove", "replace"].includes(change.type))) {
      setDirty(true);
    }
  }, [onNodesChange]);

  const markEdgeChanges = useCallback((changes) => {
    const changeList = changes.toArray();
    onEdgesChange(changes);
    if (changeList.some((change) => ["add", "remove", "replace"].includes(change.type))) {
      setDirty(true);
    }
  }, [onEdgesChange]);

  const onConnect = useCallback((connection) => {
    pushHistory();
    setEdges((current) => addEdge({
      ...connection,
      id: createId("edge"),
      sourceHandle: connection.sourceHandle ?? "main",
      targetHandle: "main",
      type: "workflowEdge",
      markerEnd: {
        type: MarkerType.ArrowClosed,
        width: 16,
        height: 16,
      },
    }, current));
    setDirty(true);
  }, [pushHistory, setEdges]);

  function addNode(spec, explicitPosition = null) {
    pushHistory();
    const index = nodes.length;
    const rightmost = nodes.reduce((x, node) => Math.max(x, node.position.x), 0);
    const rowY = nodes[0]?.position.y ?? 200;
    const rawPos = explicitPosition ?? {
      x: rightmost + 320,
      y: rowY + Math.floor(Math.max(0, index - 1) / 4) * 160,
    };
    const snappedPos = {
      x: Math.round(rawPos.x / 16) * 16,
      y: Math.round(rawPos.y / 16) * 16,
    };
    const newId = createId(spec.type);
    const newNode = {
      id: newId,
      type: "workflowNode",
      position: snappedPos,
      data: {
        nodeType: spec.type,
        name: spec.label,
        params: defaultParams(spec),
        retry: { max_attempts: 1, backoff_seconds: 2, backoff_multiplier: 2 },
        timeoutSeconds: 30,
        onError: "stop",
        category: spec.category,
        spec,
        justDropped: true,
      },
    };
    setNodes((current) => [...current, newNode]);
    setSelectedId(newId);
    setDirty(true);
    setLibraryOpen(false);
    window.setTimeout(() => {
      setNodes((current) =>
        current.map((n) => (n.id === newId ? { ...n, data: { ...n.data, justDropped: false } } : n)),
      );
    }, 360);
  }

  function updateSelected(patch) {
    if (!selectedId) return;
    setNodes((current) => current.map((node) => (
      node.id === selectedId ? { ...node, data: { ...node.data, ...patch, validationError: "" } } : node
    )));
    setDirty(true);
  }

  function tidyLayout() {
    pushHistory();
    setNodes((current) => layoutNodesLeftToRight(current, edges));
    setDirty(true);
    setNotice({ kind: "info", text: "Workflow layout tidied" });
  }

  function duplicateNode(targetId = selectedId) {
    if (!targetId) return;
    const source = nodes.find((node) => node.id === targetId);
    if (!source) return;
    pushHistory();
    const cloneId = createId(source.data.nodeType);
    const clone = {
      ...source,
      id: cloneId,
      selected: false,
      position: {
        x: Math.round((source.position.x + 32) / 16) * 16,
        y: Math.round((source.position.y + 32) / 16) * 16,
      },
      data: {
        ...source.data,
        name: `${source.data.name} (copy)`,
        params: structuredClone(source.data.params ?? {}),
        retry: { ...(source.data.retry ?? {}) },
        validationError: "",
        justDropped: true,
      },
    };
    setNodes((current) => [...current, clone]);
    setSelectedId(cloneId);
    setDirty(true);
    setNotice({ kind: "info", text: `Duplicated "${source.data.name}"` });
  }

  function deleteNodeById(targetId) {
    if (!targetId) return;
    pushHistory();
    setNodes((current) => current.filter((node) => node.id !== targetId));
    setEdges((current) => current.filter((edge) => edge.source !== targetId && edge.target !== targetId));
    if (selectedId === targetId) setSelectedId(null);
    setJsonValidity({});
    setDirty(true);
  }

  function deleteEdgeById(edgeId) {
    if (!edgeId) return;
    pushHistory();
    setEdges((current) => current.filter((edge) => edge.id !== edgeId));
    setDirty(true);
  }

  function deleteSelected() {
    deleteNodeById(selectedId);
  }

  const setFieldValidity = useCallback((fieldKey, invalid) => {
    setJsonValidity((current) => ({ ...current, [fieldKey]: invalid }));
  }, []);

  function applyValidationErrors(error) {
    const byNode = new Map();
    for (const issue of error?.issues ?? []) {
      if (issue.node_id && !byNode.has(issue.node_id)) {
        byNode.set(issue.node_id, issue.message ?? issue.msg ?? issue.code);
      }
    }
    setNodes((current) => current.map((node) => ({
      ...node,
      data: { ...node.data, validationError: byNode.get(node.id) ?? "" },
    })));
    const firstOffending = [...byNode.keys()][0];
    if (firstOffending) setSelectedId(firstOffending);
  }

  async function persistWorkflow() {
    if (invalidFields.length) throw new Error("Fix invalid JSON fields before saving.");
    if (record && !dirty) return record;
    const definition = toDefinition(name, description, nodes, edges);
    setSaving(true);
    try {
      const saved = record
        ? await apiRequest(`/workflows/${record.id}`, {
            method: "PUT",
            body: { ...definition, version: record.version },
          })
        : await apiRequest("/workflows", { method: "POST", body: definition });
      setRecord(saved);
      setName(saved.name);
      setDescription(saved.description ?? "");
      setNodes((current) => current.map((node) => ({ ...node, data: { ...node.data, validationError: "" } })));
      setDirty(false);
      setNotice({ kind: "success", text: "Workflow saved" });
      return saved;
    } catch (error) {
      applyValidationErrors(error);
      setNotice({ kind: "error", text: getErrorMessage(error) });
      throw error;
    } finally {
      setSaving(false);
    }
  }

  async function saveWorkflow() {
    try {
      const saved = await persistWorkflow();
      if (workflowId === "new") onWorkflowSaved(saved.id);
    } catch {
      // Validation or API error is already displayed via notice.
    }
  }

  async function runWorkflow() {
    setRunning(true);
    try {
      const saved = await persistWorkflow();
      const queued = await apiRequest(`/workflows/${saved.id}/run`, { method: "POST" });
      setLiveRunCollapsed(false);
      setLiveRun({
        executionId: queued.execution_id,
        workflowId: saved.id,
        execution: { id: queued.execution_id, workflow_id: saved.id, status: "queued", node_runs: [] },
      });
      setNotice({ kind: "info", text: "Execution started on canvas" });
    } catch (error) {
      applyValidationErrors(error);
      if (error.message !== lastNoticeRef.current) setNotice({ kind: "error", text: getErrorMessage(error) });
    } finally {
      setRunning(false);
    }
  }

  async function cancelLiveRun() {
    if (!liveRun?.executionId) return;
    setLiveCancelling(true);
    try {
      const updated = await apiRequest(`/executions/${liveRun.executionId}/cancel`, { method: "POST" });
      setLiveRun((prev) => (prev ? { ...prev, execution: { ...prev.execution, ...updated } } : prev));
      setNotice({ kind: "info", text: "Execution cancelled" });
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    } finally {
      setLiveCancelling(false);
    }
  }

  function openLiveRunPage() {
    if (!liveRun) return;
    onOpenRun(liveRun.executionId, liveRun.workflowId);
  }

  function closeLiveRun() {
    setLiveRun(null);
  }

  function handleBack() {
    if (dirty) {
      setLeaveConfirmOpen(true);
      return;
    }
    onBack();
  }

  function confirmLeave() {
    setLeaveConfirmOpen(false);
    onBack();
  }

  async function openHistory() {
    if (!record) return;
    setHistoryDialog(true);
    setHistoryLoading(true);
    try {
      const response = await apiRequest(`/workflows/${record.id}/executions?limit=25`);
      setHistoryItems(response.items ?? []);
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    } finally {
      setHistoryLoading(false);
    }
  }

  async function saveCredential(event) {
    event.preventDefault();
    setCredentialSaving(true);
    try {
      const created = await apiRequest("/credentials", {
        method: "POST",
        body: {
          name: credentialForm.name,
          type: "smtp",
          data: {
            host: credentialForm.host,
            port: Number(credentialForm.port),
            username: credentialForm.username,
            password: credentialForm.password,
            from_address: credentialForm.from_address || undefined,
            starttls: credentialForm.starttls,
          },
        },
      });
      setCredentials((items) => [...items, created].sort((a, b) => a.name.localeCompare(b.name)));
      updateSelected({ params: { ...selectedNode.data.params, credential_id: created.id } });
      setCredentialDialog(false);
      setCredentialForm({ name: "", host: "", port: "587", username: "", password: "", from_address: "", starttls: true });
      setNotice({ kind: "success", text: "SMTP credential saved securely" });
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    } finally {
      setCredentialSaving(false);
    }
  }

  async function createMcpServer(event) {
    event.preventDefault();
    setMcpSaving(true);
    let createdCredentialId = null;
    try {
      let credentialId = null;
      if (mcpForm.bearer_token) {
        const authCredential = await apiRequest("/credentials", {
          method: "POST",
          body: {
            name: `${mcpForm.name.trim()} auth`,
            type: "mcp_auth",
            data: { bearer_token: mcpForm.bearer_token },
          },
        });
        credentialId = authCredential.id;
        createdCredentialId = authCredential.id;
        setCredentials((items) => [...items, authCredential]);
      }
      const created = await apiRequest("/mcp-servers", {
        method: "POST",
        body: { name: mcpForm.name, url: mcpForm.url, transport: mcpForm.transport, credential_id: credentialId },
      });
      setMcpServers((items) => [...items, created].sort((a, b) => a.name.localeCompare(b.name)));
      setMcpForm({ name: "", url: "", transport: "streamable_http", bearer_token: "" });
      setNotice({ kind: "success", text: `Connected to MCP server; cached ${created.tools_cache.length} tools` });
    } catch (error) {
      if (createdCredentialId) {
        try { await apiRequest(`/credentials/${createdCredentialId}`, { method: "DELETE" }); } catch { /* cleanup best effort */ }
        setCredentials((items) => items.filter((credential) => credential.id !== createdCredentialId));
      }
      setNotice({ kind: "error", text: getErrorMessage(error) });
    } finally {
      setMcpSaving(false);
    }
  }

  async function refreshMcpServer(serverId) {
    try {
      const refreshed = await apiRequest(`/mcp-servers/${serverId}/refresh`, { method: "POST" });
      setMcpServers((items) => items.map((item) => (item.id === serverId ? refreshed : item)));
      setNotice({ kind: "success", text: `Refreshed ${refreshed.tools_cache.length} MCP tools` });
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    }
  }

  async function deleteMcpServer(serverId) {
    try {
      await apiRequest(`/mcp-servers/${serverId}`, { method: "DELETE" });
      setMcpServers((items) => items.filter((item) => item.id !== serverId));
      setNotice({ kind: "success", text: "MCP server removed" });
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    }
  }

  async function rotateWebhookToken() {
    if (!record) return;
    try {
      const updated = await apiRequest(`/workflows/${record.id}/webhook-token/rotate`, { method: "POST" });
      setRecord((current) => ({ ...current, webhook_url: updated.webhook_url, webhook_token: updated.webhook_token }));
      setNotice({ kind: "success", text: "Webhook token rotated" });
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    }
  }

  async function toggleWorkflowActive() {
    if (!record) return;
    try {
      const updated = await apiRequest(`/workflows/${record.id}/active`, {
        method: "PATCH",
        body: { is_active: !record.is_active },
      });
      setRecord((current) => ({ ...current, is_active: updated.is_active }));
      setNotice({ kind: "success", text: updated.is_active ? "Webhook activated" : "Webhook paused" });
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    }
  }

  async function exportWorkflow() {
    if (!record?.id) return;
    try {
      const exported = await apiRequest(`/workflows/${record.id}/export`);
      const slug = (record.name || "workflow").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "workflow";
      const blob = new Blob([JSON.stringify(exported, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${slug}.flowbridge.json`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setNotice({ kind: "success", text: "Workflow exported" });
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    }
  }

  async function handleImportFile(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    let payload;
    try {
      const text = await file.text();
      payload = JSON.parse(text);
    } catch {
      setNotice({ kind: "error", text: "Selected file is not valid JSON." });
      return;
    }
    try {
      const imported = await apiRequest("/workflows/import", { method: "POST", body: payload });
      setNotice({ kind: "success", text: "Workflow imported" });
      onWorkflowSaved(imported.id);
    } catch (error) {
      setNotice({ kind: "error", text: getErrorMessage(error) });
    }
  }

  return {
    loading,
    name,
    setName: (value) => { setName(value); setDirty(true); },
    description,
    setDescription: (value) => { setDescription(value); setDirty(true); },
    record,
    dirty,
    saving,
    running,
    setNotice,
    leaveConfirmOpen,
    setLeaveConfirmOpen,
    confirmLeave,
    groups,
    nodes: decoratedNodes,
    edges: decoratedEdges,
    selectedNode,
    selectedNodeLastRun,
    liveRun,
    liveRunCollapsed,
    setLiveRunCollapsed,
    liveCancelling,
    cancelLiveRun,
    openLiveRunPage,
    closeLiveRun,
    setSelectedId,
    invalidFields,
    setFieldValidity,
    libraryOpen,
    setLibraryOpen,
    credentials,
    credentialDialog,
    setCredentialDialog,
    credentialForm,
    setCredentialForm,
    credentialSaving,
    mcpServers,
    mcpDialog,
    setMcpDialog,
    mcpSaving,
    mcpForm,
    setMcpForm,
    historyDialog,
    setHistoryDialog,
    historyLoading,
    historyItems,
    importInputRef,
    markNodeChanges,
    markEdgeChanges,
    onConnect,
    addNode,
    duplicateNode,
    deleteNodeById,
    deleteEdgeById,
    tidyLayout,
    undo,
    redo,
    updateSelected,
    deleteSelected,
    saveWorkflow,
    runWorkflow,
    handleBack,
    openHistory,
    saveCredential,
    createMcpServer,
    refreshMcpServer,
    deleteMcpServer,
    rotateWebhookToken,
    toggleWorkflowActive,
    exportWorkflow,
    handleImportFile,
  };
}
