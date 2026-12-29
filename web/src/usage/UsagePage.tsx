import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Page } from "../ui/Page";
import { ClaudeSection } from "./ClaudeSection";
import { CreditsSection } from "./CreditsSection";
import { DiskSection } from "./DiskSection";
import { monthName } from "./format";
import { useEvery } from "./useEvery";

// Free disk space, an ended wait and a new month send no `changed` event.
export const READ_AGAIN_MS = 60_000;

export function UsagePage({ title }: { title: string }) {
  const { api } = useServices();
  // The time of the read tells whether a wait is over.
  const reading = useLiveReading(async () => ({ usage: await api.usage(), readAt: Date.now() }));
  useEvery(READ_AGAIN_MS, reading.readNow);
  return (
    <Page title={title}>
      <Loaded reading={reading}>
        {({ usage, readAt }) => (
          <>
            <Hint>Figures for {monthName(usage.month)}. The month is counted in UTC.</Hint>
            <ClaudeSection claude={usage.claude} readAt={readAt} />
            <CreditsSection credits={usage.elevenlabs} />
            <DiskSection disk={usage.disk} />
          </>
        )}
      </Loaded>
    </Page>
  );
}
