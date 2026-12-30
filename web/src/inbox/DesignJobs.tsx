import type { DesignJob } from "../factory/model";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Loaded } from "../ui/Loaded";
import { Section } from "../ui/Section";
import { DesignState } from "./DesignState";

/** Every design job, also of an idea that has left the inbox. */
export function DesignJobs() {
  const { api } = useServices();
  const reading = useLiveReading(() => api.designJobs());
  // Nothing at all while there are none.
  if (!reading.failed && (reading.data?.length ?? 0) === 0) return null;
  return (
    <Section title="Design jobs">
      <Loaded reading={reading} about="design jobs">
        {(jobs) => <Jobs jobs={jobs} />}
      </Loaded>
    </Section>
  );
}

function Jobs({ jobs }: { jobs: DesignJob[] }) {
  return (
    <ul className="divide-y text-sm">
      {jobs.map((job) => (
        <li key={job.id} className="py-2 first:pt-0">
          <DesignState job={job} />
        </li>
      ))}
    </ul>
  );
}
