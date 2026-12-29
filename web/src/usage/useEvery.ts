import { useEffect, useRef } from "react";

/** Calls `action` again and again while the component is shown. */
export function useEvery(milliseconds: number, action: () => void): void {
  const latest = useRef(action);
  useEffect(() => {
    latest.current = action;
  });
  useEffect(() => {
    const timer = setInterval(() => latest.current(), milliseconds);
    return () => clearInterval(timer);
  }, [milliseconds]);
}
