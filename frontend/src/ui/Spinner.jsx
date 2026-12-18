import { LoaderCircle } from "lucide-react";

export function Spinner({ size = 16, label, className = "" }) {
  return (
    <span className={`inline-flex ${className}`.trim()} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <LoaderCircle size={size} className="ui-spinner" aria-hidden="true" />
      {label ? <span>{label}</span> : <span className="sr-only">Loading</span>}
    </span>
  );
}
