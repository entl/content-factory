import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { AgentRun } from "../factory/usage";
import { LocalTime } from "../ui/LocalTime";
import { duration, tokens } from "./format";
import { OUTCOME_LABELS } from "./labels";

const FIGURE = "text-right whitespace-nowrap tabular-nums";

export function RunTable({ runs }: { runs: AgentRun[] }) {
  return (
    // Focusable, so that the keyboard can scroll it on a narrow screen.
    <div className="overflow-x-auto" role="region" aria-label="Table of agent runs" tabIndex={0}>
      {/* Narrower, the words would break into slivers; the region scrolls instead. */}
      <Table className="min-w-2xl">
        <TableCaption>Agent runs, newest first</TableCaption>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Started</TableHead>
            <TableHead scope="col">Role</TableHead>
            <TableHead scope="col">Model</TableHead>
            <TableHead scope="col" className="text-right">
              Attempt
            </TableHead>
            <TableHead scope="col" className="text-right">
              Duration
            </TableHead>
            <TableHead scope="col">Outcome</TableHead>
            <TableHead scope="col" className="text-right">
              Input tokens
            </TableHead>
            <TableHead scope="col" className="text-right">
              Output tokens
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {runs.map((run) => (
            <TableRow key={`${run.started_at} ${run.role} ${run.attempt}`}>
              <TableCell>
                <LocalTime value={run.started_at} />
              </TableCell>
              <TableCell>{run.role}</TableCell>
              <TableCell>{run.model}</TableCell>
              <TableCell className={FIGURE}>{run.attempt}</TableCell>
              <TableCell className={FIGURE}>{duration(run.duration_seconds)}</TableCell>
              <TableCell>{OUTCOME_LABELS[run.outcome]}</TableCell>
              <TableCell className={FIGURE}>{tokens(run.input_tokens)}</TableCell>
              <TableCell className={FIGURE}>{tokens(run.output_tokens)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
