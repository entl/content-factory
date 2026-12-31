import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Page } from "../ui/Page";
import { Section } from "../ui/Section";
import type { Design } from "../factory/model";
import { DesignCard } from "./DesignCard";

export function DesignsPage({ title }: { title: string }) {
  const { api } = useServices();
  const reading = useLiveReading(() => api.designs());
  return (
    <Page title={title}>
      <Loaded reading={reading}>{(designs) => <Library designs={designs} />}</Loaded>
    </Page>
  );
}

function Library({ designs }: { designs: Design[] }) {
  if (designs.length === 0) return <Hint>There are no designs yet.</Hint>;
  const archived = designs.filter((each) => each.status === "archived");
  return (
    <>
      {designs
        .filter((each) => each.status !== "archived")
        .map((design) => (
          <DesignCard key={design.id} design={design} Heading="h2" />
        ))}
      {archived.length > 0 && (
        <Section title="Archived">
          {archived.map((design) => (
            <DesignCard key={design.id} design={design} Heading="h3" />
          ))}
        </Section>
      )}
    </>
  );
}
