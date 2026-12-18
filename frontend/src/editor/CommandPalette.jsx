import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Clock3,
  Download,
  Keyboard,
  Play,
  PlugZap,
  Save,
  Search,
  Sparkles,
  SunMoon,
} from "lucide-react";
import { useTheme } from "../theme/ThemeProvider";
import { Kbd, useFocusTrap } from "../ui";
import { nodeIcons } from "./workflowHelpers";

const RECENT_STORAGE_KEY = "flowbridge-recent-commands";

function readRecentIds() {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(RECENT_STORAGE_KEY) || "[]");
    return Array.isArray(parsed) ? parsed.slice(0, 4) : [];
  } catch {
    return [];
  }
}

function writeRecentIds(ids) {
  try {
    window.localStorage.setItem(RECENT_STORAGE_KEY, JSON.stringify(ids.slice(0, 4)));
  } catch {
    // ignore storage errors
  }
}

export function CommandPalette({
  open,
  onClose,
  groups = [],
  canExport = false,
  onAddNode,
  onSave,
  onRun,
  onTidy,
  onBack,
  onOpenMcp,
  onExport,
  onOpenHistory,
  onOpenShortcuts,
}) {
  const { toggleTheme, resolvedTheme } = useTheme();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [recentIds, setRecentIds] = useState(readRecentIds);
  const inputRef = useRef(null);
  const dialogRef = useRef(null);
  useFocusTrap(dialogRef, open);

  useEffect(() => {
    if (!open) return undefined;
    const frame = window.requestAnimationFrame(() => inputRef.current?.focus());
    return () => window.cancelAnimationFrame(frame);
  }, [open]);

  const allItems = useMemo(() => {
    const actionItems = [
      {
        id: "action:save",
        group: "Actions",
        label: "Save workflow",
        subtitle: "Persist current graph changes",
        shortcut: "⌘S",
        Icon: Save,
        run: onSave,
      },
      {
        id: "action:run",
        group: "Actions",
        label: "Run workflow",
        subtitle: "Save and queue a new execution",
        shortcut: "⌘↵",
        Icon: Play,
        run: onRun,
      },
      {
        id: "action:tidy",
        group: "Actions",
        label: "Tidy up layout",
        subtitle: "Auto-arrange nodes left to right",
        Icon: Sparkles,
        run: onTidy,
      },
      {
        id: "action:theme",
        group: "Actions",
        label: `Switch to ${resolvedTheme === "dark" ? "light" : "dark"} theme`,
        subtitle: "Toggle light / dark appearance",
        Icon: SunMoon,
        run: toggleTheme,
      },
      {
        id: "action:mcp",
        group: "Actions",
        label: "Open MCP servers",
        subtitle: "Connect or refresh Model Context Protocol tools",
        Icon: PlugZap,
        run: onOpenMcp,
      },
      {
        id: "action:workflows",
        group: "Actions",
        label: "Go to workflows",
        subtitle: "Return to the workflows dashboard",
        Icon: ArrowLeft,
        run: onBack,
      },
    ];

    if (canExport && onExport) {
      actionItems.push({
        id: "action:export",
        group: "Actions",
        label: "Export workflow JSON",
        subtitle: "Download a portable FlowBridge file",
        Icon: Download,
        run: onExport,
      });
    }
    if (canExport && onOpenHistory) {
      actionItems.push({
        id: "action:history",
        group: "Actions",
        label: "Open run history",
        subtitle: "Inspect previous executions for this workflow",
        Icon: Clock3,
        run: onOpenHistory,
      });
    }
    if (onOpenShortcuts) {
      actionItems.push({
        id: "action:shortcuts",
        group: "Actions",
        label: "Keyboard shortcuts",
        subtitle: "View editor hotkeys",
        shortcut: "?",
        Icon: Keyboard,
        run: onOpenShortcuts,
      });
    }

    const nodeItems = [];
    for (const group of groups) {
      for (const spec of group.entries) {
        nodeItems.push({
          id: `node:${spec.type}`,
          group: "Add node",
          label: `Add ${spec.label}`,
          subtitle: spec.description,
          Icon: nodeIcons[spec.type] ?? Sparkles,
          run: () => onAddNode?.(spec),
        });
      }
    }

    return [...actionItems, ...nodeItems];
  }, [
    groups,
    canExport,
    resolvedTheme,
    toggleTheme,
    onAddNode,
    onSave,
    onRun,
    onTidy,
    onBack,
    onOpenMcp,
    onExport,
    onOpenHistory,
    onOpenShortcuts,
  ]);

  const sections = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) {
      const byId = new Map(allItems.map((item) => [item.id, item]));
      const recent = recentIds.map((id) => byId.get(id)).filter(Boolean);
      const result = [];
      if (recent.length > 0) {
        result.push({ title: "Recent", items: recent });
      }
      const actions = allItems.filter((item) => item.group === "Actions");
      const nodes = allItems.filter((item) => item.group === "Add node");
      if (actions.length) result.push({ title: "Actions", items: actions });
      if (nodes.length) result.push({ title: "Add node", items: nodes });
      return result;
    }

    const matched = allItems.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        (item.subtitle || "").toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
    const byGroup = new Map();
    for (const item of matched) {
      if (!byGroup.has(item.group)) byGroup.set(item.group, []);
      byGroup.get(item.group).push(item);
    }
    return [...byGroup.entries()].map(([title, items]) => ({ title, items }));
  }, [allItems, query, recentIds]);

  const flatItems = useMemo(() => sections.flatMap((section) => section.items), [sections]);
  const safeIndex = flatItems.length > 0 ? Math.min(activeIndex, flatItems.length - 1) : 0;

  function executeItem(item) {
    if (!item) return;
    const nextRecent = [item.id, ...recentIds.filter((id) => id !== item.id)].slice(0, 4);
    setRecentIds(nextRecent);
    writeRecentIds(nextRecent);
    setQuery("");
    setActiveIndex(0);
    onClose();
    item.run?.();
  }

  function handleClose() {
    setQuery("");
    setActiveIndex(0);
    onClose();
  }

  function handleKeyDown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      handleClose();
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (flatItems.length) setActiveIndex((current) => (current + 1) % flatItems.length);
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (flatItems.length) {
        setActiveIndex((current) => (current - 1 + flatItems.length) % flatItems.length);
      }
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      executeItem(flatItems[safeIndex]);
    }
  }

  if (!open) return null;

  let runningIdx = 0;

  return (
    <div
      className="palette-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) handleClose();
      }}
    >
      <div
        ref={dialogRef}
        className="palette-card"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onKeyDown={handleKeyDown}
      >
        <div className="palette-search-row">
          <Search size={16} className="palette-search-icon" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls="fb-palette-listbox"
            aria-activedescendant={flatItems[safeIndex] ? `cmd-${safeIndex}` : undefined}
            aria-label="Search commands and nodes"
            placeholder="Type a command or search nodes…"
            className="palette-input"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActiveIndex(0);
            }}
          />
          <Kbd>Esc</Kbd>
        </div>

        <div id="fb-palette-listbox" className="palette-list" role="listbox" aria-label="Commands">
          {flatItems.length === 0 ? (
            <div className="palette-empty">No commands match &ldquo;{query}&rdquo;</div>
          ) : (
            sections.map((section) => (
              <div className="palette-section" key={section.title}>
                <div className="palette-section-title">{section.title}</div>
                {section.items.map((item) => {
                  const idx = runningIdx++;
                  const isActive = idx === safeIndex;
                  const ItemIcon = item.Icon;
                  return (
                    <button
                      key={`${section.title}:${item.id}`}
                      id={`cmd-${idx}`}
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      className={`palette-item ${isActive ? "is-active" : ""}`}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => executeItem(item)}
                    >
                      <span className="palette-item-icon" aria-hidden="true">
                        <ItemIcon size={15} />
                      </span>
                      <span className="palette-item-copy">
                        <strong>{item.label}</strong>
                        {item.subtitle && <small>{item.subtitle}</small>}
                      </span>
                      {item.shortcut && <Kbd>{item.shortcut}</Kbd>}
                    </button>
                  );
                })}
              </div>
            ))
          )}
        </div>

        <div className="palette-footer">
          <span><Kbd>↑</Kbd><Kbd>↓</Kbd> Navigate</span>
          <span><Kbd>↵</Kbd> Run</span>
          <span><Kbd>Esc</Kbd> Close</span>
        </div>
      </div>
    </div>
  );
}
