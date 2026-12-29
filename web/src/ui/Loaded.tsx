import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import type { Reading } from "../live/liveReading";
import { Hint } from "./Hint";
import { Notice } from "./Notice";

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
        <Notice tone="error" role="alert">
          <p>{data === null ? "Could not load." : "Could not update. This may be out of date."}</p>
          <Button
            type="button"
            variant="outline"
            aria-label={about === undefined ? undefined : `Try again: ${about}`}
            onClick={retry}
          >
            Try again
          </Button>
        </Notice>
      )}
      {data !== null ? children(data) : !failed && <Hint>Loading…</Hint>}
    </>
  );
}
