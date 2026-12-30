import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Loaded } from "../ui/Loaded";
import { Section } from "../ui/Section";
import { AnalysisState } from "./AnalysisState";
import { RunAnalysis } from "./RunAnalysis";
import { Sources } from "./Sources";

/** Where the analysis and the collection stand, read apart from the trends. */
export function ResearchSections() {
  const { api } = useServices();
  const reading = useLiveReading(() => api.research());
  return (
    <Section title="Research">
      <Loaded reading={reading} about="research status">
        {({ analysis, sources }) => (
          <>
            <h3>Trend analysis</h3>
            <AnalysisState analysis={analysis} />
            <RunAnalysis unfinished={analysis.unfinished !== null} onAnswered={reading.readNow} />
            <h3>Sources</h3>
            <Sources sources={sources} />
          </>
        )}
      </Loaded>
    </Section>
  );
}
