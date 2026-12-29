/**
 * Runs something only while the page is shown. A browser keeps a left page for
 * "back", with its event stream open, and allows one server only six
 * connections: without this the seventh page load hangs.
 */
export function whileShown(start: () => () => void, page: Window): () => void {
  let stop: (() => void) | null = start();
  const hide = () => {
    stop?.();
    stop = null;
  };
  const show = () => {
    stop ??= start();
  };
  page.addEventListener("pagehide", hide);
  page.addEventListener("pageshow", show);
  return () => {
    page.removeEventListener("pagehide", hide);
    page.removeEventListener("pageshow", show);
    hide();
  };
}
