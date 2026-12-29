import { CircleAlert, Info, TriangleAlert, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";

export type Tone = "info" | "warning" | "error";

const TONES: Record<Tone, { variant: "default" | "warning" | "destructive"; Icon: LucideIcon }> = {
  info: { variant: "default", Icon: Info },
  warning: { variant: "warning", Icon: TriangleAlert },
  error: { variant: "destructive", Icon: CircleAlert },
};

interface Props {
  tone: Tone;
  children: ReactNode;
  /** Only for what a screen reader has to hear at once. */
  role?: "alert";
  id?: string;
  /** Instead of the tone's own icon. */
  icon?: LucideIcon;
  className?: string;
}

/** Something to notice, told apart by its icon as well as its colour. */
export function Notice({ tone, children, role, id, icon, className }: Props) {
  const { variant, Icon } = TONES[tone];
  const Shown = icon ?? Icon;
  return (
    <Alert variant={variant} role={role} id={id} className={className}>
      <Shown aria-hidden="true" />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}
