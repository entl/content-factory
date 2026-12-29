import { useId, type ReactNode, type Ref } from "react";

interface Props {
  title: string;
  children: ReactNode;
  /** For a heading that takes the focus from a control that goes away. */
  headingRef?: Ref<HTMLHeadingElement>;
}

/** A part of a page under its own heading. */
export function Section({ title, children, headingRef }: Props) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 border-t pt-4">
      <h2 id={id} ref={headingRef} tabIndex={headingRef === undefined ? undefined : -1}>
        {title}
      </h2>
      {children}
    </section>
  );
}
