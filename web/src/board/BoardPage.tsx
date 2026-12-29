import { Link } from "react-router";
import { EPISODE_STATUS_LABELS, SERIAL_STATUS_LABELS, WORKER_NOTICES } from "../factory/labels";
import type { Board, Serial } from "../factory/model";
import { useServices } from "../live/services";
import { useLiveReading } from "../live/useLiveReading";
import { Loaded } from "../ui/Loaded";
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
      {notice !== null && <p className="notice">{notice}</p>}
      {board.serials.length === 0 ? (
        <p>
          No serials yet. <Link to="/inbox">Add an idea in the Inbox.</Link>
        </p>
      ) : (
        <ul className="cards">
          {board.serials.map((serial) => (
            <SerialCard key={serial.slug} serial={serial} />
          ))}
        </ul>
      )}
    </>
  );
}

function SerialCard({ serial }: { serial: Serial }) {
  return (
    <li className="card">
      <h2>{serial.slug}</h2>
      <ProgressDetails progress={serial} status={SERIAL_STATUS_LABELS[serial.status]} />
      {serial.episodes.length > 0 && (
        <ul className="episodes">
          {serial.episodes.map((episode) => (
            <li key={episode.number}>
              <h3>Episode {episode.number}</h3>
              <ProgressDetails progress={episode} status={EPISODE_STATUS_LABELS[episode.status]} />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}
