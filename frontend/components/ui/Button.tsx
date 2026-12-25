import type { ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "secondary" | "quiet" | "danger";
export type ButtonSize = "sm" | "md";

const base =
  "inline-flex max-w-full items-center justify-center gap-1.5 rounded-lg border text-center font-medium transition-colors disabled:cursor-not-allowed aria-busy:cursor-progress";

const variants: Record<ButtonVariant, string> = {
  primary:
    "border-brand bg-brand text-white hover:border-brand-strong hover:bg-brand-strong disabled:border-line disabled:bg-sunken disabled:text-muted",
  secondary:
    "border-edge bg-surface text-ink hover:border-ink hover:bg-sunken active:bg-line disabled:border-line disabled:bg-surface disabled:text-muted",
  quiet:
    "border-transparent text-brand hover:bg-brand-soft hover:text-brand-strong active:bg-line disabled:bg-transparent disabled:text-muted",
  danger:
    "border-transparent text-danger hover:border-danger hover:bg-danger-soft disabled:border-transparent disabled:bg-transparent disabled:text-muted",
};

const sizes: Record<ButtonSize, string> = {
  sm: "min-h-8 px-2.5 py-1 text-xs",
  md: "min-h-10 px-4 py-2 text-sm",
};

/** The same look for a link that acts as a button. */
export function buttonClass(variant: ButtonVariant = "secondary", size: ButtonSize = "sm") {
  return `${base} ${variants[variant]} ${sizes[size]}`;
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary: the one main action of a form or page. quiet and danger: row actions. */
  variant?: ButtonVariant;
  size?: ButtonSize;
}

export function Button({ className = "", type = "button", variant, size, ...props }: ButtonProps) {
  return <button type={type} className={`${buttonClass(variant, size)} ${className}`} {...props} />;
}
