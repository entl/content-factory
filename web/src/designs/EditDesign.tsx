import { useId, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { Design } from "../factory/model";
import { useServices } from "../live/services";
import type { OwnerWrite } from "../owner/useOwnerWrite";
import { PictureUpload } from "./PictureUpload";

interface Props {
  design: Design;
  /** The card's writes, so that it shows what went wrong. */
  owner: OwnerWrite;
  onChanged: () => void;
}

/** Name, description and a further picture. */
export function EditDesign({ design, owner, onChanged }: Props) {
  const { api } = useServices();
  const [name, setName] = useState(design.name);
  const [description, setDescription] = useState(design.description ?? "");
  const ids = { name: useId(), description: useId() };

  async function save(event: FormEvent) {
    event.preventDefault();
    const saved = await owner.write((secret) =>
      api.renameDesign(design.id, name, description, secret),
    );
    if (saved) onChanged();
  }

  async function add(picture: File) {
    if (await owner.write((secret) => api.addDesignPicture(design.id, picture, secret))) {
      onChanged();
    }
  }

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <form onSubmit={(event) => void save(event)} className="flex flex-col items-start gap-3">
        <div className="flex w-full max-w-sm flex-col gap-1.5">
          <Label htmlFor={ids.name}>Name</Label>
          <Input
            id={ids.name}
            required
            maxLength={100}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="flex w-full flex-col gap-1.5">
          <Label htmlFor={ids.description}>Description</Label>
          <Textarea
            id={ids.description}
            rows={2}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
        </div>
        <Button type="submit" variant="outline" aria-disabled={owner.sending}>
          Save
        </Button>
      </form>
      <PictureUpload label="Add a picture" onPick={(picture) => void add(picture)} />
    </div>
  );
}
