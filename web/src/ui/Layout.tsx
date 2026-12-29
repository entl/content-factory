import type { ComponentType, ReactNode } from "react";
import { NavLink } from "react-router";
import { ConnectionNotice } from "./ConnectionNotice";

export interface NavEntry {
  path: string;
  title: string;
  Badge?: ComponentType;
}

export function Layout({ entries, children }: { entries: NavEntry[]; children: ReactNode }) {
  return (
    <>
      <header>
        <nav aria-label="Pages">
          <ul>
            {entries.map(({ path, title, Badge }) => (
              <li key={path}>
                <NavLink to={path} end>
                  {title}
                  {Badge && <Badge />}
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
