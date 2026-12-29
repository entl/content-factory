import { Badge } from "@/components/ui/badge";
import { openDecisionsLabel } from "../factory/labels";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";

/** How many decisions wait for the owner; nothing while that is not known. */
export function OpenCount() {
  const { api } = useServices();
  const { data, failed } = useLiveReading(() => api.decisions());
  if (data === null || failed) return null;
  return (
    <>
      <Badge aria-hidden="true" variant={data.length > 0 ? "default" : "outline"}>
        {" "}
        ({data.length})
      </Badge>
      <span className="sr-only">, {openDecisionsLabel(data.length)}</span>
    </>
  );
}
