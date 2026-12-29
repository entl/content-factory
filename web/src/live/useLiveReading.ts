import { useEffect, useState, useSyncExternalStore } from "react";
import { LiveReading } from "./liveReading";
import { useServices } from "./services";

/** Reads once when first shown. `read` is taken from the first render. */
export function useReading<T>(read: () => Promise<T>) {
  return useShownReading(useReader(read));
}

/** Reads for as long as the page is shown. `read` is taken from the first render. */
export function useLiveReading<T>(read: () => Promise<T>) {
  const { changes } = useServices();
  const reader = useReader(read);
  const shown = useShownReading(reader);
  useEffect(
    () =>
      changes.subscribe({
        changed: () => reader.changed(),
        reconnected: () => reader.readNow(),
      }),
    [changes, reader],
  );
  return shown;
}

function useReader<T>(read: () => Promise<T>): LiveReading<T> {
  const [reader] = useState(() => new LiveReading(read));
  return reader;
}

function useShownReading<T>(reader: LiveReading<T>) {
  const state = useSyncExternalStore(reader.watch, reader.state);
  useEffect(() => reader.readNow(), [reader]);
  return { ...state, retry: () => reader.retry(), readNow: () => reader.readNow() };
}
