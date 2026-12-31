import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { ReplaceSecretButton, SecretField } from "../owner/SecretControls";
import { useSecretEntry, type SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Page } from "../ui/Page";
import { Section } from "../ui/Section";
import type { Design } from "../factory/model";
import { DesignCard } from "./DesignCard";
import { ProposeDesign } from "./ProposeDesign";

export function DesignsPage({ title }: { title: string }) {
  const { api } = useServices();
  const reading = useLiveReading(() => api.designs());
  // One field for every write of the page.
  const secret = useSecretEntry();
  return (
    <Page title={title}>
      <SecretField entry={secret} />
      <div className="flex flex-wrap items-start gap-2">
        <ReplaceSecretButton entry={secret} />
      </div>
      <ProposeDesign secret={secret} onChanged={reading.readNow} />
      <Loaded reading={reading}>
        {(designs) => (
          <Library designs={designs} secret={secret} onChanged={reading.readNow} />
        )}
      </Loaded>
    </Page>
  );
}

interface LibraryProps {
  designs: Design[];
  secret: SecretEntry;
  onChanged: () => void;
}

function Library({ designs, secret, onChanged }: LibraryProps) {
  if (designs.length === 0) return <Hint>There are no designs yet.</Hint>;
  const card = (design: Design, Heading: "h2" | "h3") => (
    <DesignCard
      key={design.id}
      design={design}
      Heading={Heading}
      secret={secret}
      onChanged={onChanged}
    />
  );
  const archived = designs.filter((each) => each.status === "archived");
  return (
    <>
      {designs.filter((each) => each.status !== "archived").map((each) => card(each, "h2"))}
      {archived.length > 0 && (
        <Section title="Archived">{archived.map((each) => card(each, "h3"))}</Section>
      )}
    </>
  );
}
