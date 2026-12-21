export const num = (value: unknown, maxDigits = 0) =>
  Number(value || 0).toLocaleString(undefined, {
    maximumFractionDigits: maxDigits,
  });

export const compact = (value: number) =>
  new Intl.NumberFormat(undefined, {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);

export const initials = (name: string) => {
  const words = String(name || "?")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  const letters =
    words.length > 1
      ? words[0][0] + words[1][0]
      : String(words[0] || "?").slice(0, 2);
  return letters.toUpperCase();
};

export function eventWhen(iso?: string | null) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
