import type { ComponentType } from "react";
import { BoardPage } from "./board/BoardPage";
import { DecisionsPage } from "./decisions/DecisionsPage";
import { OpenCount } from "./decisions/OpenCount";
import { InboxPage } from "./inbox/InboxPage";
import { UsagePage } from "./usage/UsagePage";

interface AppRoute {
  path: string;
  title: string; // in the navigation, the heading and the document title
  Page: ComponentType<{ title: string }>;
  Badge?: ComponentType; // beside the title in the navigation
}

/** Every page; adding one means adding it here. */
export const ROUTES: AppRoute[] = [
  { path: "/", title: "Board", Page: BoardPage },
  { path: "/inbox", title: "Inbox", Page: InboxPage },
  { path: "/decisions", title: "Decisions", Page: DecisionsPage, Badge: OpenCount },
  { path: "/usage", title: "Usage", Page: UsagePage },
];
