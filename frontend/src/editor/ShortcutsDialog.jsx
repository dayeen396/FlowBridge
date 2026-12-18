import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { IconButton, Kbd, useFocusTrap } from "../ui";

const SHORTCUT_GROUPS = [
  {
    title: "Workflow",
    items: [
      { keys: ["⌘", "S"], desc: "Save workflow" },
      { keys: ["⌘", "↵"], desc: "Run workflow" },
      { keys: ["⌘", "K"], desc: "Open command palette" },
      { keys: ["?"], desc: "Toggle keyboard shortcuts" },
    ],
  },
  {
    title: "Canvas & Nodes",
    items: [
      { keys: ["/"], desc: "Focus node library search" },
      { keys: ["⌘", "D"], desc: "Duplicate selected node" },
      { keys: ["Del"], desc: "Delete selected node or edge" },
      { keys: ["⌘", "Z"], desc: "Undo graph change" },
      { keys: ["⌘", "Y"], desc: "Redo graph change" },
    ],
  },
];

export function ShortcutsDialog({ open, onClose }) {
  const dialogRef = useRef(null);
  useFocusTrap(dialogRef, open);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="dialog-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div ref={dialogRef} className="dialog-card shortcuts-dialog" role="dialog" aria-modal="true" aria-label="Keyboard shortcuts">
        <div className="dialog-heading">
          <div>
            <span className="panel-kicker">HOTKEYS</span>
            <h2>Keyboard shortcuts</h2>
          </div>
          <IconButton size="sm" variant="ghost" aria-label="Close shortcuts" onClick={onClose}>
            <X size={16} />
          </IconButton>
        </div>

        <div className="shortcuts-grid">
          {SHORTCUT_GROUPS.map((group) => (
            <section className="shortcuts-group" key={group.title}>
              <h3>{group.title}</h3>
              {group.items.map((item) => (
                <div className="shortcut-row" key={item.desc}>
                  <span>{item.desc}</span>
                  <span className="shortcut-keys">
                    {item.keys.map((key) => (
                      <Kbd key={key}>{key}</Kbd>
                    ))}
                  </span>
                </div>
              ))}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
