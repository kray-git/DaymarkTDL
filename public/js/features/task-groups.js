import { classifyTask, countGroups } from "../domain.js";
export { classifyTask, countGroups };
export function groupTasks(tasks, now = Date.now()) {
  const groups = { upcoming: [], due: [], anytime: [], missed: [], completed: [] };
  for (const task of tasks) groups[classifyTask(task, now)].push(task);
  const sortByStart = (a, b) => new Date(a.scheduledStart) - new Date(b.scheduledStart);
  groups.anytime.sort((a, b) => new Date(b.createdAt || 0) - new Date(a.createdAt || 0));
  groups.upcoming.sort(sortByStart);
  groups.due.sort(sortByStart);
  groups.missed.sort((a, b) => new Date(b.scheduledEnd) - new Date(a.scheduledEnd));
  groups.completed.sort((a, b) => new Date(b.completedAt) - new Date(a.completedAt));
  return groups;
}
