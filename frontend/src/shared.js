export const LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"];
export const COLORS = ["#2e9e5b", "#e8b100", "#ee7a1a", "#d32f2f", "#6a1b7a"];
// One per route, in ranking order. Deliberately unlike any risk colour.
export const ROUTE_COLORS = ["#1d4ed8", "#111827", "#00a6c8"];
export const time = (t) => new Date(t).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });

export const duration = (hours) => {
  const min = Math.round(hours * 60);
  return `${Math.floor(min / 60)} h ${min % 60} min`;
};

export const worst = (route) => Math.max(...route.checkpoints.map((p) => p.risk));

/** The viewer's time zone, e.g. "America/Denver (MST)". */
export const timeZone = (date) => {
  const short = new Intl.DateTimeFormat([], { timeZoneName: "short" })
    .formatToParts(date).find((p) => p.type === "timeZoneName")?.value;
  const name = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return short ? `${name} (${short})` : name;
};
