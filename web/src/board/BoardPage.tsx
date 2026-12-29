import { Link } from "react-router";
import { Card } from "@/components/ui/card";
import { EPISODE_STATUS_LABELS, SERIAL_STATUS_LABELS, WORKER_NOTICES } from "../factory/labels";
import type { Board, Serial } from "../factory/model";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Hint } from "../ui/Hint";
import { Loaded } from "../ui/Loaded";
import { Notice } from "../ui/Notice";
import { Page } from "../ui/Page";
import { ProgressDetails } from "../ui/ProgressDetails";

export function BoardPage({ title }: { title: string }) {
  const { api } = useServices();
  const reading = useLiveReading(() => api.board());
  return (
    <Page title={title}>
      <Loaded reading={reading}>{(board) => <Serials board={board} />}</Loaded>
    </Page>
  );
}

function Serials({ board }: { board: Board }) {
  const notice = WORKER_NOTICES[board.worker];
  return (
    <>
      {notice !== null && (
        <Notice tone="warning">
          <p>{notice}</p>
        </Notice>
      )}
      {board.serials.length === 0 ? (
        <Hint>
          No serials yet. <Link to="/inbox">Add an idea in the Inbox.</Link>
        </Hint>
      ) : (
        <ul className="flex flex-col gap-4">
          {board.serials.map((serial) => (
            <SerialItem key={serial.slug} serial={serial} />
          ))}
        </ul>
      )}
    </>
  );
}

function SerialItem({ serial }: { serial: Serial }) {
  return (
    <li>
      <Card>
        <h2>{serial.slug}</h2>
        <ProgressDetails progress={serial} status={SERIAL_STATUS_LABELS[serial.status]} />
        {serial.episodes.length > 0 && (
          <ul className="divide-y border-t">
            {serial.episodes.map((episode) => (
              <li key={episode.number} className="flex flex-col gap-2 py-3 last:pb-0">
                <h3>Episode {episode.number}</h3>
                <ProgressDetails progress={episode} status={EPISODE_STATUS_LABELS[episode.status]} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </li>
  );
}
