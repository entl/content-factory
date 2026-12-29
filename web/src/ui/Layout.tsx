import type { LucideIcon } from "lucide-react";
import type { ComponentType, ReactNode } from "react";
import { NavLink } from "react-router";
import { ConnectionNotice } from "./ConnectionNotice";

export interface NavEntry {
  path: string;
  title: string;
  Icon: LucideIcon;
  Badge?: ComponentType;
}

/** The navigation is a bar at the top, and from `lg` a sidebar on the left. */
export function Layout({ entries, children }: { entries: NavEntry[]; children: ReactNode }) {
  return (
    <>
      <header className="border-b bg-card lg:fixed lg:inset-y-0 lg:left-0 lg:w-60 lg:overflow-y-auto lg:border-r lg:border-b-0">
        <nav aria-label="Pages">
          <ul className="flex flex-wrap gap-1 p-2 lg:flex-col lg:p-3">
            {entries.map(({ path, title, Icon, Badge }) => (
              <li key={path}>
                <NavLink
                  to={path}
                  end
                  className="flex items-center gap-1.5 rounded-md border-b-2 border-transparent px-2 py-2 text-sm no-underline transition-colors duration-150 hover:bg-muted aria-[current=page]:border-primary aria-[current=page]:bg-muted aria-[current=page]:font-semibold sm:px-3 lg:border-b-0 lg:border-l-2"
                >
                  <Icon aria-hidden="true" className="hidden size-4 shrink-0 sm:block" />
                  {title}
                  {Badge && <Badge />}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <main className="lg:pl-60">
        <div className="mx-auto max-w-4xl p-4 lg:p-8">
          <ConnectionNotice />
          {children}
        </div>
      </main>
    </>
  );
}
