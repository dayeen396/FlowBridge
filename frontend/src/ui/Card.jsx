export function Card({
  as = "div",
  padded = false,
  interactive = false,
  className = "",
  children,
  ...rest
}) {
  const Tag = as;
  return (
    <Tag
      className={`ui-card ${padded ? "ui-card--padded" : ""} ${interactive ? "ui-card--interactive" : ""} ${className}`.trim()}
      {...rest}
    >
      {children}
    </Tag>
  );
}
