import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { HttpApi } from "./adapters/httpApi";
import { SessionSecrets } from "./adapters/sessionSecrets";
import { App } from "./App";
import { ChangeFeed } from "./live/changeFeed";
import type { Services } from "./live/services";
import "./styles/tokens.css";
import "./styles/app.css";

const services: Services = {
  api: new HttpApi(window.fetch.bind(window)),
  secrets: new SessionSecrets(window.sessionStorage),
  changes: new ChangeFeed(() => new EventSource("/api/events")),
};

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App services={services} />
    </BrowserRouter>
  </StrictMode>,
);
