import { ArrowUpRight, GitBranch, Globe2, PlugZap, Radio, ShieldCheck } from "lucide-react";
import { getErrorMessage } from "../api";
import { Spinner } from "../ui";
import { BrandMark } from "./BrandMark";
import { ThemeToggle } from "./ThemeToggle";

function GitHubMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 .9a11.1 11.1 0 0 0-3.51 21.63c.56.1.76-.24.76-.54v-2.1c-3.1.68-3.76-1.32-3.76-1.32-.5-1.29-1.24-1.64-1.24-1.64-1.01-.7.08-.69.08-.69 1.12.08 1.71 1.15 1.71 1.15 1 1.7 2.61 1.21 3.25.93.1-.73.39-1.22.71-1.5-2.48-.28-5.09-1.24-5.09-5.52 0-1.22.44-2.22 1.15-3-.12-.28-.5-1.42.11-2.96 0 0 .94-.3 3.05 1.14a10.6 10.6 0 0 1 5.55 0c2.11-1.44 3.04-1.14 3.04-1.14.61 1.54.23 2.68.12 2.96.71.78 1.14 1.78 1.14 3.01 0 4.29-2.61 5.23-5.1 5.5.4.35.76 1.03.76 2.08v3.1c0 .3.2.65.77.54A11.1 11.1 0 0 0 12 .9Z"
      />
    </svg>
  );
}

function MiniWorkflowGraphic() {
  return (
    <div className="login-graph-stage" aria-hidden="true">
      <div className="login-graph-header">
        <span className="login-graph-dot" />
        <span className="login-graph-dot" />
        <span className="login-graph-dot" />
        <span className="login-graph-caption">order-triage.flow</span>
        <span className="login-graph-live">
          <span className="login-live-pulse" /> Running
        </span>
      </div>

      <div className="login-graph-canvas">
        <svg className="login-graph-edges" viewBox="0 0 520 300" fill="none" preserveAspectRatio="xMidYMid meet">
          <path d="M 148 150 C 184 150, 192 150, 222 150" className="login-edge-base" />
          <path d="M 148 150 C 184 150, 192 150, 222 150" className="login-edge-flow" />

          <path d="M 344 134 C 382 134, 384 86, 414 86" className="login-edge-base" />
          <path d="M 344 134 C 382 134, 384 86, 414 86" className="login-edge-flow login-edge-flow--true" />

          <path d="M 344 166 C 382 166, 384 214, 414 214" className="login-edge-base" />
          <path d="M 344 166 C 382 166, 384 214, 414 214" className="login-edge-flow login-edge-flow--muted" />
        </svg>

        <div className="login-mini-node login-mini-node--trigger">
          <span className="login-mini-icon cat-trigger"><Radio size={15} /></span>
          <div className="login-mini-copy">
            <strong>Webhook</strong>
            <span>POST /orders</span>
          </div>
          <span className="login-mini-handle login-mini-handle--out" />
        </div>

        <div className="login-mini-node login-mini-node--logic">
          <span className="login-mini-handle login-mini-handle--in" />
          <span className="login-mini-icon cat-logic"><GitBranch size={15} /></span>
          <div className="login-mini-copy">
            <strong>High Value?</strong>
            <span>amount &ge; 500</span>
          </div>
          <span className="login-mini-handle login-mini-handle--out-top" />
          <span className="login-mini-handle login-mini-handle--out-bot" />
        </div>

        <div className="login-mini-node login-mini-node--mcp">
          <span className="login-mini-handle login-mini-handle--in" />
          <span className="login-mini-icon cat-integration"><PlugZap size={15} /></span>
          <div className="login-mini-copy">
            <strong>Risk MCP</strong>
            <span>score_order</span>
          </div>
        </div>

        <div className="login-mini-node login-mini-node--action">
          <span className="login-mini-handle login-mini-handle--in" />
          <span className="login-mini-icon cat-action"><Globe2 size={15} /></span>
          <div className="login-mini-copy">
            <strong>Archive API</strong>
            <span>POST /archive</span>
          </div>
        </div>
      </div>

      <div className="login-graph-footer">
        <span>4 steps connected</span>
        <span>Deterministic · Auditable</span>
      </div>
    </div>
  );
}

export function LoginScreen({ loading, error }) {
  const unavailable = error && error.status !== 401;

  return (
    <main className="login-hero">
      <div className="login-hero-topbar">
        <div className="fb-brand-link">
          <BrandMark size={30} />
          <span className="fb-brand-text">
            Flow<span>Bridge</span>
          </span>
        </div>
        <ThemeToggle />
      </div>

      <div className="login-hero-grid">
        <section className="login-hero-copy">
          <span className="login-kicker">VISUAL WORKFLOW AUTOMATION</span>
          <h1>
            Build workflows with
            <br />
            <span>clarity and control.</span>
          </h1>
          <div className="login-pitch">
            <p>Wire triggers, HTTP APIs, branching logic, and MCP tools on one calm canvas.</p>
            <p>Run reliably in the background with retries, live step inspection, and full logs.</p>
            <p>Self-hosted on your own server — credentials encrypted, zero external lock-in.</p>
          </div>

          <div className="login-cta-area">
            {loading ? (
              <div className="login-loading-box">
                <Spinner size={16} label="Checking your workspace…" />
              </div>
            ) : (
              <a className="login-github-btn" href="/api/auth/github/login">
                <GitHubMark />
                <span>Sign in with GitHub</span>
                <ArrowUpRight size={16} aria-hidden="true" />
              </a>
            )}

            {unavailable && (
              <div className="login-alert" role="alert">
                {getErrorMessage(error)}
              </div>
            )}

            <div className="login-trust">
              <ShieldCheck size={15} aria-hidden="true" />
              <span>Self-hosted session · Your workflows stay on your infrastructure</span>
            </div>
          </div>
        </section>

        <section className="login-hero-visual">
          <MiniWorkflowGraphic />
        </section>
      </div>
    </main>
  );
}
