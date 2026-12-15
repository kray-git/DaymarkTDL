const KEY = "daymark-demo-v1";
function plusMinutes(minutes) { return new Date(Date.now() + minutes * 60000).toISOString(); }
function daysAgo(days, hour = 10) { const date = new Date(); date.setDate(date.getDate() - days); const whole = Math.floor(hour); date.setHours(whole, Math.round((hour - whole) * 60), 0, 0); return date.toISOString(); }
function buildSeed() {
  const started = plusMinutes(-7), endStarted = plusMinutes(28);
  return {
    lists: [
      { id: "list-personal", name: "Personal" },
      { id: "list-work", name: "Work" },
      { id: "list-learning", name: "Learning" }
    ],
    tasks: [
      { id: "demo-started", listId: "list-work", title: "Polish the product launch story", scheduledStart: started, scheduledEnd: endStarted, startedAt: started, noteText: "Lead with the customer moment. Keep the opening concise, then show the before-and-after.", completedAt: null, completionMode: null, createdAt: started, updatedAt: started },
      { id: "demo-due", listId: "list-personal", title: "Take a proper lunch break", scheduledStart: plusMinutes(-12), scheduledEnd: plusMinutes(48), startedAt: null, noteText: "", completedAt: null, completionMode: null, createdAt: plusMinutes(-30), updatedAt: plusMinutes(-30) },
      { id: "demo-anytime", listId: "list-personal", title: "Reply to Alex", scheduledStart: null, scheduledEnd: null, startedAt: null, noteText: "", completedAt: null, completionMode: null, createdAt: plusMinutes(-5), updatedAt: plusMinutes(-5) },
      { id: "demo-upcoming", listId: "list-work", title: "Review the design handoff", scheduledStart: plusMinutes(112), scheduledEnd: plusMinutes(172), startedAt: null, noteText: "", completedAt: null, completionMode: null, createdAt: plusMinutes(-40), updatedAt: plusMinutes(-40) },
      { id: "demo-missed", listId: "list-learning", title: "Read a chapter on visual systems", scheduledStart: plusMinutes(-150), scheduledEnd: plusMinutes(-90), startedAt: null, noteText: "", completedAt: null, completionMode: null, createdAt: plusMinutes(-200), updatedAt: plusMinutes(-200) },
      { id: "demo-done", listId: "list-personal", title: "Write down three things that went well", scheduledStart: daysAgo(1, 9), scheduledEnd: daysAgo(1, 9.5), startedAt: daysAgo(1, 9), noteText: "A good conversation, a clear plan, and time outside.", completedAt: daysAgo(1, 9.35), completionMode: "started", createdAt: daysAgo(1, 8), updatedAt: daysAgo(1, 9.35) },
      { id: "demo-forced", listId: "list-work", title: "Send the weekly update", scheduledStart: daysAgo(2, 14), scheduledEnd: daysAgo(2, 15), startedAt: null, noteText: "", completedAt: daysAgo(2, 15.1), completionMode: "forced", createdAt: daysAgo(2, 13), updatedAt: daysAgo(2, 15.1) }
    ]
  };
}
export function loadDemo() {
  try {
    const stored = JSON.parse(localStorage.getItem(KEY));
    if (stored && Array.isArray(stored.lists) && Array.isArray(stored.tasks)) return stored;
  } catch { /* start with fresh sample data */ }
  const seed = buildSeed();
  saveDemo(seed);
  return seed;
}
export function saveDemo(data) { localStorage.setItem(KEY, JSON.stringify(data)); }
export function clearDemo() { localStorage.removeItem(KEY); }
