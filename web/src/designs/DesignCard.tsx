import { useId } from "react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { DESIGN_ENTRY_STATUS_LABELS } from "../factory/labels";
import type { Design } from "../factory/model";
import { Hint } from "../ui/Hint";
import { References, Stills } from "./Pictures";

interface Props {
  design: Design;
  /** The level that fits where the card is. */
  Heading: "h2" | "h3";
}

export function DesignCard({ design, Heading }: Props) {
  const id = useId();
  return (
    <Card role="article" aria-labelledby={id}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Heading id={id} className="min-w-0 break-words">
          {design.name}
        </Heading>
        <Badge variant="outline">{DESIGN_ENTRY_STATUS_LABELS[design.status]}</Badge>
      </div>
      {design.description !== null && <p className="break-words">{design.description}</p>}
      {design.pictures.length === 0 && <Hint>Image missing</Hint>}
      <Stills design={design} />
      <References design={design} />
    </Card>
  );
}
