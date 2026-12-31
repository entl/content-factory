import { useId, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DESIGN_ENTRY_STATUS_LABELS } from "../factory/labels";
import type { Design, DesignPicture } from "../factory/model";
import { useServices } from "../live/services";
import { useOwnerWrite } from "../owner/useOwnerWrite";
import type { SecretEntry } from "../owner/useSecretEntry";
import { ExternalLink } from "../ui/ExternalLink";
import { Hint } from "../ui/Hint";
import { useLinkedItem } from "../ui/useLinkedItem";
import { DesignBuild } from "./DesignBuild";
import { EditDesign } from "./EditDesign";
import { PictureUpload } from "./PictureUpload";
import { References, Stills } from "./Pictures";

interface Props {
  design: Design;
  /** The level that fits where the card is. */
  Heading: "h2" | "h3";
  secret: SecretEntry;
  onChanged: () => void;
}

export function DesignCard({ design, Heading, secret, onChanged }: Props) {
  const { api } = useServices();
  const id = useId();
  const [editing, setEditing] = useState(false);
  const owner = useOwnerWrite(secret, "The design could not be changed");
  // A link to this design, such as a waiting idea's, brings it into view.
  const linked = useLinkedItem<HTMLDivElement>(`design-${design.id}`);
  const archived = design.status === "archived";

  async function setArchived(archive: boolean) {
    const change = archive ? api.archiveDesign : api.restoreDesign;
    if (await owner.write((taken) => change.call(api, design.id, taken))) onChanged();
  }

  async function replace(picture: DesignPicture, file: File) {
    const changed = await owner.write((taken) =>
      api.replaceDesignPicture(design.id, picture.id, file, taken),
    );
    if (changed) onChanged();
  }

  const control = editing
    ? (picture: DesignPicture, label: string) => (
        <PictureUpload
          label={`Replace ${label}`}
          onPick={(file) => void replace(picture, file)}
        />
      )
    : undefined;

  return (
    <div {...linked}>
      <Card role="article" aria-labelledby={id}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Heading id={id} className="min-w-0 break-words">
            {design.name}
          </Heading>
          <Badge variant="outline">{DESIGN_ENTRY_STATUS_LABELS[design.status]}</Badge>
        </div>
        {design.description !== null && <p className="break-words">{design.description}</p>}
        {design.pictures.length === 0 && <Hint>Image missing</Hint>}
        <Stills design={design} control={control} />
        <References design={design} control={control} />
        <Links design={design} />
        {!archived && <DesignBuild design={design} owner={owner} onChanged={onChanged} />}
        {editing && !archived && (
          <EditDesign design={design} owner={owner} onChanged={onChanged} />
        )}
        <div className="flex flex-wrap gap-2">
          {!archived && (
            <Button
              type="button"
              variant="outline"
              aria-label={`Edit: ${design.name}`}
              aria-expanded={editing}
              onClick={() => setEditing(!editing)}
            >
              {editing ? "Close editing" : "Edit"}
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            aria-label={`${archived ? "Restore" : "Archive"}: ${design.name}`}
            aria-disabled={owner.sending}
            onClick={() => void setArchived(!archived)}
          >
            {archived ? "Restore" : "Archive"}
          </Button>
        </div>
        <p role="status" className="text-sm font-medium empty:-mt-3">
          {owner.problem}
        </p>
      </Card>
    </div>
  );
}

function Links({ design }: { design: Design }) {
  if (design.links.length === 0) return null;
  return (
    <ul aria-label={`Links of ${design.name}`} className="flex flex-col gap-1 text-sm break-all">
      {design.links.map((link) => (
        <li key={link}>
          <ExternalLink address={link} />
        </li>
      ))}
    </ul>
  );
}
