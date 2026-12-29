import { WifiOff } from "lucide-react";
import { useSyncExternalStore } from "react";
import { useServices } from "../live/services";
import { Notice } from "./Notice";

export function ConnectionNotice() {
  const { changes } = useServices();
  const connection = useSyncExternalStore(changes.watchConnection, changes.connection);
  // The region stays, so that screen readers hear what appears in it.
  return (
    <div role="status">
      {connection === "lost" && (
        <Notice tone="warning" icon={WifiOff} className="mb-4">
          <p>Disconnected, reconnecting</p>
        </Notice>
      )}
      {connection === "restored" && <p className="sr-only">Connected again</p>}
    </div>
  );
}
