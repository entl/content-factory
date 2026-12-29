/**
 * The dev server's side of the API's access rules. The proxy has to rewrite
 * `Host` and `Origin`, so the rules are applied here, before anything is passed
 * on.
 */
import type { IncomingMessage, ServerResponse } from "node:http";
import type { Plugin, ProxyOptions } from "vite";

const OWN_NAMES = ["127.0.0.1", "localhost"];

/** The API's rules for a foreign page, with the dev server's own port. */
export function isOwnRequest(headers: NodeJS.Dict<string[]>, port: number): boolean {
  const hosts = OWN_NAMES.map((name) => `${name}:${port}`);
  const origins = hosts.map((host) => `http://${host}`);
  const [host, ...otherHosts] = headers["host"] ?? [];
  return (
    host !== undefined &&
    otherHosts.length === 0 &&
    hosts.includes(host) &&
    (headers["origin"] ?? []).every((origin) => origins.includes(origin)) &&
    (headers["sec-fetch-site"] ?? []).every((site) => site === "same-origin" || site === "none")
  );
}

export function refuseForeign(
  request: IncomingMessage,
  response: ServerResponse,
  next: () => void,
): void {
  const port = request.socket.localPort;
  if (port !== undefined && isOwnRequest(request.headersDistinct, port)) {
    next();
    return;
  }
  response.statusCode = 403;
  response.setHeader("Content-Type", "application/json");
  response.end(JSON.stringify({ detail: "refused" }));
}

export function ownOriginOnly(): Plugin {
  return {
    name: "own-origin-only",
    // Added here, it runs before the proxy.
    configureServer(server) {
      server.middlewares.use(refuseForeign);
    },
  };
}

/**
 * Ends each side of a passed-on answer with the other, which the proxy does not:
 * an event stream would look alive after the API died, and stay open after the
 * browser left.
 */
export function endTogether(
  answer: Pick<IncomingMessage, "complete" | "on" | "destroy">,
  response: Pick<ServerResponse, "writableFinished" | "on" | "destroy">,
): void {
  answer.on("close", () => {
    if (!answer.complete) response.destroy();
  });
  response.on("close", () => {
    if (!response.writableFinished) answer.destroy();
  });
}

/** Passes `/api`, the event stream included, to the API on this PC. */
export function apiProxy(apiPort: string): Record<string, ProxyOptions> {
  const target = `http://127.0.0.1:${apiPort}`;
  return {
    "^/api(/|\\?|$)": {
      target,
      changeOrigin: true, // sets `Host`
      configure(proxy) {
        proxy.on("proxyReq", (forwarded, request) => {
          if (request.headers.origin !== undefined) forwarded.setHeader("Origin", target);
        });
        proxy.on("proxyRes", (answer, _request, response) => endTogether(answer, response));
      },
    },
  };
}
