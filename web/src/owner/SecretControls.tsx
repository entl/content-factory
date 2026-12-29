import type { SecretEntry } from "./useSecretEntry";

export function SecretField({ entry }: { entry: SecretEntry }) {
  const { asking, attach, entered, enter } = entry;
  if (!asking) return null;
  return (
    <>
      <label htmlFor="secret">Owner secret</label>
      <input
        id="secret"
        ref={attach}
        type="password"
        autoComplete="off"
        required
        value={entered}
        onChange={(event) => enter(event.target.value)}
      />
    </>
  );
}

export function ReplaceSecretButton({ entry }: { entry: SecretEntry }) {
  if (!entry.stored) return null;
  return (
    <button type="button" className="secondary" onClick={entry.toggleReplacing}>
      {entry.replacing ? "Keep current secret" : "Replace secret"}
    </button>
  );
}
