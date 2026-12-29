import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"

// Changed from the registry: only the variants in use, no press movement or shadow,
// the focus ring of the theme, and a look for `aria-disabled`, which keeps focus.
const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md border text-sm font-medium whitespace-nowrap transition-colors duration-150 select-none aria-disabled:border-dashed aria-disabled:border-input aria-disabled:bg-muted aria-disabled:text-muted-foreground [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default:
          "border-transparent bg-primary text-primary-foreground hover:not-aria-disabled:bg-primary-hover",
        outline: "border-input bg-card text-foreground hover:not-aria-disabled:bg-muted",
        destructive:
          "border-destructive bg-destructive-muted text-destructive hover:not-aria-disabled:bg-card",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant }), "h-9 px-3", className)}
      {...props}
    />
  )
}

export { Button }
