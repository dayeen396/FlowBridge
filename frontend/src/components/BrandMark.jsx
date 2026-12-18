export function BrandMark({ size = 30, className = "" }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className={`fb-brand-svg ${className}`.trim()}
    >
      <defs>
        <linearGradient id="fb-mark-grad" x1="2" y1="2" x2="30" y2="30" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#8F74FF" />
          <stop offset="100%" stopColor="#5B3BE8" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="9" fill="url(#fb-mark-grad)" />
      <path
        d="M9.5 21.5C9.5 16.5 13.5 15.5 16 15.5C18.5 15.5 22.5 14.5 22.5 10.5"
        stroke="white"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <circle cx="9.5" cy="21.5" r="2.6" fill="white" />
      <circle cx="22.5" cy="10.5" r="2.6" fill="white" />
      <circle cx="16" cy="15.5" r="2" fill="#2DD4BF" />
    </svg>
  );
}
