import type { ReactNode } from "react";
import type { Reading } from "../live/liveReading";

interface Props<T> {
  reading: Reading<T> & { retry(): void };
  children: (data: T) => ReactNode;
  /** What is read, where a page has more than one such part. */
  about?: string;
}

/** The loading and error states around data that is read. */
export function Loaded<T>({ reading, children, about }: Props<T>) {
  const { data, failed, retry } = reading;
  return (
    <>
      {failed && (
        <div className="notice notice-error" role="alert">
          <p>{data === null ? "Could not load." : "Could not update. This may be out of date."}</p>
          <button
            type="button"
            aria-label={about === undefined ? undefined : `Try again: ${about}`}
            onClick={retry}
          >
            Try again
          </button>
        </div>
      )}
      {data !== null ? children(data) : !failed && <p>Loading…</p>}
    </>
  );
}
