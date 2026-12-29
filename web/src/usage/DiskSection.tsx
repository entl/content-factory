import type { Usage } from "../factory/usage";
import { Notice } from "../ui/Notice";
import { Section } from "../ui/Section";
import { Figures } from "./Figures";
import { bytes } from "./format";

export function DiskSection({ disk }: { disk: Usage["disk"] }) {
  return (
    <Section title="Disk">
      {disk === null ? (
        <Notice tone="error">
          <p>The disk space cannot be read.</p>
        </Notice>
      ) : (
        <Figures
          figures={[
            ["Free space", bytes(disk.free_bytes)],
            ["Total space", bytes(disk.total_bytes)],
          ]}
        />
      )}
    </Section>
  );
}
