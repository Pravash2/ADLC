/**
 * Strictly formats money from decimal strings without converting to JavaScript float for math.
 * Handles inputs like "0.38", "12.5", "1000", "0" -> "$0.38", "$12.50", "$1,000.00", "$0.00"
 */
export function formatMoney(amount: string | null | undefined): string {
  if (!amount || amount.trim() === "") return "$0.00";

  const clean = amount.trim();
  const isNegative = clean.startsWith("-");
  const abs = isNegative ? clean.slice(1) : clean;

  const parts = abs.split(".");
  let whole = parts[0] || "0";
  let frac = parts[1] || "";

  // Pad or trim decimals to 2 places for display
  if (frac.length === 0) {
    frac = "00";
  } else if (frac.length === 1) {
    frac = frac + "0";
  } else if (frac.length > 2) {
    frac = frac.slice(0, 2);
  }

  // Add thousand separators to whole part using regex on string
  whole = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");

  return `${isNegative ? "-" : ""}$${whole}.${frac}`;
}

export function formatDateTime(isoString: string | null | undefined): string {
  if (!isoString) return "-";
  try {
    const d = new Date(isoString);
    if (isNaN(d.getTime())) return isoString;
    return d.toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  } catch {
    return isoString;
  }
}

export function formatTimeAgo(isoString: string | null | undefined): string {
  if (!isoString) return "-";
  try {
    const d = new Date(isoString);
    const now = new Date();
    const diffMs = now.getTime() - d.getTime();
    if (diffMs < 0) return "just now";
    const diffMin = Math.floor(diffMs / 60000);
    if (diffMin < 1) return "just now";
    if (diffMin < 60) return `${diffMin}m ago`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr}h ago`;
    const diffDays = Math.floor(diffHr / 24);
    return `${diffDays}d ago`;
  } catch {
    return isoString;
  }
}

export function formatMinutes(minutes: number): string {
  if (minutes < 1) return "under 1 min";
  if (minutes < 60) return `${Math.round(minutes)} min`;
  const hrs = Math.floor(minutes / 60);
  const mins = Math.round(minutes % 60);
  return mins > 0 ? `${hrs}h ${mins}m` : `${hrs}h`;
}

export function formatTokens(tokens: number | null | undefined): string {
  if (tokens === null || tokens === undefined) return "0";
  return tokens.toLocaleString("en-US");
}

export function formatDuration(startedAt?: string | null, endedAt?: string | null): string {
  if (!startedAt) return "-";
  try {
    const start = new Date(startedAt).getTime();
    const end = endedAt ? new Date(endedAt).getTime() : Date.now();
    const diffSec = Math.max(0, Math.floor((end - start) / 1000));
    if (diffSec < 60) return `${diffSec}s`;
    const min = Math.floor(diffSec / 60);
    const sec = diffSec % 60;
    if (min < 60) return `${min}m ${sec}s`;
    const hr = Math.floor(min / 60);
    const remMin = min % 60;
    return `${hr}h ${remMin}m`;
  } catch {
    return "-";
  }
}



export function formatSeconds(total: number): string {
  const s = Math.max(0, Math.round(total));
  if (s < 60) return `${s}s`;
  const min = Math.floor(s / 60);
  if (min < 60) return `${min}m ${s % 60}s`;
  return `${Math.floor(min / 60)}h ${min % 60}m`;
}
