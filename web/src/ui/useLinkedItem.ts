import { useEffect, useRef } from "react";
import { useLocation } from "react-router";

/** The props of an element that a link with its `id` as hash scrolls to and focuses. */
export function useLinkedItem<E extends HTMLElement>(id: string) {
  const linked = useLocation().hash === `#${id}`;
  const ref = useRef<E>(null);
  useEffect(() => {
    if (linked) ref.current?.focus();
  }, [linked]);
  return { id, ref, tabIndex: linked ? -1 : undefined };
}
