import { Button } from "@/components/ui/button";
import type { Design } from "../factory/model";
import { DesignState } from "../inbox/DesignState";
import { useServices } from "../live/services";
import type { OwnerWrite } from "../owner/useOwnerWrite";
import { Hint } from "../ui/Hint";

interface Props {
  design: Design;
  owner: OwnerWrite;
  onChanged: () => void;
}

/** The design job of an entry that is not built, and the button that starts it. */
export function DesignBuild({ design, owner, onChanged }: Props) {
  const { api } = useServices();
  const { job, status } = design;
  const unbuilt = status === "proposed" || status === "being_made";

  async function build() {
    if (await owner.write((secret) => api.buildDesign(design.id, secret))) onChanged();
  }

  return (
    <>
      {job !== null && job.status !== "approved" && (
        <div className="text-sm">
          <DesignState job={job} />
        </div>
      )}
      {unbuilt && design.pictures.length === 0 && (
        <Hint>It cannot be built without a picture. Add one under Edit.</Hint>
      )}
      {status === "proposed" && design.pictures.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <Button
            type="button"
            aria-label={`Build: ${design.name}`}
            aria-disabled={owner.sending}
            onClick={() => void build()}
          >
            Build
          </Button>
          <Hint>Building uses the Claude plan.</Hint>
        </div>
      )}
    </>
  );
}
