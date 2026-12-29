import type { Usage } from "../factory/usage";
import { count } from "./format";

export function CreditsSection({ credits }: { credits: Usage["elevenlabs"] }) {
  const { used, limit, left } = credits;
  return (
    <section className="card usage-section" aria-labelledby="usage-elevenlabs">
      <h2 id="usage-elevenlabs">ElevenLabs</h2>
      {used === null && (
        <p className="notice notice-error">
          The credit ledger cannot be read, so the credits used are unknown. Nothing can be bought
          until it is repaired.
        </p>
      )}
      {used === 0 && <p>No credits used this month.</p>}
      <dl className="usage-figures">
        {used !== null && (
          <div>
            <dt>Used</dt>
            <dd>{count(used)} credits</dd>
          </div>
        )}
        {limit !== null && (
          <div>
            <dt>Monthly limit</dt>
            <dd>{count(limit)} credits</dd>
          </div>
        )}
        {left !== null && (
          <div>
            <dt>Left</dt>
            <dd>{count(left)} credits</dd>
          </div>
        )}
      </dl>
      {limit === null && <p>No monthly limit is set.</p>}
    </section>
  );
}
