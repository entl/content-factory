import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { DesignProposal } from "../factory/model";
import { useServices } from "../live/services";
import { useOwnerWrite } from "../owner/useOwnerWrite";
import type { SecretEntry } from "../owner/useSecretEntry";
import { Hint } from "../ui/Hint";

type Field = Exclude<keyof DesignProposal, "links">;

const FIELDS: readonly (readonly [Field, string])[] = [
  ["name", "Name"],
  ["description", "Description"],
  ["look", "Look"],
  ["colours", "Colours"],
  ["lettering", "Lettering"],
  ["motion", "Motion"],
];

const EMPTY = {
  name: "",
  description: "",
  look: "",
  colours: "",
  lettering: "",
  motion: "",
  links: "",
};

interface Props {
  secret: SecretEntry;
  onChanged: () => void;
}

export function ProposeDesign({ secret, onChanged }: Props) {
  const { api } = useServices();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState(EMPTY);
  const owner = useOwnerWrite(secret, "The design could not be proposed");

  async function submit(event: FormEvent) {
    event.preventDefault();
    const links = values.links.split("\n").filter((line) => line.trim() !== "");
    const made = await owner.write((taken) => api.proposeDesign({ ...values, links }, taken));
    if (!made) return;
    setValues(EMPTY);
    setOpen(false);
    onChanged();
  }

  const set = (field: keyof typeof EMPTY, value: string) =>
    setValues((now) => ({ ...now, [field]: value }));

  return (
    <div className="flex flex-col items-start gap-3">
      <Button type="button" variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
        Propose a design
      </Button>
      {open && (
        <form onSubmit={(event) => void submit(event)} className="flex w-full flex-col gap-3">
          {FIELDS.map(([field, label]) => (
            <div key={field} className="flex flex-col gap-1.5">
              <Label htmlFor={`proposal-${field}`}>{label}</Label>
              <Input
                id={`proposal-${field}`}
                required
                maxLength={field === "name" ? 100 : undefined}
                value={values[field]}
                onChange={(event) => set(field, event.target.value)}
              />
            </div>
          ))}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="proposal-links">Links, one on each line</Label>
            <Textarea
              id="proposal-links"
              rows={3}
              value={values.links}
              onChange={(event) => set("links", event.target.value)}
            />
          </div>
          <Hint>Pictures are added afterwards. A design is built only when it has one.</Hint>
          <div>
            <Button type="submit" aria-disabled={owner.sending}>
              Add proposed design
            </Button>
          </div>
          <p role="status" className="text-sm font-medium empty:-mt-3">
            {owner.problem}
          </p>
        </form>
      )}
    </div>
  );
}
