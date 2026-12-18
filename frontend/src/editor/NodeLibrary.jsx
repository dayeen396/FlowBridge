import { memo, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, CircleHelp, GripVertical, Search, X } from "lucide-react";
import { IconButton, Input, Kbd } from "../ui";
import { getCategoryTone } from "../WorkflowNode";
import { nodeIcons } from "./workflowHelpers";

const CATEGORY_LABELS = {
  trigger: "Triggers",
  logic: "Logic",
  data: "Data",
  action: "Actions",
  integration: "Integrations & MCP",
};

export const NodeLibrary = memo(function NodeLibrary({
  groups,
  onAddNode,
  onStartDrag,
  onEndDrag,
  onCloseMobile,
  isMobile = false,
}) {
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState({});
  const searchRef = useRef(null);

  useEffect(() => {
    if (isMobile) return undefined;
    const onKeyDown = (event) => {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;
      const tag = event.target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.target?.isContentEditable) {
        return;
      }
      event.preventDefault();
      searchRef.current?.focus();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isMobile]);

  const filteredGroups = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return groups;
    return groups
      .map((group) => ({
        ...group,
        entries: group.entries.filter(
          (spec) =>
            spec.label.toLowerCase().includes(q) ||
            spec.type.toLowerCase().includes(q) ||
            (spec.description || "").toLowerCase().includes(q) ||
            group.category.toLowerCase().includes(q),
        ),
      }))
      .filter((group) => group.entries.length > 0);
  }, [groups, query]);

  const totalMatches = filteredGroups.reduce((acc, g) => acc + g.entries.length, 0);

  function toggleGroup(category) {
    setCollapsed((current) => ({ ...current, [category]: !current[category] }));
  }

  return (
    <div className="nl-container">
      <div className="nl-header">
        <div>
          <span className="panel-kicker">NODES</span>
          <h2>Node library</h2>
        </div>
        {onCloseMobile && (
          <IconButton
            size="sm"
            variant="ghost"
            aria-label={isMobile ? "Close node picker" : "Close node library"}
            className={isMobile ? "" : "mobile-library-close"}
            onClick={onCloseMobile}
          >
            <X size={16} />
          </IconButton>
        )}
      </div>

      <div className="nl-search-box">
        <Search size={14} className="nl-search-icon" aria-hidden="true" />
        <Input
          ref={searchRef}
          size="sm"
          aria-label="Search nodes"
          placeholder="Search nodes…"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="nl-search-input"
        />
        {query ? (
          <button
            type="button"
            className="nl-search-clear"
            aria-label="Clear node search"
            onClick={() => setQuery("")}
          >
            <X size={13} />
          </button>
        ) : (
          !isMobile && <Kbd className="nl-search-kbd">/</Kbd>
        )}
      </div>

      <div className="nl-groups">
        {totalMatches === 0 ? (
          <div className="nl-empty">
            <p>No nodes match &ldquo;{query}&rdquo;</p>
            <button type="button" className="nl-clear-link" onClick={() => setQuery("")}>
              Reset search
            </button>
          </div>
        ) : (
          filteredGroups.map((group) => {
            const isCollapsed = !query && Boolean(collapsed[group.category]);
            const label = CATEGORY_LABELS[group.category] ?? group.category;
            return (
              <section className="nl-group" key={group.category}>
                <button
                  type="button"
                  className="nl-group-toggle"
                  aria-expanded={!isCollapsed}
                  onClick={() => toggleGroup(group.category)}
                >
                  {isCollapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
                  <span className={`nl-cat-dot tone-${group.category}`} aria-hidden="true" />
                  <span className="nl-group-title">{label}</span>
                  <span className="nl-group-count">{group.entries.length}</span>
                </button>
                {!isCollapsed && (
                  <div className="nl-group-list">
                    {group.entries.map((spec) => {
                      const Icon = nodeIcons[spec.type] ?? CircleHelp;
                      const tone = getCategoryTone(group.category, spec.type);
                      return (
                        <button
                          key={spec.type}
                          type="button"
                          className="nl-item"
                          draggable
                          onDragStart={(event) => {
                            event.dataTransfer.setData("application/flowbridge-node", spec.type);
                            event.dataTransfer.effectAllowed = "copy";
                            onStartDrag?.(spec);
                          }}
                          onDragEnd={() => onEndDrag?.()}
                          onClick={() => onAddNode(spec)}
                        >
                          <span className={`nl-item-icon tone-${tone}`} aria-hidden="true">
                            <Icon size={15} />
                          </span>
                          <span className="nl-item-text">
                            <strong>{spec.label}</strong>
                            <small>{spec.description}</small>
                          </span>
                          <GripVertical size={14} className="nl-drag-grip" aria-hidden="true" />
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>
            );
          })
        )}
      </div>

      <div className="nl-footer-tip">
        <CircleHelp size={14} aria-hidden="true" />
        <span>Drag onto canvas or click to add. Press <Kbd>/</Kbd> to search.</span>
      </div>
    </div>
  );
});
