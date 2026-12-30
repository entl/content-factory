import { Page } from "../ui/Page";
import { ResearchSections } from "./ResearchSections";
import { TrendSections } from "./TrendSections";

export function MemoryPage({ title }: { title: string }) {
  return (
    <Page title={title}>
      <ResearchSections />
      <TrendSections />
    </Page>
  );
}
