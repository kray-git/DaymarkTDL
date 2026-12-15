export const GROUPS = ["upcoming", "due", "anytime", "missed", "completed"];
export function classifyTask(task, now = Date.now()) {
  if (task.completedAt) return "completed";
  const hasStart = Boolean(task.scheduledStart);
  const hasEnd = Boolean(task.scheduledEnd);
  if (!hasStart && !hasEnd) return "anytime";
  const start = new Date(task.scheduledStart).getTime();
  const end = new Date(task.scheduledEnd).getTime();
  if (!Number.isFinite(start) || !Number.isFinite(end)) return "upcoming";
  if (now < start) return "upcoming";
  if (now <= end) return "due";
  return "missed";
}
export function countGroups(tasks, now = Date.now()) {
  const counts = { upcoming: 0, due: 0, anytime: 0, missed: 0, completed: 0 };
  for (const task of tasks) counts[classifyTask(task, now)] += 1;
  return counts;
}
export function toLocalInputValue(date) {
  const d = new Date(date);
  const offset = d.getTimezoneOffset() * 60000;
  return new Date(d.getTime() - offset).toISOString().slice(0, 16);
}
export function localInputToIso(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}
export function formatTime(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(new Date(value));
}
export function formatDate(value, options = {}) {
  if (!value) return "";
  return new Intl.DateTimeFormat(undefined, options).format(new Date(value));
}
export function formatRange(start, end) {
  const d1 = new Date(start), d2 = new Date(end);
  const sameDay = d1.toDateString() === d2.toDateString();
  const date = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(d1);
  return `${date} · ${formatTime(start)}–${sameDay ? formatTime(end) : `${formatDate(end, { month: "short", day: "numeric" })} ${formatTime(end)}`}`;
}
export function formatRemaining(end, now = Date.now()) {
  const seconds = Math.max(0, Math.floor((new Date(end).getTime() - now) / 1000));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}
export function rangeStart(range, now = new Date()) {
  const start = new Date(now);
  if (range === "month") start.setDate(1);
  else {
    const day = (start.getDay() + 6) % 7;
    start.setDate(start.getDate() - day);
  }
  start.setHours(0, 0, 0, 0);
  return start;
}
export function safeText(value = "") {
  return String(value).replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}
