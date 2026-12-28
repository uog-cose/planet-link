import type { CSSProperties } from "react";

/**
 * The board takes its colour identity from the programme theme (its strong
 * "nav" colour and "warm" highlight) and deepens it so it reads well on a TV
 * in a lit room. Anything that isn't a valid #rrggbb falls back to Meadow.
 */
type Rgb = [number, number, number];
const HEX = /^#[0-9a-f]{6}$/i;
const clean = (v: unknown): string | undefined =>
  typeof v === "string" && HEX.test(v) ? v : undefined;

const toRgb = (hex: string): Rgb => [
  parseInt(hex.slice(1, 3), 16),
  parseInt(hex.slice(3, 5), 16),
  parseInt(hex.slice(5, 7), 16),
];
const toHex = (c: Rgb) =>
  "#" +
  c
    .map((v) =>
      Math.round(Math.max(0, Math.min(255, v)))
        .toString(16)
        .padStart(2, "0"),
    )
    .join("");

export function mix(a: string, b: string, amount: number) {
  const x = toRgb(a);
  const y = toRgb(b);
  return toHex([
    x[0] + (y[0] - x[0]) * amount,
    x[1] + (y[1] - x[1]) * amount,
    x[2] + (y[2] - x[2]) * amount,
  ]);
}

export function luminance(hex: string) {
  const [r, g, b] = toRgb(hex).map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function darkenTo(hex: string, maxLuminance: number) {
  let out = hex;
  for (let i = 0; i < 30 && luminance(out) > maxLuminance; i += 1)
    out = mix(out, "#000000", 0.08);
  return out;
}

const FALLBACK_FIELD = "#173B32";
const FALLBACK_SUN = "#FFC857";
const TEXT = "#FFF7E6";

/** One colour per group. Chosen to stay distinct on every theme field. */
export const GROUP_COLOURS = [
  "#5FD3A0",
  "#FFC857",
  "#FF8A70",
  "#6EC6FF",
  "#B79CFF",
  "#FF8FC8",
  "#B8E35A",
  "#4FD6D6",
];

export function boardPalette(themeConfig?: Record<string, string>) {
  const field = darkenTo(clean(themeConfig?.nav) || FALLBACK_FIELD, 0.045);
  const warm = clean(themeConfig?.warm);
  const sun = warm && luminance(warm) >= 0.4 ? warm : FALLBACK_SUN;
  return {
    "--pb-field": field,
    "--pb-deep": mix(field, "#000000", 0.38),
    "--pb-raised": mix(field, "#ffffff", 0.075),
    "--pb-raised-2": mix(field, "#ffffff", 0.14),
    "--pb-text": TEXT,
    "--pb-muted": mix(TEXT, field, 0.36),
    "--pb-line": "rgba(255, 247, 230, 0.16)",
    "--pb-sun": sun,
    "--pb-sun-ink": mix(field, "#000000", 0.55),
  } as CSSProperties;
}
