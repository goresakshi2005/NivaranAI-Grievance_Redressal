// The shared building blocks. Pages compose these and add layout only, so every screen looks the same.
import { Inbox, LoaderCircle, Moon, Sun } from "lucide-react";
import { useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { currentTheme, saveTheme, type Theme } from "./theme";

// --- buttons -----------------------------------------------------------------------------------------------------

type Variant = "primary" | "secondary" | "ghost" | "danger" | "link";
type Size = "sm" | "md" | "lg";

const VARIANT: Record<Variant, string> = {
  primary: "bg-brand text-on-brand shadow-sm hover:bg-brand-hover",
  secondary: "border border-line-strong bg-surface text-ink hover:bg-raised",
  ghost: "text-muted hover:bg-raised hover:text-ink",
  danger: "bg-danger text-white shadow-sm hover:opacity-90",
  link: "text-brand-text underline underline-offset-2 hover:no-underline",
};
const SIZE: Record<Size, string> = { sm: "min-h-8 px-3 text-sm", md: "min-h-10 px-4 text-sm", lg: "min-h-12 px-5 text-base" };

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; block?: boolean; busy?: boolean; selected?: boolean };

/** `type` defaults to "button": a form's submit button must say so. */
export function Button({ variant = "secondary", size = "md", block, busy, selected, className = "", children, ...rest }: ButtonProps) {
  const shape = variant === "link" ? "" : `rounded-lg font-medium ${SIZE[size]}`;
  const chosen = selected ? "border-brand bg-brand-soft text-brand-text" : VARIANT[variant];
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex items-center justify-center gap-2 transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${shape} ${chosen} ${block ? "w-full" : ""} ${className}`}
    >
      {busy && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

// --- surfaces ----------------------------------------------------------------------------------------------------

export const CARD = "rounded-xl border border-line bg-surface shadow-card";

export function Card({ className = "", children, ...rest }: React.HTMLAttributes<HTMLElement>) {
  return <section {...rest} className={`${CARD} ${className}`}>{children}</section>;
}

export function SectionTitle({ children, note }: { children: ReactNode; note?: ReactNode }) {
  return (
    <h3 className="text-sm font-semibold text-ink">
      {children}
      {note && <span className="ml-1 font-normal text-faint">{note}</span>}
    </h3>
  );
}

// --- badges ------------------------------------------------------------------------------------------------------

export type Tone = "neutral" | "brand" | "ok" | "warn" | "orange" | "danger" | "alarm" | "info" | "violet";

const TONE: Record<Tone, string> = {
  neutral: "bg-raised text-muted",
  brand: "bg-brand-soft text-brand-text",
  ok: "bg-ok-soft text-ok-text",
  warn: "bg-warn-soft text-warn-text",
  orange: "bg-orange-soft text-orange-text",
  danger: "bg-danger-soft text-danger-text",
  alarm: "bg-danger text-white",
  info: "bg-info-soft text-info-text",
  violet: "bg-violet-soft text-violet-text",
};

export function Badge({ tone = "neutral", title, mono, children }: { tone?: Tone; title?: string; mono?: boolean; children: ReactNode }) {
  return (
    <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${mono ? "font-mono" : ""} ${TONE[tone]}`}>
      {children}
    </span>
  );
}

// --- messages ----------------------------------------------------------------------------------------------------

const ALERT: Record<"danger" | "warn" | "info" | "ok", string> = {
  danger: "bg-danger-soft text-danger-text",
  warn: "bg-warn-soft text-warn-text",
  info: "bg-info-soft text-info-text",
  ok: "bg-ok-soft text-ok-text",
};

export function Notice({ tone = "danger", role = "alert", className = "", children, ...rest }: { tone?: keyof typeof ALERT; role?: "alert" | "status" | "note" } & React.HTMLAttributes<HTMLParagraphElement>) {
  return <p {...rest} role={role} className={`rounded-lg px-3 py-2 text-sm ${ALERT[tone]} ${className}`}>{children}</p>;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className={`${CARD} flex flex-col items-center gap-2 px-6 py-10 text-center text-muted`}>
      <Inbox className="size-8 text-faint" aria-hidden />
      <p>{children}</p>
    </div>
  );
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className={`${CARD} space-y-3 p-4`} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-4 animate-pulse rounded bg-raised" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

// --- forms -------------------------------------------------------------------------------------------------------

export const INPUT = "mt-1 w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-ink placeholder:text-faint";

export function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="font-medium text-muted">{label}</span>
      {hint && <span className="ml-1 text-faint">{hint}</span>}
      {children}
    </label>
  );
}

// --- tables ------------------------------------------------------------------------------------------------------

export const TD = "px-3 py-2.5 align-top";
export const TR = "border-t border-line";

export function DataTable({ columns, children }: { columns: string[]; children: ReactNode }) {
  return (
    <div className={`${CARD} overflow-x-auto`}>
      <table className="w-full text-left text-sm">
        <thead className="bg-raised text-xs uppercase tracking-wide text-muted">
          <tr>{columns.map((h) => <th key={h} scope="col" className="whitespace-nowrap px-3 py-2.5 font-semibold">{h}</th>)}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

// --- brand and theme ---------------------------------------------------------------------------------------------

export function Logo({ size = "md", tagline }: { size?: "md" | "lg"; tagline?: string }) {
  const mark = size === "lg" ? "size-12 rounded-2xl" : "size-9 rounded-xl";
  return (
    <span className="inline-flex items-center gap-3">
      <span className={`grid shrink-0 place-items-center bg-brand text-on-brand ${mark}`} aria-hidden>
        <svg viewBox="0 0 24 24" className={size === "lg" ? "size-7" : "size-5"} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M4 12.5 9.5 18 20 6.5" />
        </svg>
      </span>
      <span className="leading-tight">
        <span className={`block font-semibold tracking-tight text-ink ${size === "lg" ? "text-3xl" : "text-lg"}`}>Nivaran AI</span>
        {tagline && <span className="block text-xs text-muted">{tagline}</span>}
      </span>
    </span>
  );
}

export function ThemeSwitch({ label }: { label: string }) {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-label={label}
      title={label}
      className="!px-2"
      onClick={() => {
        saveTheme(next);
        setTheme(next);
      }}
    >
      {theme === "dark" ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
    </Button>
  );
}
