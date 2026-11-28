/**
 * Turn model citations like "[1]" or "[1, 2]" into markdown links "[1](#cite-1)" that the UI renders as chips.
 * Only numbers that match a real retrieved source become chips; anything else is left as plain text,
 * so a hallucinated "[9]" can never point at a source that doesn't exist.
 */
export function citeify(text: string, sourceCount: number): string {
  return text.replace(/\[(\d+(?:\s*,\s*\d+)*)\](?!\()/g, (whole, nums: string) => {
    const ns = nums.split(",").map((n) => parseInt(n, 10));
    if (!ns.every((n) => n >= 1 && n <= sourceCount)) return whole;
    return ns.map((n) => `[${n}](#cite-${n})`).join("");
  });
}

export function relevance(distance: number): number {
  // cosine distance 0 => 100%, >= 1 => 0%. Shown as a rough "how close was this passage" hint.
  return Math.max(0, Math.min(100, Math.round((1 - distance) * 100)));
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function timeAgo(iso: string, now = Date.now()): string {
  const s = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}
