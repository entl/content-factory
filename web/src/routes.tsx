import { Brain, ChartColumn, Columns3, Gavel, Inbox, Palette } from "lucide-react";
import type { ComponentType } from "react";
import { BoardPage } from "./board/BoardPage";
import { DecisionsPage } from "./decisions/DecisionsPage";
import { OpenCount } from "./decisions/OpenCount";
import { DesignsPage } from "./designs/DesignsPage";
import { InboxPage } from "./inbox/InboxPage";
import { MemoryPage } from "./memory/MemoryPage";
import type { NavEntry } from "./ui/Layout";
import { UsagePage } from "./usage/UsagePage";

interface AppRoute extends NavEntry {
  // `title` is in the navigation, the heading and the document title.
  Page: ComponentType<{ title: string }>;
}

/** Every page; adding one means adding it here. */
export const ROUTES: AppRoute[] = [
  { path: "/", title: "Board", Icon: Columns3, Page: BoardPage },
  { path: "/inbox", title: "Inbox", Icon: Inbox, Page: InboxPage },
  { path: "/decisions", title: "Decisions", Icon: Gavel, Badge: OpenCount, Page: DecisionsPage },
  { path: "/memory", title: "Memory", Icon: Brain, Page: MemoryPage },
  { path: "/designs", title: "Designs", Icon: Palette, Page: DesignsPage },
  { path: "/usage", title: "Usage", Icon: ChartColumn, Page: UsagePage },
];
