import { forwardRef } from "react";
import { Spinner } from "./Spinner";

export const Button = forwardRef(function Button(
  {
    variant = "secondary",
    size = "md",
    loading = false,
    disabled = false,
    leftIcon,
    rightIcon,
    className = "",
    type = "button",
    children,
    ...rest
  },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`ui-btn ui-btn--${variant} ui-btn--${size} ${className}`.trim()}
      {...rest}
    >
      {loading ? <Spinner size={size === "sm" ? 13 : 15} /> : leftIcon}
      {children}
      {!loading && rightIcon}
    </button>
  );
});

export const IconButton = forwardRef(function IconButton(
  {
    variant = "ghost",
    size = "md",
    className = "",
    type = "button",
    children,
    ...rest
  },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={`ui-btn ui-btn--${variant} ui-btn--${size} ui-btn--icon ${className}`.trim()}
      {...rest}
    >
      {children}
    </button>
  );
});
