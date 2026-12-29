/** Figures as a list of labels and values. */
export function Figures({ figures }: { figures: [label: string, value: string][] }) {
  return (
    <dl className="max-w-sm divide-y text-sm">
      {figures.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-4 py-1.5">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="text-right font-medium tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
