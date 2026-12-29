import { useState } from "react";
import { useServices } from "../live/services";

/** The tab's owner secret, as the form shows it. */
export function useOwnerSecret() {
  const { secrets } = useServices();
  const [secret, setSecret] = useState(() => secrets.load());
  return {
    secret,
    keep(next: string): void {
      secrets.save(next);
      setSecret(next);
    },
    forget(): void {
      secrets.clear();
      setSecret(null);
    },
  };
}
