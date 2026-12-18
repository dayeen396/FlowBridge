# FlowBridge UI Design System

This guide documents FlowBridge's frontend architecture, design tokens, theme system, shared UI primitives, keyboard shortcuts, and extension points.

## 1. Design Tokens (`frontend/src/styles/tokens.css`)

All colors, typography, spacing, radii, shadows, z-index layers, and motion durations are defined as CSS custom properties in `frontend/src/styles/tokens.css` and imported first in `frontend/src/main.jsx`.

### Surface & Text Palette
| Token | Dark (`[data-theme="dark"]`) | Light (`[data-theme="light"]`) | Usage |
|---|---|---|---|
| `--color-bg` | `#0B0D12` | `#F5F6FA` | Page and canvas backdrop |
| `--color-surface` | `#12151C` | `#FFFFFF` | Primary cards, panels, drawers |
| `--color-raised` | `#181C25` | `#FFFFFF` | Node cards, menus, dialogs |
| `--color-border` | `#232836` | `#E4E7EE` | Hairline borders and dividers |
| `--color-text` | `#E6E9F0` | `#17213A` | Primary headings and body copy |
| `--color-muted` | `#8A93A6` | `#5C667E` | Secondary metadata and labels (WCAG AA compliant) |

### Brand, Semantic & Category Accents
- **Brand accent**: `--color-accent: #7C5CFF`, hover `--color-accent-hover: #8F74FF`.
- **Semantic statuses**: `--color-success: #22C58B`, `--color-warning: #F5A524`, `--color-danger: #F0516D`, `--color-info: #38BDF8` (paired with accessible `*-text`, `*-soft`, and `*-border` variants per theme).
- **Node categories**:
  - `trigger` → teal (`#14B8A6`)
  - `logic` → amber (`#F59E0B`)
  - `data` (and `data_processing`) → blue (`#3B82F6`)
  - `action` → orange (`#F97316`)
  - `integration` (MCP) → violet (`#7C5CFF`)

### Typography & Spacing
- **Fonts** (self-hosted via Fontsource, zero external CDNs):
  - UI: `@fontsource-variable/inter` (`--font-sans`)
  - Code / JSON / Expressions: `@fontsource/jetbrains-mono` (`--font-mono`)
- **Scale**: `12px` (`--text-xs`), `13px` (`--text-sm`), `14px` (`--text-base`), `16px` (`--text-md`), `20px` (`--text-lg`), `28px` (`--text-xl`).
- **Spacing**: 8px grid (`--space-1` = 4px through `--space-16` = 64px), radii `10–14px` (`--radius-md` to `--radius-xl`).
- **Reduced motion**: `frontend/src/styles/base.css` disables animations and transitions under `@media (prefers-reduced-motion: reduce)`.

## 2. Theming (`frontend/src/theme/ThemeProvider.jsx`)

- Supports `"light"`, `"dark"`, and `"system"` modes persisted under `localStorage["flowbridge-theme"]`.
- `frontend/index.html` includes a small inline pre-paint script that sets `data-theme` on `<html>` and updates `<meta name="theme-color">` before the first frame so there is no light/dark flash.
- `useTheme()` exposes `{ mode, theme, resolvedTheme, setMode, toggleTheme }`.
- `ThemeToggle` (`frontend/src/components/ThemeToggle.jsx`) renders the sun/moon/monitor menu in the top bar and on the login screen.

## 3. Shared UI Kit (`frontend/src/ui/`)

| Component | File | Highlights |
|---|---|---|
| `Button`, `IconButton` | `Button.jsx` | Variants `primary`, `secondary`, `ghost`, `danger`, `danger-ghost`; sizes `sm`, `md`, `lg`; built-in `loading` spinner |
| `Input`, `Textarea`, `Select` | `Field.jsx` | `mono`, `error`, and `sm` modifiers; consistent focus ring |
| `Badge`, `StatusPill` | `Badge.jsx` | Semantic tones and pulsing execution status pills |
| `Card` | `Card.jsx` | Surface container with optional `interactive` elevation |
| `Tooltip`, `Kbd` | `Tooltip.jsx`, `Kbd.jsx` | Accessible hover/focus tooltips with shortcut keycaps |
| `Spinner`, `Skeleton` | `Spinner.jsx`, `Skeleton.jsx` | Loading spinner and shimmer skeleton blocks |
| `ToastProvider`, `useToast` | `ToastProvider.jsx` | Stacked auto-dismissing notifications with `aria-live="polite"` |
| `ConfirmDialog` | `ConfirmDialog.jsx` | Accessible `alertdialog` with focus trap and Escape support |
| `useFocusTrap` | `useFocusTrap.js` | Reusable modal focus-trap hook with focus restoration |

## 4. Editor Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl/Cmd + K` | Open command palette |
| `Ctrl/Cmd + S` | Save workflow |
| `Ctrl/Cmd + Enter` | Run workflow (live on canvas) |
| `/` | Focus node library search |
| `Ctrl/Cmd + D` | Duplicate selected node |
| `Delete` / `Backspace` | Delete selected node or edge |
| `Ctrl/Cmd + Z` | Undo graph change |
| `Ctrl/Cmd + Y` or `Shift + Ctrl/Cmd + Z` | Redo graph change |
| `?` | Open keyboard shortcuts cheat-sheet |
| Right-click (node / edge / canvas) | Context menu (configure, duplicate, delete, add node here, tidy layout) |

## 5. Adding a New Node Icon or Category

1. **Register the icon**: Add the `node_type` key mapped to a `lucide-react` icon in both:
   - `frontend/src/editor/workflowHelpers.js` (`nodeIcons`)
   - `frontend/src/WorkflowNode.jsx` (`ICONS`)
   - `frontend/src/components/NodeTimeline.jsx` (`NODE_ICONS`)
2. **Add a subtitle summary (optional)**: Add a `case "<node_type>":` entry to `buildSubtitle(data)` in `frontend/src/WorkflowNode.jsx`.
3. **Add a new category color (if needed)**:
   - Define `--cat-<name>`, `--cat-<name>-soft`, and `--cat-<name>-text` for dark and light themes in `frontend/src/styles/tokens.css`.
   - Map it in `getCategoryTone(category, nodeType)` in `frontend/src/WorkflowNode.jsx`, `CATEGORY_LABELS` in `frontend/src/editor/NodeLibrary.jsx`, and the `MiniMap` `nodeColor` callback in `frontend/src/editor/EditorCanvas.jsx`.
