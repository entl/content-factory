import { useEffect, useState, useSyncExternalStore } from "react";
import { LiveReading } from "./liveReading";
import { useServices } from "./services";

/** Reads for as long as the page is shown. `read` is taken from the first render. */
export function useLiveReading<T>(read: () => Promise<T>) {
  const { changes } = useServices();
  const [reading] = useState(() => new LiveReading(read));
  const state = useSyncExternalStore(reading.watch, reading.state);
  useEffect(() => {
    reading.readNow();
    return changes.subscribe({
      changed: () => reading.changed(),
      reconnected: () => reading.readNow(),
    });
  }, [changes, reading]);
  return { ...state, retry: () => reading.retry(), readNow: () => reading.readNow() };
}
