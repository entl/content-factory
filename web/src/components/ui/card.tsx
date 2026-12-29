import * as React from "react"
import { cn } from "@/lib/utils"

// Changed from the registry: an 8px radius, a plain border and no shadow.
function Card({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card"
      className={cn(
        "flex flex-col gap-4 rounded-lg border bg-card p-4 text-card-foreground sm:p-5",
        className
      )}
      {...props}
    />
  )
}

export { Card }
