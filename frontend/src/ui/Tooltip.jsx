import { Kbd } from "./Kbd";

export function Tooltip({ label, shortcut, side = "top", className = "", children }) {
  if (!label) return children;
  return (
    <span className={`ui-tooltip-wrap ${className}`.trim()}>
      {children}
      <span role="tooltip" className={`ui-tooltip ui-tooltip--${side}`}>
        <span>{label}</span>
        {shortcut && <Kbd>{shortcut}</Kbd>}
      </span>
    </span>
  );
}
