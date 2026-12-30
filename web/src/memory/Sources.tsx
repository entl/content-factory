import type { SourceStatus } from "../factory/model";
import { Hint } from "../ui/Hint";
import { LocalTime } from "../ui/LocalTime";

export function Sources({ sources }: { sources: SourceStatus[] }) {
  return (
    <ul className="divide-y text-sm">
      {sources.map((source) => (
        <li key={source.name} className="flex flex-col gap-1 py-2 first:pt-0">
          <p>
            <span className="font-medium">{source.name}</span>: <State source={source} />
          </p>
          <Hint>
            {source.newest === null ? (
              "Nothing saved yet."
            ) : (
              <>
                Last saved <LocalTime value={source.newest} />
              </>
            )}
          </Hint>
        </li>
      ))}
    </ul>
  );
}

function State({ source }: { source: SourceStatus }) {
  const { state, next_due, missing_setting, failure } = source;
  const due = next_due === null ? null : <LocalTime value={next_due} />;
  switch (state) {
    case "off":
      return <>Off: {missing_setting} is not set.</>;
    case "failing":
      return (
        <>
          Failing: {failure}. It is tried again at {due}.
        </>
      );
    case "ok":
      return <>OK. Next collection at {due}.</>;
    case "not_checked":
      return due === null ? <>Not checked yet. Due now.</> : <>Not checked yet. Due since {due}.</>;
    case "not_running":
      return <>Not running: this process collects nothing.</>;
  }
}
