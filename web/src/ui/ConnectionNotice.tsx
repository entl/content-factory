import { useSyncExternalStore } from "react";
import { useServices } from "../live/services";

export function ConnectionNotice() {
  const { changes } = useServices();
  const connection = useSyncExternalStore(changes.watchConnection, changes.connection);
  // The region stays, so that screen readers hear what appears in it.
  return (
    <div role="status">
      {connection === "lost" && <p className="notice">Disconnected, reconnecting</p>}
      {connection === "restored" && <p className="visually-hidden">Connected again</p>}
    </div>
  );
}
