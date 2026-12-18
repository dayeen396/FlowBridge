import { lazy, Suspense, useEffect, useState } from "react";
import { apiRequest } from "./api";
import { HomePage } from "./components/HomePage";
import { LoginScreen } from "./components/LoginScreen";
import { ThemeProvider } from "./theme/ThemeProvider";
import { Spinner, ToastProvider } from "./ui";

const WorkflowEditor = lazy(() => import("./WorkflowEditor"));
const RunPage = lazy(() => import("./RunPage"));

function routeFromHash() {
  const segments = window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (segments[0] === "editor" && segments[1]) {
    return { page: "editor", workflowId: segments[1] };
  }
  if (segments[0] === "runs" && segments[1]) {
    return { page: "run", executionId: segments[1], workflowId: segments[2] ?? "" };
  }
  return { page: "home" };
}

function PageFallback() {
  return (
    <div className="center-state">
      <Spinner size={20} label="Loading…" />
    </div>
  );
}

function AppShell() {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authError, setAuthError] = useState(null);
  const [route, setRoute] = useState(routeFromHash);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const changeRoute = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", changeRoute);
    return () => window.removeEventListener("hashchange", changeRoute);
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest("/me")
      .then((currentUser) => { if (active) setUser(currentUser); })
      .catch((error) => { if (active) setAuthError(error); })
      .finally(() => { if (active) setAuthLoading(false); });
    return () => { active = false; };
  }, []);

  function navigate(hash) {
    window.location.hash = hash;
  }

  async function logout() {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
      setAuthError(null);
    } catch (error) {
      setAuthError(error);
    }
    setUser(null);
    navigate("/");
  }

  if (authLoading) {
    return <LoginScreen loading error={authError} />;
  }
  if (!user) return <LoginScreen loading={false} error={authError} />;

  if (route.page === "editor") {
    return (
      <Suspense fallback={<PageFallback />}>
        <WorkflowEditor
          key={route.workflowId}
          workflowId={route.workflowId}
          user={user}
          onLogout={logout}
          onBack={() => { setRefreshKey((value) => value + 1); navigate("/"); }}
          onWorkflowSaved={(id) => { setRefreshKey((value) => value + 1); navigate(`/editor/${id}`); }}
          onOpenRun={(executionId, workflowId) => navigate(`/runs/${executionId}/${workflowId}`)}
        />
      </Suspense>
    );
  }
  if (route.page === "run") {
    return (
      <Suspense fallback={<PageFallback />}>
        <RunPage
          executionId={route.executionId}
          user={user}
          onLogout={logout}
          onBack={() => navigate(route.workflowId ? `/editor/${route.workflowId}` : "/")}
          onOpenWorkflow={(workflowId) => workflowId && navigate(`/editor/${workflowId}`)}
        />
      </Suspense>
    );
  }
  return (
    <HomePage
      user={user}
      refreshKey={refreshKey}
      onCreate={() => navigate("/editor/new")}
      onOpen={(id) => navigate(`/editor/${id}`)}
      onLogout={logout}
    />
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AppShell />
      </ToastProvider>
    </ThemeProvider>
  );
}
