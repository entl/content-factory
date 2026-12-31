import { useId } from "react";
import { Label } from "@/components/ui/label";
import type { DesignOption, VisionChoice } from "../factory/model";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Hint } from "../ui/Hint";

interface Props {
  decisionId: number;
  subject: string;
  /** Null: the design the vision is written for. */
  design: string | null;
  onChoose: (design: string | null) => void;
}

/** The design of the vision that is approved. Nothing for another decision. */
export function DesignChoice({ decisionId, subject, design, onChoose }: Props) {
  const { api } = useServices();
  const reading = useLiveReading(() => api.decisionDesigns(decisionId));
  const id = useId();
  const choice = reading.data;
  if (reading.failed) return <Hint>The designs to choose from could not be loaded.</Hint>;
  if (!choice) return null;
  return (
    <div className="flex max-w-sm flex-col gap-1.5">
      <Label htmlFor={id}>
        Design <span className="sr-only">of {subject}</span>
      </Label>
      {/* The page's security rules stop the menu components, which inject styles. */}
      <select
        id={id}
        className="h-9 w-full rounded-md border border-input bg-card px-2.5 text-base md:text-sm"
        value={design ?? choice.selected}
        onChange={(event) => {
          const chosen = event.target.value;
          onChoose(chosen === choice.selected ? null : chosen);
        }}
      >
        {choice.options.map((option) => (
          <option
            key={option.id}
            value={option.id}
            disabled={!option.available && option.id !== choice.selected}
          >
            {optionLabel(option, choice)}
          </option>
        ))}
      </select>
      {design !== null && <Hint>The vision is rewritten and you are asked again.</Hint>}
    </div>
  );
}

function optionLabel(option: DesignOption, { selected, suggested }: VisionChoice): string {
  const notes = [
    !option.built && "not built",
    !option.available && "no picture",
    option.id === suggested && suggested !== selected && "Researcher's suggestion",
  ].filter(Boolean);
  return notes.length === 0 ? option.name : `${option.name} (${notes.join(", ")})`;
}
