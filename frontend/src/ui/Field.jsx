import { forwardRef } from "react";

export const Input = forwardRef(function Input(
  { size = "md", mono = false, error = false, className = "", ...rest },
  ref,
) {
  return (
    <input
      ref={ref}
      className={`ui-input ${size === "sm" ? "ui-input--sm" : ""} ${mono ? "ui-input--mono" : ""} ${error ? "ui-input--error" : ""} ${className}`.trim()}
      {...rest}
    />
  );
});

export const Textarea = forwardRef(function Textarea(
  { mono = false, error = false, className = "", ...rest },
  ref,
) {
  return (
    <textarea
      ref={ref}
      className={`ui-textarea ${mono ? "ui-textarea--mono" : ""} ${error ? "ui-textarea--error" : ""} ${className}`.trim()}
      {...rest}
    />
  );
});

export const Select = forwardRef(function Select(
  { size = "md", error = false, className = "", children, ...rest },
  ref,
) {
  return (
    <select
      ref={ref}
      className={`ui-select ${size === "sm" ? "ui-select--sm" : ""} ${error ? "ui-select--error" : ""} ${className}`.trim()}
      {...rest}
    >
      {children}
    </select>
  );
});
