# FlowBridge Frontend UI Redesign Plan

## 1. Current Frontend Audit

### Components & Modules (`frontend/src/`)
| File | Responsibility |
|---|---|
| `main.jsx` | App bootstrap; imports `@xyflow/react/dist/style.css` and `./style.css`. |
| `api.js` | Fetch wrapper (`apiRequest`, `getErrorMessage`) targeting `/api` with cookie credentials. Unchanged by redesign. |
| `App.jsx` | Hash router (`#/` home, `#/editor/:id`, `#/runs/:execId/:wfId`), `LoginScreen`, `WorkflowCard`, `HomePage`, and Quick-start guide dialog. |
| `WorkflowEditor.jsx` | Editor page composition: toolbar, workspace (library + canvas + inspector), dialogs, and single toast slot. |
| `WorkflowNode.jsx` | Custom `@xyflow/react` node card with category styling, target/source handles, and validation error text. |
| `RunPage.jsx` | Execution detail page with 2-second polling, cancel button, top-level error display, and `NodeRunCard` list. |
| `editor/useWorkflowEditor.js` | State hook for catalog/workflow/credentials/MCP loading, React Flow nodes/edges, save/run/export/import, webhook toggle/rotate, and dialogs. |
| `editor/EditorToolbar.jsx` | Top bar for name/description inputs, dirty state, history, export/import, MCP servers, save, and run. |
| `editor/EditorCanvas.jsx` | Left node library, mobile library sheet, canvas sub-toolbar (webhook chip, counts), and React Flow canvas with dot grid, Controls, and MiniMap. |
| `editor/NodeInspector.jsx` | Right-side parameter panel with schema-driven fields (`ParamField`, `JsonField`, `SchemaArgumentField`), expression copy chips, and retry/timeout settings. |
| `editor/EditorDialogs.jsx` | `CredentialDialog` (SMTP form) and `HistoryDialog` (recent runs). |
| `editor/McpServersDialog.jsx` | Connect/list/refresh/delete MCP servers dialog. |
| `editor/workflowHelpers.js` | Node icon map, ID generator, schema defaults, and workflow definition ↔ React Flow converters. |

### CSS Areas (`frontend/src/style.css` — 3,592 lines)
1. **Base & shared primitives** (L1–199): `:root` variables, body/input/button/focus styles, `.brand-mark`, `.button`, `.icon-button`, `.panel-kicker`, spin keyframes.
2. **Legacy sign-in & dashboard** (L200–854): Earlier `.login-page`, `.app-frame`, `.sidebar`, `.welcome-banner`, `.workflow-grid` rules (partially superseded by the later app-shell block).
3. **Workflow editor & dialogs** (L855–1636): `.editor-page`, `.editor-topbar`, `.node-library`, `.canvas-area`, `.flow-node`, `.inspector`, `.dialog-backdrop`, `.dialog-card`, `.toast`.
4. **Execution details** (L1637–2046): `.run-page`, `.run-topbar`, `.run-node-card`, `.attempt-block`, `.node-output`, `.node-error`.
5. **App shell overrides & responsive media queries** (L2047–3592): Active `.login-screen`, `.home-shell`, `.app-sidebar`, `.welcome-strip`, `.workflow-card`, `.mcp-dialog`, `.history-list`, and breakpoints (`1120px`, `820px`, `700px`, `600px`).

### Test Suite (`frontend/src/__tests__/`)
- `App.test.jsx` (3 tests): unauthenticated GitHub OAuth login link, API unavailable alert, workflow list & confirmed delete.
- `WorkflowEditor.test.jsx` (3 tests): add node & save workflow, export & import JSON, MCP servers last-refreshed timestamp.
- `RunPage.test.jsx` (3 tests): failed execution with node outputs/errors/skipped state, fetch error alert, running execution cancel flow.
- `test/setup.js`: `@testing-library/jest-dom` plus `ResizeObserver` and `DOMMatrixReadOnly` polyfills.

### Baseline Verification
- `npm run lint`: pass (0 errors/warnings)
- `npm test -- --run`: pass (3 files, 9 tests)
- `npm run build`: pass (`dist/assets/index-*.js` ~455.7 kB, `index-*.css` ~61.8 kB)

## 2. Redesign Architecture & Contracts Alignment
- **No backend or contract changes**: All `/api/*` endpoints, payloads, hash routes, and `contracts/` files stay intact.
  - Note: `GET /api/workflows` returns `{ id, name, description, version, is_active, created_at, updated_at }` without `definition`. Workflow cards will display node count when present (`definition?.nodes?.length ?? node_count`) and gracefully show version metadata otherwise.
  - Node categories from `GET /api/node-types` are `trigger`, `logic`, `action`, `integration` (plus `data` mapped to blue if introduced or for `data_processing`).
- **Fonts**: Self-hosted `@fontsource-variable/inter` and `@fontsource/jetbrains-mono` (only added dependencies).
- **Theming**: Light / Dark / System via `ThemeProvider` + `data-theme` on `<html>`, pre-paint inline script in `index.html`, and CSS custom properties in `src/styles/tokens.css`.
- **Execution plan**: 28 sequential parts across Sections A–E, each verified with lint + test + build and committed individually on branch `feat/ui-redesign`, with visual inspection checkpoints in both themes after Parts 5, 10, 15, 20, 24, and 27.
