import { useEffect, useRef, useState } from "react";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "../theme/ThemeProvider";
import { IconButton } from "../ui";

const OPTIONS = [
  { value: "light", label: "Light", Icon: Sun },
  { value: "dark", label: "Dark", Icon: Moon },
  { value: "system", label: "System", Icon: Monitor },
];

export function ThemeToggle({ className = "" }) {
  const { mode, resolvedTheme, setMode } = useTheme();
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (event) => {
      if (rootRef.current && !rootRef.current.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const ActiveIcon = mode === "system" ? Monitor : resolvedTheme === "dark" ? Moon : Sun;

  return (
    <div ref={rootRef} className={`fb-menu-anchor ${className}`.trim()}>
      <IconButton
        variant="ghost"
        size="sm"
        aria-label="Theme"
        aria-haspopup="menu"
        aria-expanded={open}
        title={`Theme: ${mode}`}
        onClick={() => setOpen((current) => !current)}
      >
        <ActiveIcon size={16} />
      </IconButton>
      {open && (
        <div className="fb-popover-menu" role="menu" aria-label="Choose theme">
          {OPTIONS.map(({ value, label, Icon }) => {
            const active = mode === value;
            return (
              <button
                key={value}
                type="button"
                role="menuitemradio"
                aria-checked={active}
                className={`fb-popover-item ${active ? "is-active" : ""}`}
                onClick={() => {
                  setMode(value);
                  setOpen(false);
                }}
              >
                <Icon size={15} aria-hidden="true" />
                <span>{label}</span>
                {active && <Check size={14} className="fb-popover-check" aria-hidden="true" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
