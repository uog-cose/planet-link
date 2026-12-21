import { useTween } from "./hooks";
import { num } from "./format";

export function AnimatedNumber({
  value,
  digits = 0,
  duration = 1200,
}: {
  value: number;
  digits?: number;
  duration?: number;
}) {
  const shown = useTween(Number(value) || 0, duration);
  return <>{num(shown, digits)}</>;
}
