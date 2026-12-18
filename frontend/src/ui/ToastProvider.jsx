import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";

const ToastContext = createContext(null);

let nextToastId = 1;

function ToastIcon({ kind }) {
  if (kind === "success") return <CheckCircle2 size={16} className="ui-toast-icon ui-toast-icon--success" aria-hidden="true" />;
  if (kind === "error") return <AlertCircle size={16} className="ui-toast-icon ui-toast-icon--error" aria-hidden="true" />;
  return <Info size={16} className="ui-toast-icon ui-toast-icon--info" aria-hidden="true" />;
}

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const timersRef = useRef(new Map());

  const dismiss = useCallback((id) => {
    const timer = timersRef.current.get(id);
    if (timer) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((current) => current.filter((item) => item.id !== id));
  }, []);

  const push = useCallback(
    (input) => {
      const normalized = typeof input === "string" ? { kind: "info", text: input } : input;
      const id = `toast-${nextToastId++}`;
      const duration = normalized.duration ?? (normalized.kind === "error" ? 6500 : 4200);
      const entry = {
        id,
        kind: normalized.kind ?? "info",
        title: normalized.title ?? "",
        text: normalized.text ?? normalized.message ?? "",
      };
      setToasts((current) => [...current.slice(-4), entry]);
      if (duration > 0) {
        const timer = window.setTimeout(() => {
          timersRef.current.delete(id);
          setToasts((current) => current.filter((item) => item.id !== id));
        }, duration);
        timersRef.current.set(id, timer);
      }
      return id;
    },
    [],
  );

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) {
        window.clearTimeout(timer);
      }
      timers.clear();
    };
  }, []);

  const api = useMemo(
    () => ({
      push,
      dismiss,
      success: (text, opts = {}) => push({ ...opts, kind: "success", text }),
      error: (text, opts = {}) => push({ ...opts, kind: "error", text }),
      info: (text, opts = {}) => push({ ...opts, kind: "info", text }),
    }),
    [push, dismiss],
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="ui-toast-stack" aria-live="polite" aria-atomic="false">
        {toasts.map((item) => (
          <div
            key={item.id}
            className={`ui-toast ui-toast--${item.kind}`}
            role={item.kind === "error" ? "alert" : "status"}
          >
            <ToastIcon kind={item.kind} />
            <div className="ui-toast-body">
              {item.title && <strong className="ui-toast-title">{item.title}</strong>}
              <span className="ui-toast-text">{item.text}</span>
            </div>
            <button
              type="button"
              className="ui-toast-close"
              aria-label="Dismiss notification"
              onClick={() => dismiss(item.id)}
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function EnsureToastProvider({ children }) {
  const existing = useContext(ToastContext);
  if (existing) return children;
  return <ToastProvider>{children}</ToastProvider>;
}

const noopToast = {
  push: () => "",
  dismiss: () => {},
  success: () => "",
  error: () => "",
  info: () => "",
};

export function useToast() {
  return useContext(ToastContext) ?? noopToast;
}
