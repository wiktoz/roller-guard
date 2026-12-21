// Wspólne elementy interfejsu w stylu schematów: białe karty na jasnooliwkowym tle,
// kafelki z ikonami, nagłówki sekcji wersalikami, pigułki stanów.
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { BlindIcon } from "./icons";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export const card = "rounded-2xl bg-white ring-1 ring-brand-200/70 shadow-xs shadow-brand-900/5";

const BUTTON = {
  primary: "bg-brand-600 text-white shadow-sm shadow-brand-900/15 enabled:hover:bg-brand-700",
  secondary: "bg-white text-ink ring-1 ring-inset ring-brand-200 enabled:hover:bg-brand-50 enabled:hover:ring-brand-400",
  ghost: "text-muted enabled:hover:bg-brand-100 enabled:hover:text-ink",
};

const BUTTON_SIZE = {
  sm: "px-2.5 py-1.5 text-xs [&_svg]:size-3.5",
  md: "px-3.5 py-2 text-sm [&_svg]:size-4",
  lg: "px-4 py-2.5 text-sm [&_svg]:size-4",
};

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: keyof typeof BUTTON;
  size?: keyof typeof BUTTON_SIZE;
};

export function Button({ variant = "secondary", size = "md", className, ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      className={cx(
        "inline-flex items-center justify-center gap-1.5 rounded-xl font-medium whitespace-nowrap transition",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600",
        "disabled:cursor-not-allowed disabled:opacity-40",
        BUTTON_SIZE[size],
        BUTTON[variant],
        className,
      )}
    />
  );
}

const PILL = {
  solid: "bg-brand-600 text-white",
  brand: "bg-brand-100 text-brand-700",
  danger: "bg-danger-100 text-danger-700",
  dangerSolid: "bg-danger-600 text-white",
  warn: "bg-warn-100 text-warn-700",
  neutral: "bg-white text-muted ring-1 ring-inset ring-brand-200",
};
export type PillTone = keyof typeof PILL;

export function Pill(props: { tone?: PillTone; dot?: boolean; title?: string; className?: string; children: ReactNode }) {
  const { tone = "neutral", dot, title, className, children } = props;
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold whitespace-nowrap [&_svg]:size-3.5",
        PILL[tone],
        className,
      )}
    >
      {dot && <span className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

const TILE = {
  brand: "bg-brand-100 text-brand-600",
  solid: "bg-brand-600 text-white shadow-sm shadow-brand-900/20",
  danger: "bg-danger-100 text-danger-600",
  warn: "bg-warn-100 text-warn-600",
  onDark: "bg-white/15 text-white",
};
export type TileTone = keyof typeof TILE;

const TILE_SIZE = {
  sm: "size-8 rounded-lg [&_svg]:size-4",
  md: "size-10 rounded-xl [&_svg]:size-5",
  lg: "size-14 rounded-2xl [&_svg]:size-7",
};

export function IconTile(props: { tone?: TileTone; size?: keyof typeof TILE_SIZE; children: ReactNode }) {
  const { tone = "brand", size = "md", children } = props;
  return <div className={cx("grid shrink-0 place-items-center", TILE_SIZE[size], TILE[tone])}>{children}</div>;
}

export function Brand({ sub }: { sub: string }) {
  return (
    <div className="flex items-center gap-3">
      <IconTile tone="solid" size="md">
        <BlindIcon />
      </IconTile>
      <div className="leading-tight">
        <div className="font-semibold tracking-tight">Roller Guard</div>
        <div className="text-xs text-muted">{sub}</div>
      </div>
    </div>
  );
}

// Nagłówek jak strefa na schemacie: etykieta wersalikami po lewej, opis po prawej.
export function SectionHeader(props: { icon: ReactNode; title: string; count?: number; hint?: ReactNode }) {
  const { icon, title, count, hint } = props;
  return (
    <div className="mb-3 flex min-h-8 items-center gap-2">
      <span className="text-brand-600 [&_svg]:size-4">{icon}</span>
      <h2 className="text-[11px] font-bold tracking-[0.14em] text-brand-600 uppercase">{title}</h2>
      {count !== undefined && (
        <span className="rounded-full bg-brand-100 px-2 py-0.5 text-[11px] font-semibold text-brand-700 tabular-nums">
          {count}
        </span>
      )}
      {hint && <div className="ml-auto flex items-center gap-2 text-xs text-muted">{hint}</div>}
    </div>
  );
}

// Pusty stan: przerywana ramka jak element opcjonalny na schemacie.
export function Empty({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-dashed border-brand-300 p-4 text-sm text-muted">
      <IconTile size="sm">{icon}</IconTile>
      {children}
    </div>
  );
}

export const td = "px-4 py-2.5 whitespace-nowrap";

export function Table({ head, empty, children }: { head: string[]; empty?: string | false; children: ReactNode }) {
  return (
    <div className={cx(card, "overflow-hidden")}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm tabular-nums">
          <thead>
            <tr className="bg-brand-50/80 text-left">
              {head.map((h) => (
                <th key={h} className="px-4 py-2.5 text-[11px] font-semibold tracking-wider text-muted uppercase">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-brand-100">{children}</tbody>
        </table>
      </div>
      {empty && <div className="border-t border-brand-100 px-4 py-6 text-center text-sm text-muted">{empty}</div>}
    </div>
  );
}
