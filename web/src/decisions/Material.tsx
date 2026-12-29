import { useState } from "react";
import type { Decision, MaterialFile, MaterialListing } from "../factory/model";
import { useServices } from "../live/services";
import { useReading } from "../live/useLiveReading";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Notice } from "../ui/Notice";

/**
 * What the decision is about. It is read once: a live update must not restart a
 * video that is playing.
 */
export function Material({ decision }: { decision: Decision }) {
  const { api } = useServices();
  const reading = useReading(() => api.material(decision.id));
  return (
    <Loaded reading={reading} about={`material of ${decision.subject}`}>
      {(listing) => <Files decision={decision} listing={listing} />}
    </Loaded>
  );
}

function Files({ decision, listing }: { decision: Decision; listing: MaterialListing }) {
  switch (listing.state) {
    case "none":
      return <Hint>This decision has no material.</Hint>;
    case "missing":
      return (
        <Notice tone="warning">
          <p>The material is missing: {decision.material}</p>
        </Notice>
      );
  }
  return (
    <>
      {listing.state === "empty" && <Hint>The material is empty.</Hint>}
      {listing.files.length > 0 && (
        <ul className="flex flex-col gap-3">
          {listing.files.map((file) => (
            <li key={file.path} className="flex flex-col gap-1">
              <Hint>{file.path}</Hint>
              <FileView decisionId={decision.id} file={file} />
            </li>
          ))}
        </ul>
      )}
      {listing.truncated && (
        <Notice tone="warning">
          <p>There are more files than can be listed. Only some are shown.</p>
        </Notice>
      )}
    </>
  );
}

function FileView({ decisionId, file }: { decisionId: number; file: MaterialFile }) {
  const { api } = useServices();
  const [broken, setBroken] = useState(false);
  const type = file.content_type;
  if (type === null) return <Hint>This type of file cannot be shown.</Hint>;
  if (type.startsWith("text/")) return <TextView decisionId={decisionId} path={file.path} />;

  const src = api.materialUrl(decisionId, file.path);
  const fail = () => setBroken(true);
  return (
    <>
      {type.startsWith("image/") && (
        <img
          src={src}
          alt={file.path}
          loading="lazy"
          onError={fail}
          className="h-auto max-w-full self-start"
        />
      )}
      {type.startsWith("video/") && (
        <video
          src={src}
          aria-label={file.path}
          controls
          preload="metadata"
          onError={fail}
          className="max-h-[70vh] max-w-full self-start"
        />
      )}
      {type.startsWith("audio/") && (
        <audio
          src={src}
          aria-label={file.path}
          controls
          preload="metadata"
          onError={fail}
          className="w-full max-w-md"
        />
      )}
      {broken && (
        <Notice tone="error" role="alert">
          <p>Could not load {file.path}.</p>
        </Notice>
      )}
    </>
  );
}

function TextView({ decisionId, path }: { decisionId: number; path: string }) {
  const { api } = useServices();
  const reading = useReading(() => api.materialText(decisionId, path));
  return (
    <Loaded reading={reading} about={path}>
      {(text) =>
        text === "" ? (
          <Hint>This file is empty.</Hint>
        ) : (
          <pre className="rounded-md border bg-muted p-3 font-sans text-sm whitespace-pre-wrap">
            {text}
          </pre>
        )
      }
    </Loaded>
  );
}
