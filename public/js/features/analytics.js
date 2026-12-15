import { rangeStart } from "../domain.js";
export function summarize(tasks, range = "week", now = new Date()) {
  const start = rangeStart(range, now).getTime();
  const end = now.getTime();
  const hasSchedule = task => Boolean(task.scheduledStart && task.scheduledEnd);
  const inRange = tasks.filter(task => {
    const timestamp = task.completedAt ? new Date(task.completedAt).getTime() : new Date(task.scheduledEnd || task.createdAt || 0).getTime();
    return timestamp >= start && timestamp <= end;
  });
  const completed = inRange.filter(task => task.completedAt);
  const scheduled = inRange.filter(task => hasSchedule(task) && new Date(task.scheduledEnd).getTime() <= end);
  const scheduledCompleted = completed.filter(hasSchedule);
  const onTime = scheduledCompleted.filter(task => new Date(task.completedAt).getTime() <= new Date(task.scheduledEnd).getTime());
  const missed = inRange.filter(task => !task.completedAt && hasSchedule(task) && new Date(task.scheduledEnd).getTime() < end);
  const forced = completed.filter(task => task.completionMode === "forced");
  const daily = Array.from({ length: range === "week" ? 7 : new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate() }, (_, i) => ({ label: "", value: 0 }));
  const dayNames = new Intl.DateTimeFormat(undefined, { weekday: "short" });
  daily.forEach((day, i) => {
    const date = new Date(rangeStart(range, now));
    date.setDate(date.getDate() + i);
    day.label = range === "week" ? dayNames.format(date) : String(i + 1);
  });
  for (const task of completed) {
    const date = new Date(task.completedAt);
    const idx = range === "week" ? Math.floor((new Date(date.getFullYear(), date.getMonth(), date.getDate()) - new Date(rangeStart(range, now).getFullYear(), rangeStart(range, now).getMonth(), rangeStart(range, now).getDate())) / 86400000) : date.getDate() - 1;
    if (daily[idx]) daily[idx].value += 1;
  }
  return { completed: completed.length, scheduled: scheduled.length, onTime: onTime.length, missed: missed.length, forced: forced.length, daily, onTimeRate: scheduledCompleted.length ? Math.round(onTime.length / scheduledCompleted.length * 100) : 0 };
}
