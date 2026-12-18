import { useEffect, useRef, useState } from "react";
import { ChevronRight, CircleHelp, LogOut } from "lucide-react";
import { BrandMark } from "./BrandMark";
import { ThemeToggle } from "./ThemeToggle";

export function UserMenu({ user, onLogout, onOpenGuide }) {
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

  if (!user) return null;
  const displayName = user.name || user.login;
  const initial = displayName.slice(0, 1).toUpperCase();

  return (
    <div ref={rootRef} className="fb-menu-anchor">
      <button
        type="button"
        className="fb-avatar-trigger"
        aria-label="Account menu"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        {user.avatar_url ? (
          <img src={user.avatar_url} alt="" className="fb-avatar-img" />
        ) : (
          <span className="fb-avatar-fallback" aria-hidden="true">{initial}</span>
        )}
        <span className="fb-avatar-name">{displayName}</span>
      </button>
      {open && (
        <div className="fb-popover-menu fb-popover-menu--wide" role="menu" aria-label="Account">
          <div className="fb-popover-profile">
            <strong>{displayName}</strong>
            <span>@{user.login}</span>
          </div>
          <div className="fb-popover-divider" />
          {onOpenGuide && (
            <button
              type="button"
              role="menuitem"
              className="fb-popover-item"
              onClick={() => {
                setOpen(false);
                onOpenGuide();
              }}
            >
              <CircleHelp size={15} aria-hidden="true" />
              <span>Quick-start guide</span>
            </button>
          )}
          <button
            type="button"
            role="menuitem"
            className="fb-popover-item fb-popover-item--danger"
            onClick={() => {
              setOpen(false);
              onLogout?.();
            }}
          >
            <LogOut size={15} aria-hidden="true" />
            <span>Sign out</span>
          </button>
        </div>
      )}
    </div>
  );
}

export function AppTopbar({
  breadcrumbs = [],
  center,
  actions,
  user,
  onLogout,
  onOpenGuide,
  onNavigateHome,
  className = "",
}) {
  return (
    <header className={`fb-topbar ${className}`.trim()}>
      <div className="fb-topbar-left">
        <a
          href="#/"
          className="fb-brand-link"
          onClick={(event) => {
            if (onNavigateHome) {
              event.preventDefault();
              onNavigateHome();
            }
          }}
        >
          <BrandMark size={28} />
          <span className="fb-brand-text">
            Flow<span>Bridge</span>
          </span>
        </a>
        {breadcrumbs.length > 0 && (
          <nav className="fb-breadcrumbs" aria-label="Breadcrumb">
            {breadcrumbs.map((crumb, index) => (
              <span className="fb-breadcrumb-item" key={`${crumb.label}-${index}`}>
                <ChevronRight size={14} className="fb-breadcrumb-sep" aria-hidden="true" />
                {crumb.onClick ? (
                  <button type="button" className="fb-breadcrumb-btn" onClick={crumb.onClick}>
                    {crumb.label}
                  </button>
                ) : (
                  <span className={index === breadcrumbs.length - 1 ? "fb-breadcrumb-current" : ""}>
                    {crumb.label}
                  </span>
                )}
              </span>
            ))}
          </nav>
        )}
      </div>
      {center && <div className="fb-topbar-center">{center}</div>}
      <div className="fb-topbar-right">
        {actions}
        <ThemeToggle />
        <UserMenu user={user} onLogout={onLogout} onOpenGuide={onOpenGuide} />
      </div>
    </header>
  );
}
