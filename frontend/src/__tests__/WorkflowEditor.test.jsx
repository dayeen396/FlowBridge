import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WorkflowEditor from "../WorkflowEditor";

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const NODE_CATALOG = [
  {
    type: "manual_trigger",
    label: "Manual Trigger",
    category: "trigger",
    description: "Starts a workflow manually",
    outputs: ["main"],
    params_schema: {
      type: "object",
      properties: {
        sample_data: { type: "object", default: {} },
      },
    },
  },
  {
    type: "data_processing",
    label: "Data Processing",
    category: "action",
    description: "Transform fields",
    outputs: ["main"],
    params_schema: {
      type: "object",
      properties: {
        operation: { type: "string", enum: ["set", "pick", "rename", "parse_json"], default: "set" },
        fields: { type: "object", default: {} },
      },
    },
  },
];

describe("WorkflowEditor", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("adds a node from the library and saves the workflow", async () => {
    let savedPayload = null;
    const fetchMock = vi.fn((url, init) => {
      if (url === "/api/node-types") {
        return Promise.resolve(jsonResponse(NODE_CATALOG));
      }
      if (url === "/api/credentials") {
        return Promise.resolve(jsonResponse({ items: [] }));
      }
      if (url === "/api/mcp-servers") {
        return Promise.resolve(jsonResponse({ items: [] }));
      }
      if (url === "/api/workflows" && init?.method === "POST") {
        savedPayload = JSON.parse(init.body);
        return Promise.resolve(
          jsonResponse(
            {
              id: "wf-created-1",
              name: savedPayload.name,
              description: savedPayload.description,
              version: 1,
              is_active: true,
              definition: savedPayload,
            },
            201,
          ),
        );
      }
      return Promise.reject(new Error(`Unexpected request: ${url}`));
    });

    vi.stubGlobal("fetch", fetchMock);
    const onWorkflowSaved = vi.fn();
    const user = userEvent.setup();

    render(
      <WorkflowEditor
        workflowId="new"
        onBack={vi.fn()}
        onOpenRun={vi.fn()}
        onWorkflowSaved={onWorkflowSaved}
      />,
    );

    const nameInput = await screen.findByLabelText("Workflow name");
    await user.clear(nameInput);
    await user.type(nameInput, "Invoice Pipeline");

    const addDataNodeButton = screen.getByRole("button", { name: /data processing/i });
    await user.click(addDataNodeButton);

    expect(await screen.findByText("Configure node")).toBeInTheDocument();

    const saveButton = screen.getByRole("button", { name: /^save$/i });
    await user.click(saveButton);

    await waitFor(() => {
      expect(onWorkflowSaved).toHaveBeenCalledWith("wf-created-1");
    });

    expect(savedPayload).not.toBeNull();
    expect(savedPayload.name).toBe("Invoice Pipeline");
    expect(savedPayload.nodes.map((node) => node.type)).toEqual(["manual_trigger", "data_processing"]);
    expect(await screen.findByText("Workflow saved")).toBeInTheDocument();
  });

  it("exports a saved workflow and imports a workflow JSON file", async () => {
    const savedWorkflow = {
      id: "wf-saved-1",
      name: "Order Flow",
      description: "",
      version: 1,
      is_active: true,
      definition: {
        schema_version: 1,
        name: "Order Flow",
        description: "",
        nodes: [{ id: "trigger", type: "manual_trigger", name: "Manual Trigger", params: {}, position: { x: 100, y: 100 } }],
        edges: [],
      },
    };
    const exportedJson = {
      schema_version: 1,
      name: "Order Flow",
      description: "",
      nodes: [{ id: "trigger", type: "manual_trigger", name: "Manual Trigger", params: {} }],
      edges: [],
    };
    let importedBody = null;

    const fetchMock = vi.fn((url, init) => {
      if (url === "/api/node-types") return Promise.resolve(jsonResponse(NODE_CATALOG));
      if (url === "/api/workflows/wf-saved-1") return Promise.resolve(jsonResponse(savedWorkflow));
      if (url === "/api/workflows/wf-saved-1/export") return Promise.resolve(jsonResponse(exportedJson));
      if (url === "/api/credentials") return Promise.resolve(jsonResponse({ items: [] }));
      if (url === "/api/mcp-servers") return Promise.resolve(jsonResponse({ items: [] }));
      if (url === "/api/workflows/import" && init?.method === "POST") {
        importedBody = JSON.parse(init.body);
        return Promise.resolve(jsonResponse({ ...savedWorkflow, id: "wf-imported-2", name: importedBody.name }, 201));
      }
      return Promise.reject(new Error(`Unexpected request: ${url}`));
    });

    vi.stubGlobal("fetch", fetchMock);
    const originalCreateObjectURL = URL.createObjectURL;
    const originalRevokeObjectURL = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:mock-export");
    URL.revokeObjectURL = vi.fn();

    const onWorkflowSaved = vi.fn();
    const user = userEvent.setup();

    try {
      render(
        <WorkflowEditor
          workflowId="wf-saved-1"
          onBack={vi.fn()}
          onOpenRun={vi.fn()}
          onWorkflowSaved={onWorkflowSaved}
        />,
      );

      const exportButton = await screen.findByRole("button", { name: /^export$/i });
      await user.click(exportButton);
      expect(await screen.findByText("Workflow exported")).toBeInTheDocument();

      const importInput = screen.getByLabelText("Import workflow JSON");
      const file = new File([JSON.stringify({ ...exportedJson, name: "Imported Copy" })], "flow.json", {
        type: "application/json",
      });
      await user.upload(importInput, file);

      await waitFor(() => {
        expect(onWorkflowSaved).toHaveBeenCalledWith("wf-imported-2");
      });
      expect(importedBody?.name).toBe("Imported Copy");
    } finally {
      URL.createObjectURL = originalCreateObjectURL;
      URL.revokeObjectURL = originalRevokeObjectURL;
    }
  });

  it("displays last refreshed timestamp in the MCP servers panel", async () => {
    const fetchMock = vi.fn((url) => {
      if (url === "/api/node-types") return Promise.resolve(jsonResponse(NODE_CATALOG));
      if (url === "/api/credentials") return Promise.resolve(jsonResponse({ items: [] }));
      if (url === "/api/mcp-servers") {
        return Promise.resolve(
          jsonResponse({
            items: [
              {
                id: "mcp-1",
                name: "Order MCP",
                transport: "streamable_http",
                url: "https://mcp.example.com/mcp",
                tools_cache: [{ name: "triage_order", description: "", input_schema: {} }],
                tools_refreshed_at: "2026-12-10T10:30:00Z",
              },
              {
                id: "mcp-2",
                name: "Unrefreshed MCP",
                transport: "sse",
                url: "https://sse.example.com/mcp",
                tools_cache: [],
                tools_refreshed_at: null,
              },
            ],
          }),
        );
      }
      return Promise.reject(new Error(`Unexpected request: ${url}`));
    });

    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(
      <WorkflowEditor
        workflowId="new"
        onBack={vi.fn()}
        onOpenRun={vi.fn()}
        onWorkflowSaved={vi.fn()}
      />,
    );

    const mcpButton = await screen.findByRole("button", { name: /mcp servers/i });
    await user.click(mcpButton);

    expect(await screen.findByText("Order MCP")).toBeInTheDocument();
    expect(screen.getByText(/Last refreshed/i)).toBeInTheDocument();
    expect(screen.getByText(/Never refreshed/i)).toBeInTheDocument();
  });
});
