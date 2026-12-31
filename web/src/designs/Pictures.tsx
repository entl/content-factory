import { useId, useState, type ReactNode } from "react";
import type { Design, DesignPicture } from "../factory/model";
import { useServices } from "../live/services";
import { ExternalLink } from "../ui/ExternalLink";
import { Hint } from "../ui/Hint";

interface Props {
  design: Design;
  /** What is shown below each picture, such as a field that replaces it. */
  control?: (picture: DesignPicture, label: string) => ReactNode;
}

export function Stills({ design, control }: Props) {
  const stills = design.pictures.filter((each) => each.kind === "still");
  if (stills.length === 0) return null;
  return (
    <Group title="Our stills" columns="grid-cols-3 sm:grid-cols-6">
      {stills.map((still, index) => {
        const label = `${design.name}: still ${index + 1}`;
        return (
          <li key={still.id} className="flex min-w-0 flex-col gap-1">
            <Picture design={design} picture={still} label={label} />
            {control?.(still, label)}
          </li>
        );
      })}
    </Group>
  );
}

export function References({ design, control }: Props) {
  const references = design.pictures.filter((each) => each.kind === "reference");
  if (references.length === 0) return null;
  return (
    <Group title="References" columns="grid-cols-2 sm:grid-cols-4">
      {references.map((reference, index) => {
        const label = `${design.name}: reference ${index + 1}`;
        return (
          <li key={reference.id} className="flex min-w-0 flex-col gap-1">
            <Picture design={design} picture={reference} label={label} />
            <p className="text-sm break-all">
              <span className="font-medium">Reference</span>{" "}
              {reference.source !== null && <ExternalLink address={reference.source} />}
            </p>
            {control?.(reference, label)}
          </li>
        );
      })}
    </Group>
  );
}

interface GroupProps {
  title: string;
  columns: string;
  children: ReactNode;
}

function Group({ title, columns, children }: GroupProps) {
  const id = useId();
  return (
    <div className="flex flex-col gap-2 border-t pt-3">
      <p id={id} className="text-sm font-semibold">
        {title}
      </p>
      <ul aria-labelledby={id} className={`grid items-start gap-3 ${columns}`}>
        {children}
      </ul>
    </div>
  );
}

interface PictureProps {
  design: Design;
  picture: DesignPicture;
  label: string;
}

function Picture({ design, picture, label }: PictureProps) {
  const { api } = useServices();
  const [broken, setBroken] = useState(false);
  if (broken) return <Hint>Could not load {label}.</Hint>;
  return (
    <img
      src={api.designPictureUrl(design.id, picture.id)}
      alt={label}
      loading="lazy"
      onError={() => setBroken(true)}
      className="h-auto w-full rounded-md border"
    />
  );
}
