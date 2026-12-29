import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { SecretEntry } from "./useSecretEntry";

export function SecretField({ entry }: { entry: SecretEntry }) {
  const { asking, attach, entered, enter } = entry;
  if (!asking) return null;
  return (
    <div className="flex max-w-sm flex-col gap-1.5">
      <Label htmlFor="secret">Owner secret</Label>
      <Input
        id="secret"
        ref={attach}
        type="password"
        autoComplete="off"
        required
        value={entered}
        onChange={(event) => enter(event.target.value)}
      />
    </div>
  );
}

export function ReplaceSecretButton({ entry }: { entry: SecretEntry }) {
  if (!entry.stored) return null;
  return (
    <Button type="button" variant="outline" onClick={entry.toggleReplacing}>
      {entry.replacing ? "Keep current secret" : "Replace secret"}
    </Button>
  );
}
