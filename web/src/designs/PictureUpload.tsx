import { useId } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

interface Props {
  label: string;
  onPick: (picture: File) => void;
}

/** A file field that hands the picture on as soon as one is chosen. */
export function PictureUpload({ label, onPick }: Props) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        onChange={(event) => {
          const picture = event.target.files?.[0];
          // So that the same file can be chosen again.
          event.target.value = "";
          if (picture !== undefined) onPick(picture);
        }}
      />
    </div>
  );
}
