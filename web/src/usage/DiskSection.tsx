import type { Usage } from "../factory/usage";
import { bytes } from "./format";

export function DiskSection({ disk }: { disk: Usage["disk"] }) {
  return (
    <section className="card usage-section" aria-labelledby="usage-disk">
      <h2 id="usage-disk">Disk</h2>
      {disk === null ? (
        <p className="notice notice-error">The disk space cannot be read.</p>
      ) : (
        <dl className="usage-figures">
          <div>
            <dt>Free space</dt>
            <dd>{bytes(disk.free_bytes)}</dd>
          </div>
          <div>
            <dt>Total space</dt>
            <dd>{bytes(disk.total_bytes)}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}
