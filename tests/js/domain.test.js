import test from "node:test";
import assert from "node:assert/strict";
import { classifyTask, countGroups, formatRemaining, localInputToIso, toLocalInputValue } from "../../public/js/domain.js";
import { groupTasks } from "../../public/js/features/task-groups.js";
import { summarize } from "../../public/js/features/analytics.js";

const epoch = new Date("2026-12-14T12:00:00.000Z").getTime();
const sample = (id, start, end, completedAt = null, startedAt = null) => ({ id, scheduledStart: new Date(start).toISOString(), scheduledEnd: new Date(end).toISOString(), completedAt, startedAt });

test("task groups respect upcoming, inclusive due boundary, missed, and completed precedence", () => {
  assert.equal(classifyTask(sample("u", epoch + 1000, epoch + 5000), epoch), "upcoming");
  assert.equal(classifyTask(sample("d", epoch - 1000, epoch), epoch), "due");
  assert.equal(classifyTask(sample("m", epoch - 5000, epoch - 1), epoch), "missed");
  assert.equal(classifyTask(sample("c", epoch + 1000, epoch + 5000, new Date(epoch).toISOString()), epoch), "completed");
});

test("unscheduled tasks live in Anytime and scheduled group partitions remain exclusive", () => {
  assert.equal(classifyTask({ id: "plain", scheduledStart: null, scheduledEnd: null }, epoch), "anytime");
  const tasks = [sample("u", epoch + 3000, epoch + 9000), sample("d", epoch - 1000, epoch + 9000), { id: "a", scheduledStart: null, scheduledEnd: null }, sample("m", epoch - 5000, epoch - 1), sample("c", epoch - 9000, epoch - 5000, new Date(epoch).toISOString())];
  const groups = groupTasks(tasks, epoch);
  assert.equal(Object.values(groups).flat().length, tasks.length);
  assert.equal(groups.due[0].id, "d");
  assert.equal(groups.anytime[0].id, "a");
  assert.equal(countGroups(tasks, epoch).anytime, 1);
  assert.equal(countGroups(tasks, epoch).completed, 1);
});

test("countdown clamps at zero and formats hours/minutes/seconds", () => {
  assert.equal(formatRemaining(new Date(epoch + 3_661_000), epoch), "01:01:01");
  assert.equal(formatRemaining(new Date(epoch - 1), epoch), "00:00:00");
});

test("local date-time input helpers round-trip an instant", () => {
  const iso = "2026-12-14T12:34:00.000Z";
  const local = toLocalInputValue(iso);
  assert.equal(new Date(localInputToIso(local)).getTime(), new Date(iso).getTime());
});

test("analytics includes completion totals and force completion breakdown", () => {
  const now = new Date("2026-12-14T12:00:00.000Z");
  const tasks = [
    { scheduledStart: "2026-12-14T08:00:00.000Z", scheduledEnd: "2026-12-14T09:00:00.000Z", startedAt: "2026-12-14T08:00:00.000Z", completedAt: "2026-12-14T08:40:00.000Z", completionMode: "started" },
    { scheduledStart: null, scheduledEnd: null, createdAt: "2026-12-14T08:00:00.000Z", startedAt: null, completedAt: "2026-12-14T08:30:00.000Z", completionMode: "standard" },
    { scheduledStart: "2026-12-14T09:00:00.000Z", scheduledEnd: "2026-12-14T10:00:00.000Z", startedAt: null, completedAt: "2026-12-14T10:10:00.000Z", completionMode: "forced" },
    { scheduledStart: "2026-12-14T10:00:00.000Z", scheduledEnd: "2026-12-14T11:00:00.000Z", completedAt: null }
  ];
  const result = summarize(tasks, "week", now);
  assert.equal(result.completed, 3);
  assert.equal(result.forced, 1);
  assert.equal(result.onTime, 1);
  assert.equal(result.onTimeRate, 50);
  assert.equal(result.missed, 1);
});
