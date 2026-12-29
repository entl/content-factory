import type { ReactNode } from "react";
import { NavLink } from "react-router";
import { ConnectionNotice } from "./ConnectionNotice";

export interface NavEntry {
  path: string;
  title: string;
}

export function Layout({ entries, children }: { entries: NavEntry[]; children: ReactNode }) {
  return (
    <>
      <header>
        <nav aria-label="Pages">
          <ul>
            {entries.map(({ path, title }) => (
              <li key={path}>
                <NavLink to={path} end>
                  {title}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <main>
        <ConnectionNotice />
        {children}
      </main>
    </>
  );
}
