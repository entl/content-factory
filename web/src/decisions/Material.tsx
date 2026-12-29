import { useState } from "react";
import type { Decision, MaterialFile, MaterialListing } from "../factory/model";
import { useServices } from "../live/services";
import { useReading } from "../live/useLiveReading";
import { Loaded } from "../ui/Loaded";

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
      return <p>This decision has no material.</p>;
    case "missing":
      return <p>The material is missing: {decision.material}</p>;
  }
  return (
    <>
      {listing.state === "empty" && <p>The material is empty.</p>}
      {listing.files.length > 0 && (
        <ul className="material">
          {listing.files.map((file) => (
            <li key={file.path}>
              <p className="muted">{file.path}</p>
              <FileView decisionId={decision.id} file={file} />
            </li>
          ))}
        </ul>
      )}
      {listing.truncated && (
        <p className="notice">There are more files than can be listed. Only some are shown.</p>
      )}
    </>
  );
}

function FileView({ decisionId, file }: { decisionId: number; file: MaterialFile }) {
  const { api } = useServices();
  const [broken, setBroken] = useState(false);
  const type = file.content_type;
  if (type === null) return <p>This type of file cannot be shown.</p>;
  if (type.startsWith("text/")) return <TextView decisionId={decisionId} path={file.path} />;

  const src = api.materialUrl(decisionId, file.path);
  const fail = () => setBroken(true);
  return (
    <>
      {type.startsWith("image/") && (
        <img src={src} alt={file.path} loading="lazy" onError={fail} />
      )}
      {type.startsWith("video/") && (
        <video src={src} aria-label={file.path} controls preload="metadata" onError={fail} />
      )}
      {type.startsWith("audio/") && (
        <audio src={src} aria-label={file.path} controls preload="metadata" onError={fail} />
      )}
      {broken && (
        <p className="notice notice-error" role="alert">
          Could not load {file.path}.
        </p>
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
        text === "" ? <p>This file is empty.</p> : <pre className="material-text">{text}</pre>
      }
    </Loaded>
  );
}
