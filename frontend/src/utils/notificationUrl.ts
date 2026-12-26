export function notificationTargetUrl(url?: string | null): string {
  const target = String(url || "").trim();
  if (!target || !target.startsWith("/") || target.startsWith("//")) return "";
  const path = target.split("?")[0].replace(/\/+$/, "");
  // A notification itself should not send someone to the notifications list.
  if (path === "/notification" || path === "/notifications") return "";
  return target;
}
