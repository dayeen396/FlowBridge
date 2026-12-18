import React from "react";
import { createRoot } from "react-dom/client";
import "./styles/tokens.css";
import "@fontsource-variable/inter";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "@fontsource/jetbrains-mono/600.css";
import "./styles/base.css";
import "./ui/ui.css";
import "@xyflow/react/dist/style.css";
import "./styles/components.css";
import "./styles/layout.css";
import "./styles/editor.css";
import "./styles/run-page.css";
import "./styles/dialogs.css";
import App from "./App";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
