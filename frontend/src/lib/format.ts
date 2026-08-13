const INTEGER = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const MONEY = new Intl.NumberFormat("en-GB", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatInteger(value: number): string {
  return INTEGER.format(value);
}

export function formatSar(value: string | number, fractionDigits = 2): string {
  const parsed = typeof value === "number" ? value : Number(value);
  const formatter = fractionDigits === 2 ? MONEY : new Intl.NumberFormat("en-GB", { minimumFractionDigits: fractionDigits, maximumFractionDigits: fractionDigits });
  return `SAR ${formatter.format(Number.isFinite(parsed) ? parsed : 0)}`;
}

export function formatPercent(value: number): string {
  return `${new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 }).format(value)}%`;
}

export function sumMoney(values: string[]): string {
  const cents = values.reduce<bigint>((total, value) => {
    const trimmed = value.trim();
    const negative = trimmed.startsWith("-");
    const unsigned = negative ? trimmed.slice(1) : trimmed;
    const [whole = "0", fraction = ""] = unsigned.split(".");
    const amount = BigInt(whole || "0") * 100n + BigInt(fraction.padEnd(2, "0").slice(0, 2) || "0");
    return total + (negative ? -amount : amount);
  }, 0n);
  const negative = cents < 0n;
  const absolute = negative ? -cents : cents;
  return `${negative ? "-" : ""}${absolute / 100n}.${String(absolute % 100n).padStart(2, "0")}`;
}

export function formatDate(value: string): string {
  const [year, month, day] = value.split("-").map(Number);
  if (!year || !month || !day) return value;
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, month - 1, day)));
}

export function formatDeadline(days: number | null): string {
  if (days === null) return "No configured deadline";
  if (days < 0) return `Overdue by ${Math.abs(days)} ${Math.abs(days) === 1 ? "day" : "days"}`;
  if (days === 0) return "Due today";
  return `${days} ${days === 1 ? "day" : "days"} remaining`;
}

export function truncateMiddle(value: string, start = 12, end = 10): string {
  if (value.length <= start + end + 1) return value;
  return `${value.slice(0, start)}...${end > 0 ? value.slice(-end) : ""}`;
}

export function titleCase(value: string): string {
  return value.replaceAll("_", " ").replace(/\b\w/g, (char) => char.toUpperCase());
}
