export function Skeleton({ width = "100%", height = 16, radius, lines = 1, className = "" }) {
  if (lines > 1) {
    return (
      <div className={`ui-skeleton-stack ${className}`.trim()} aria-hidden="true">
        {Array.from({ length: lines }).map((_, idx) => (
          <span
            key={idx}
            className="ui-skeleton"
            style={{
              width: idx === lines - 1 ? "72%" : width,
              height,
              borderRadius: radius,
            }}
          />
        ))}
      </div>
    );
  }
  return (
    <span
      aria-hidden="true"
      className={`ui-skeleton ${className}`.trim()}
      style={{ width, height, borderRadius: radius }}
    />
  );
}
