import { useEffect, type ReactNode } from "react";

export function Page({ title, children }: { title: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} - content-factory`;
  }, [title]);
  return (
    <div className="flex flex-col gap-6">
      <h1>{title}</h1>
      {children}
    </div>
  );
}
