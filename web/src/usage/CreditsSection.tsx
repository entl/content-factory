import type { Usage } from "../factory/usage";
import { Hint } from "../ui/Hint";
import { Notice } from "../ui/Notice";
import { Section } from "../ui/Section";
import { Figures } from "./Figures";
import { count } from "./format";

export function CreditsSection({ credits }: { credits: Usage["elevenlabs"] }) {
  const { used, limit, left } = credits;
  const figures: [string, string][] = (
    [
      ["Used", used],
      ["Monthly limit", limit],
      ["Left", left],
    ] as const
  ).flatMap(([label, value]) => (value === null ? [] : [[label, `${count(value)} credits`]]));
  return (
    <Section title="ElevenLabs">
      {used === null && (
        <Notice tone="error">
          <p>
            The credit ledger cannot be read, so the credits used are unknown. Nothing can be bought
            until it is repaired.
          </p>
        </Notice>
      )}
      {used === 0 && <Hint>No credits used this month.</Hint>}
      <Figures figures={figures} />
      {limit === null && <Hint>No monthly limit is set.</Hint>}
    </Section>
  );
}
