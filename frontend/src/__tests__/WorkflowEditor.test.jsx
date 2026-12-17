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
});
