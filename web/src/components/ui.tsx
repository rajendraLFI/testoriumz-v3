// Small building blocks in the V0 Tailwind tokens (the mockup CSS is never imported).
import { type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, useId } from "react";

type Variant = "primary" | "secondary" | "danger" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-white shadow-orange hover:bg-accent-ink",
  secondary: "border border-line-mid bg-card text-fg hover:bg-hover",
  danger: "border border-line-mid bg-card text-bad hover:bg-hover",
  ghost: "text-fg-dim hover:bg-hover hover:text-fg",
};

export function Button({
  variant = "secondary",
  className = "",
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-1.5 rounded-sm px-3 py-1.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60 ${VARIANTS[variant]} ${className}`}
      {...props}
    />
  );
}

export function TextField({
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-semibold text-fg">
        {label}
      </label>
      <input
        id={id}
        className="rounded-sm border border-line-mid bg-field px-3 py-2 text-base outline-none focus:border-accent focus:bg-card"
        {...props}
      />
      {hint ? <p className="text-xs text-fg-faint">{hint}</p> : null}
    </div>
  );
}

export type FeedbackValue = { kind: "ok" | "error"; text: string } | null;

/** One message per page: `status` for news, `alert` for problems. */
export function Feedback({ value }: { value: FeedbackValue }) {
  if (!value) return null;
  return value.kind === "ok" ? (
    <p role="status" className="rounded-sm bg-accent-wash px-3 py-2 text-sm text-fg">
      {value.text}
    </p>
  ) : (
    <p role="alert" className="rounded-sm bg-bad/10 px-3 py-2 text-sm text-bad">
      {value.text}
    </p>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex items-start justify-between gap-4">
      <div>
        <h1 className="text-lg font-semibold text-fg">{title}</h1>
        {subtitle ? <p className="mt-1 text-sm text-fg-dim">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex gap-2">{actions}</div> : null}
    </header>
  );
}

/** A card; with `label` it is a named region people (and tests) can find. */
export function Card({
  children,
  className = "",
  label,
}: {
  children: ReactNode;
  className?: string;
  label?: string;
}) {
  return (
    <section
      aria-label={label}
      className={`rounded-lg border border-line bg-card p-5 shadow-lift ${className}`}
    >
      {children}
    </section>
  );
}

export function Chip({ children, tone = "plain" }: { children: ReactNode; tone?: "plain" | "warn" }) {
  const look = tone === "warn" ? "bg-warn/10 text-warn" : "bg-track text-fg-dim";
  return (
    <span className={`rounded-pill px-2 py-0.5 text-2xs font-semibold ${look}`}>{children}</span>
  );
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (parts.length > 1 ? (parts[0]?.[0] ?? "") + (parts.at(-1)?.[0] ?? "") : name.slice(0, 2))
    .toUpperCase();
}
