export function Kbd({ children, className = "" }) {
  return <kbd className={`ui-kbd ${className}`.trim()}>{children}</kbd>;
}
