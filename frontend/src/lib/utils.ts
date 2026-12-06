import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Format a decimal money string (as sent by the API, e.g. "1250000.50") with
 * thousands separators. Works purely on the string: amounts are never parsed
 * into binary floating-point numbers in the browser.
 */
export function formatMoney(value: string | null | undefined, currency?: string): string {
  if (value === null || value === undefined || value === "") return "—";
  const m = /^(-)?(\d+)(?:\.(\d+))?$/.exec(value.trim());
  if (!m) return value;
  const [, sign, int, frac = ""] = m;
  const grouped = int.replace(/^0+(?=\d)/, "").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const cents = (frac + "00").slice(0, 2);
  const body = `${grouped}.${cents}`;
  const text = sign ? `(${body})` : body; // accounting convention for negatives
  return currency ? `${currency} ${text}` : text;
}

/** Validate a user-typed amount; returns the normalised decimal string or null. */
export function parseMoneyInput(input: string): string | null {
  const cleaned = input.replace(/,/g, "").trim();
  if (!/^-?\d{1,18}(\.\d{1,2})?$/.test(cleaned)) return null;
  const [int, frac = ""] = cleaned.split(".");
  return `${int}.${(frac + "00").slice(0, 2)}`;
}

export function formatDateTime(iso: string | null | undefined, timeZone?: string): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-KE", {
    dateStyle: "medium", timeStyle: "short", timeZone,
  }).format(new Date(iso));
}

/** Exact decimal arithmetic on money strings (2 dp) using integer cents; never binary floats. */
function toCents(v: string): bigint {
  const m = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(v.trim());
  if (!m) throw new Error(`Not a money amount: ${v}`);
  const cents = BigInt(m[2]) * 100n + BigInt(((m[3] ?? "") + "00").slice(0, 2));
  return m[1] ? -cents : cents;
}
function fromCents(c: bigint): string {
  const neg = c < 0n;
  const a = neg ? -c : c;
  return `${neg ? "-" : ""}${a / 100n}.${String(a % 100n).padStart(2, "0")}`;
}
export function sumMoney(values: string[]): string {
  return fromCents(values.reduce((t, v) => t + toCents(v), 0n));
}
export function subtractMoney(a: string, b: string): string {
  return fromCents(toCents(a) - toCents(b));
}
export function isZeroMoney(v: string): boolean {
  return toCents(v) === 0n;
}
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Intl.DateTimeFormat("en-KE", { dateStyle: "medium", timeZone: "UTC" }).format(Date.UTC(y, m - 1, d));
}
