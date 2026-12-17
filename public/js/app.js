import { authReady, watchAuth, getCurrentUser, signUp, signIn, signInWithGoogle, signOut, sendResetEmail, resendVerification, refreshCurrentUser } from "./auth.js";
import { apiRequest } from "./api-client.js";
import { loadDemo, saveDemo, clearDemo } from "./demo-store.js";
import { GROUPS, classifyTask, countGroups, formatDate, formatRange, formatRemaining, formatTime, localInputToIso, safeText, toLocalInputValue } from "./domain.js";
import { summarize } from "./features/analytics.js";
import { groupTasks } from "./features/task-groups.js";
import { queueNoteSave } from "./features/notes.js";
import { normalizeThemePreference, resolveTheme } from "./features/theme.js";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const refs = {
  auth: $("#auth-screen"), verify: $("#verify-screen"), shell: $("#app-shell"), view: $("#view-container"),
  authForm: $("#auth-form"), authHeading: $("#auth-heading"), authSubtitle: $("#auth-subtitle"), authError: $("#auth-error"), authSubmit: $("#auth-submit"),
  authEmail: $("#auth-email"), authPassword: $("#auth-password"), authSwitch: $("#auth-switch"), authSwitchCopy: $("#auth-switch-copy"),
  authSwitcher: $("#auth-switch"), demoBanner: $("#demo-banner"), taskDialog: $("#task-dialog"), taskForm: $("#task-form"), listDialog: $("#list-dialog"), listForm: $("#list-form"),
  confirmDialog: $("#confirm-dialog"), actionsDialog: $("#actions-dialog"), toast: $("#toast-region")
};
const state = {
  mode: "auth", authMode: "signin", user: null, lists: [], tasks: [], view: "tasks", group: "all", listId: "all", range: "week", editingTaskId: null, editingListId: null, actionTarget: null, pendingConfirmation: null, pendingCompleteId: null, noteTimers: new Map()
};
const groupLabels = { upcoming: "Upcoming", due: "Due", anytime: "Anytime", missed: "Missed", completed: "Completed" };
const groupDescriptions = { upcoming: "A little preparation goes a long way.", due: "The right moment to begin is now.", anytime: "No schedule needed. Pick one up whenever it suits you.", missed: "No judgment. Decide what deserves another try.", completed: "A record of the things you made happen." };
const listColors = ["#c4e87a", "#f6af7a", "#94b9e5", "#db9cc4", "#b8a2e3"];
const MAX_LISTS = 25;
const THEME_STORAGE_KEY = "daymark-theme";
let themePreference = "system";
try { themePreference = normalizeThemePreference(localStorage.getItem(THEME_STORAGE_KEY)); } catch {}
const systemThemeQuery = window.matchMedia?.("(prefers-color-scheme: dark)");
function applyTheme() {
  const theme = resolveTheme(themePreference, Boolean(systemThemeQuery?.matches));
  document.documentElement.dataset.theme = theme;
  const themeColor = document.querySelector('meta[name="theme-color"]');
  if (themeColor) themeColor.content = theme === "dark" ? "#111914" : "#f5f6f2";
}
function setThemePreference(preference) {
  themePreference = normalizeThemePreference(preference);
  try { localStorage.setItem(THEME_STORAGE_KEY, themePreference); } catch {}
  applyTheme();
}
applyTheme();
systemThemeQuery?.addEventListener?.("change", () => { if (themePreference === "system") applyTheme(); });

function showOnly(screen) {
  refs.auth.hidden = screen !== "auth";
  refs.verify.hidden = screen !== "verify";
  refs.shell.hidden = screen !== "app";
}
function toast(message, kind = "success", subtitle = "") {
  const node = document.createElement("div");
  node.className = `toast ${kind === "error" ? "error" : ""}`;
  node.innerHTML = `${safeText(message)}${subtitle ? `<span class="toast-sub">${safeText(subtitle)}</span>` : ""}`;
  refs.toast.append(node);
  setTimeout(() => node.remove(), 3400);
}
function setAuthError(message = "") {
  refs.authError.textContent = message;
  refs.authError.hidden = !message;
}
function authMessage(error) {
  const code = error?.code || "";
  const map = {
    "auth/invalid-credential": "That email and password don't match. Try again or reset your password.",
    "auth/user-not-found": "No account found for that email. Create an account to get started.",
    "auth/wrong-password": "That password doesn't match this account.",
    "auth/email-already-in-use": "An account already uses this email. Try signing in instead.",
    "auth/weak-password": "Choose a stronger password with at least 8 characters.",
    "auth/invalid-email": "Enter a valid email address.",
    "auth/popup-closed-by-user": "The Google sign-in window was closed before you finished.",
    "auth/account-exists-with-different-credential": "This email already uses another sign-in method. Sign in with that method first.",
    "auth/operation-not-allowed": "This sign-in method isn't enabled in Firebase yet.",
    "auth/network-request-failed": "Connection problem. Check your internet and try again."
  };
  return map[code] || error?.message || "Something went wrong. Please try again.";
}
function updateAuthMode() {
  const signup = state.authMode === "signup";
  refs.authHeading.textContent = signup ? "Make space for more." : "Welcome back.";
  refs.authSubtitle.textContent = signup ? "Create your private workspace and start with one small step." : "Sign in to pick up where you left off.";
  refs.authSubmit.innerHTML = signup ? 'Create account <span>→</span>' : 'Sign in <span>→</span>';
  refs.authSwitchCopy.textContent = signup ? "Already have an account?" : "New to Daymark?";
  refs.authSwitcher.textContent = signup ? "Sign in" : "Create an account";
  refs.authPassword.autocomplete = signup ? "new-password" : "current-password";
  $("#forgot-password").hidden = signup;
  setAuthError("");
}
function updateDate() {
  const today = new Date();
  $("#today-date").textContent = new Intl.DateTimeFormat(undefined, { weekday: "short", month: "short", day: "numeric" }).format(today);
}
function initialName() {
  const raw = state.user?.displayName || state.user?.email?.split("@")[0] || (state.mode === "demo" ? "Ceee" : "Your space");
  return raw.split(/[ ._-]/)[0] || "there";
}
function initials() { return initialName().slice(0, 1).toUpperCase(); }
function saveCurrentDemo() { if (state.mode === "demo") saveDemo({ lists: state.lists, tasks: state.tasks }); }
async function connectWorkspace(user) {
  state.mode = "live";
  state.user = user;
  state.view = "tasks";
  state.group = "all";
  state.listId = "all";
  showOnly("app");
  refs.demoBanner.hidden = true;
  try {
    const data = await apiRequest("/bootstrap");
    state.lists = data.lists || [];
    state.tasks = data.tasks || [];
    render();
  } catch (error) {
    state.lists = [];
    state.tasks = [];
    render();
    toast("Couldn't load your workspace", "error", error.message);
  }
}
function enterDemo() {
  state.mode = "demo";
  state.user = { displayName: "Ceee", email: "demo@daymark.local", emailVerified: true, providerData: [{ providerId: "demo" }] };
  const data = loadDemo();
  state.lists = data.lists;
  state.tasks = data.tasks;
  state.view = "tasks";
  state.group = "all";
  state.listId = "all";
  refs.demoBanner.hidden = false;
  showOnly("app");
  render();
}
function exitDemo() {
  clearDemo();
  state.mode = "auth";
  state.user = null;
  state.lists = [];
  state.tasks = [];
  showOnly("auth");
  updateAuthMode();
}
function navigate(view) {
  state.view = view;
  if (view === "tasks") state.group = "all";
  $("#sidebar").classList.remove("mobile-open");
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
function listName(id) { return (id && state.lists.find(list => list.id === id)?.name) || "No list"; }
function filteredTasks() {
  if (state.listId === "all") return state.tasks;
  if (state.listId === "none") return state.tasks.filter(task => !task.listId);
  return state.tasks.filter(task => task.listId === state.listId);
}
function renderSidebar() {
  const counts = countGroups(state.tasks);
  $("#nav-open-count").textContent = String(counts.upcoming + counts.due + counts.anytime + counts.missed);
  const listNav = $("#list-nav");
  listNav.innerHTML = `<button class="list-nav-item ${state.listId === "all" ? "active" : ""}" data-list="all"><span class="list-color"></span><span>All tasks</span><span class="list-items-count">${state.tasks.length}</span></button>` + state.lists.map((list, index) => {
    const count = state.tasks.filter(task => task.listId === list.id && !task.completedAt).length;
    return `<div class="list-nav-row"><button class="list-nav-item ${state.listId === list.id ? "active" : ""}" data-list="${safeText(list.id)}"><span class="list-color" style="background:${listColors[index % listColors.length]}"></span><span>${safeText(list.name)}</span><span class="list-items-count">${count}</span></button><button class="icon-button tiny list-menu" data-list-menu="${safeText(list.id)}" aria-label="Options for ${safeText(list.name)}">···</button></div>`;
  }).join("");
  const listLimitReached = state.lists.length >= MAX_LISTS;
  const addListButton = $("#add-list");
  const addListInline = $("#new-list-inline");
  addListButton.disabled = listLimitReached;
  addListButton.title = listLimitReached ? `List limit reached (${MAX_LISTS}/${MAX_LISTS})` : "Create a list";
  addListButton.setAttribute("aria-label", listLimitReached ? `List limit reached, ${MAX_LISTS} of ${MAX_LISTS}` : "Create a list");
  addListInline.disabled = listLimitReached;
  addListInline.textContent = listLimitReached ? `List limit reached (${MAX_LISTS}/${MAX_LISTS})` : "＋ Add a list";
  $("#sidebar-name").textContent = state.mode === "demo" ? "Demo workspace" : (state.user?.displayName || state.user?.email || "Your workspace");
  $("#sidebar-email").textContent = state.mode === "demo" ? "Changes stay in this browser" : (state.user?.email || "Signed in");
  $("#sidebar-avatar").textContent = initials();
  $("#top-profile").textContent = initials();
  $$(".nav-link,.mobile-nav-link").forEach(button => button.classList.toggle("active", button.dataset.view === state.view));
  $("#breadcrumb-view").textContent = { tasks: "My tasks", analytics: "Analytics", profile: "Profile" }[state.view] || "My tasks";
}
function render() {
  updateDate();
  renderSidebar();
  if (state.view === "analytics") renderAnalytics();
  else if (state.view === "profile") renderProfile();
  else renderTasks();
}
function groupTab(label, key, count, selected) {
  return `<button class="group-tab ${selected ? "active" : ""}" data-group-filter="${key}">${label}<span class="tab-count">${count}</span></button>`;
}
function taskCard(task) {
  const group = classifyTask(task);
  const scheduled = Boolean(task.scheduledStart && task.scheduledEnd);
  const started = Boolean(task.startedAt);
  const completed = Boolean(task.completedAt);
  const canStart = group === "due" || group === "anytime";
  const timeText = scheduled ? formatRange(task.scheduledStart, task.scheduledEnd) : "";
  const startButton = canStart ? `<button class="task-start ${started ? "resume" : ""}" data-start="${safeText(task.id)}">${started ? "↗ Resume" : "▶ Start"}</button>` : "";
  const sessionLine = scheduled
    ? `<div class="countdown-line"><span class="countdown-dot" style="${group === "missed" || completed ? "background:#b0b9ae;box-shadow:none" : ""}"></span><span>${completed ? "Completed session" : group === "missed" ? "Time’s up" : "Time left"}</span><span class="countdown-time" data-countdown="${safeText(task.id)}">${completed ? "Done" : formatRemaining(task.scheduledEnd)}</span></div>`
    : `<div class="countdown-line"><span class="countdown-dot"></span><span>${completed ? "Completed" : "Started · no schedule"}</span></div>`;
  const noteArea = started ? `<div class="task-note-wrap">${sessionLine}<textarea class="note-input" data-note="${safeText(task.id)}" maxlength="2000" placeholder="Capture a thought while it’s fresh…" aria-label="Notes for ${safeText(task.title)}">${safeText(task.noteText || "")}</textarea><div class="note-status" data-note-status="${safeText(task.id)}">${task.noteText ? "Saved" : "Only you can see these notes"}</div></div>` : "";
  const scheduleMeta = scheduled
    ? `<span>${safeText(formatDate(task.scheduledStart, { weekday: "short", month: "short", day: "numeric" }))}</span><span class="meta-sep"></span><span>${safeText(timeText)}</span><span class="meta-sep"></span>`
    : '<span class="task-list-tag">Anytime</span>';
  const statusText = completed ? "Done" : group === "missed" ? "Overdue" : group === "upcoming" ? `In ${Math.max(1, Math.ceil((new Date(task.scheduledStart) - Date.now()) / 60000))}m` : group === "anytime" ? (started ? "In progress" : "Anytime") : started ? "In progress" : "Ready";
  return `<article class="task-card ${completed ? "is-completed" : ""}" data-task-card="${safeText(task.id)}"><input class="task-check" type="checkbox" ${completed ? "checked" : ""} data-complete="${safeText(task.id)}" aria-label="${completed ? "Reopen" : "Complete"} ${safeText(task.title)}"><div class="task-copy"><span class="task-title">${safeText(task.title)}</span><div class="task-meta">${scheduleMeta}${task.listId ? `<span class="task-list-tag">${safeText(listName(task.listId))}</span>` : ""}${task.completionMode === "forced" ? '<span class="task-list-tag">Force completed</span>' : ""}</div>${noteArea}</div><div class="task-actions"><span class="task-time">${statusText}</span>${startButton}<button class="icon-button task-more" data-task-menu="${safeText(task.id)}" aria-label="Task options for ${safeText(task.title)}">···</button></div></article>`;
}
function emptyTaskState() {
  const hasLists = state.lists.length > 0;
  const heading = state.listId === "none" ? "Nothing loose right now."
    : hasLists ? (state.listId === "all" ? "Your page is clear." : "Nothing on this list yet.") : "Start with a task.";
  const copy = state.listId === "none" ? "Every task is filed somewhere."
    : hasLists ? "Add a task, with or without a time window."
    : "Add your first task, with or without a time window. Lists are optional, so you can file it later.";
  return `<div class="empty-state"><div class="empty-illustration">✧</div><h3>${heading}</h3><p>${copy}</p><button class="button button-primary" id="empty-add-task">＋ Create a task</button>${hasLists ? "" : '<button class="button button-subtle" id="empty-add-list">Create a list</button>'}</div>`;
}
function renderTasks() {
  const all = filteredTasks();
  const groups = groupTasks(all);
  const counts = countGroups(all);
  const activeCount = counts.upcoming + counts.due + counts.anytime + counts.missed;
  const completeCount = counts.completed;
  const selectedGroup = state.group;
  const shown = selectedGroup === "all" ? ["due", "anytime", "upcoming", "missed", "completed"].filter(key => groups[key].length) : [selectedGroup];
  const title = state.listId === "all" ? "Your tasks, in good time." : state.listId === "none" ? "Loose ends, in good time." : `${safeText(listName(state.listId))}, in good time.`;
  const greeting = new Date().getHours() < 12 ? "Good morning" : new Date().getHours() < 18 ? "Good afternoon" : "Good evening";
  const focusCopy = counts.due ? `${counts.due} task${counts.due === 1 ? " is" : "s are"} in your window. Pick one and begin.` : counts.upcoming ? "Your next task is on the horizon. You have a little room to breathe." : counts.anytime ? `${counts.anytime} task${counts.anytime === 1 ? " is" : "s are"} ready whenever you are.` : "A clear page. Choose what matters next.";
  refs.view.innerHTML = `
    <div class="page-heading"><div><p class="eyebrow">${greeting.toUpperCase()}, ${safeText(initialName().toUpperCase())}</p><h1>${title}</h1><p class="page-subtitle">Small, steady progress adds up. Take the next right step.</p></div><button id="new-task-button" class="button button-primary">＋ New task <span>→</span></button></div>
    <div class="overview-grid"><section class="focus-card"><div class="focus-copy"><p class="eyebrow">A MOMENT FOR YOU</p><h2>${counts.due ? "Start where you are." : "Make today your own."}</h2><p>${focusCopy}</p></div><div class="focus-illustration" aria-hidden="true"><div class="focus-ring"></div><div class="focus-center">✦</div></div></section><section class="stat-card"><div class="stat-top"><span>Open commitments</span><span class="stat-icon">◷</span></div><div class="stat-value">${activeCount}</div><div class="stat-foot"><strong>${completeCount} complete</strong> · You’re building momentum</div></section></div>
    <div class="group-tabs" role="tablist" aria-label="Filter tasks">${groupTab("All", "all", all.length, selectedGroup === "all")}${GROUPS.map(key => groupTab(groupLabels[key], key, counts[key], selectedGroup === key)).join("")}</div>
    <div class="tasks-toolbar"><h2>${selectedGroup === "all" ? "Your rhythm" : groupLabels[selectedGroup]}</h2><div class="toolbar-filter"><span>Showing</span><select id="task-list-filter" class="list-select" aria-label="Filter by list"><option value="all">All lists</option>${state.tasks.some(task => !task.listId) ? `<option value="none" ${state.listId === "none" ? "selected" : ""}>No list</option>` : ""}${state.lists.map(list => `<option value="${safeText(list.id)}" ${state.listId === list.id ? "selected" : ""}>${safeText(list.name)}</option>`).join("")}</select></div></div>
    ${!all.length ? emptyTaskState() : shown.map(key => `<section class="group-section" data-group="${key}"><h3 class="group-section-title"><span class="group-pill"></span>${groupLabels[key]}<span style="font-weight:500;color:#9aa39b;letter-spacing:0">${groups[key].length}</span></h3><div class="task-stack">${groups[key].map(taskCard).join("")}</div></section>`).join("")}
    ${all.length && selectedGroup !== "all" && groups[selectedGroup].length === 0 ? `<div class="empty-state"><div class="empty-illustration">✧</div><h3>Nothing in ${groupLabels[selectedGroup].toLowerCase()}.</h3><p>${safeText(groupDescriptions[selectedGroup])}</p>${selectedGroup === "upcoming" || selectedGroup === "due" || selectedGroup === "anytime" ? '<button class="button button-primary" id="empty-add-task">＋ Create a task</button>' : ""}</div>` : ""}`;
}
function renderAnalytics() {
  const stats = summarize(state.tasks, state.range);
  const maxBar = Math.max(1, ...stats.daily.map(day => day.value));
  const chartDays = state.range === "month" ? stats.daily.filter((_, i) => i % Math.max(1, Math.ceil(stats.daily.length / 10)) === 0 || i === stats.daily.length - 1) : stats.daily;
  refs.view.innerHTML = `<div class="analytics-hero"><div><p class="eyebrow">LOOK HOW FAR YOU’VE COME</p><h1 class="page-heading" style="padding:0;font-size:30px">Your progress, at a glance.</h1><p class="page-subtitle">Useful signals, not a score. Every small finish counts.</p></div><div class="range-switch" role="group" aria-label="Analytics date range"><button class="range-button ${state.range === "week" ? "active" : ""}" data-range="week">This week</button><button class="range-button ${state.range === "month" ? "active" : ""}" data-range="month">This month</button></div></div>
    <div class="analytics-grid"><article class="analytics-stat"><span class="stat-icon">✓</span><div class="stat-value">${stats.completed}</div><div class="stat-foot">Tasks completed</div></article><article class="analytics-stat"><span class="stat-icon">↗</span><div class="stat-value">${stats.onTimeRate}%</div><div class="stat-foot">On time · among scheduled completed</div></article><article class="analytics-stat"><span class="stat-icon">◷</span><div class="stat-value">${stats.missed}</div><div class="stat-foot">Still open past deadline</div></article><article class="analytics-stat"><span class="stat-icon">↗</span><div class="stat-value">${stats.forced}</div><div class="stat-foot">Completed without starting</div></article></div>
    <div class="analytics-panels"><section class="panel"><div class="panel-head"><h2>Completed over time</h2><span>${state.range === "week" ? "Daily · this week" : "Daily · this month"}</span></div><div class="chart-bars" role="img" aria-label="Completed task counts by day: ${chartDays.map(day => `${day.label} ${day.value}`).join(", ")}">${chartDays.map(day => `<div class="bar-column"><div class="bar-value"><i style="height:${Math.max(day.value ? 12 : 3, day.value / maxBar * 100)}%"></i></div><small>${safeText(day.label)}</small></div>`).join("")}</div><p class="chart-caption">A gentle look at tasks completed in the selected period.</p></section><section class="panel"><div class="panel-head"><h2>What shaped your week</h2><span>Selected period</span></div><div class="analytics-breakdown"><div class="breakdown-row"><span class="breakdown-mark"></span><div class="breakdown-copy"><span>Completed</span><strong>${stats.completed}</strong></div></div><div class="breakdown-row"><span class="breakdown-mark"></span><div class="breakdown-copy"><span>On time</span><strong>${stats.onTime}</strong></div></div><div class="breakdown-row"><span class="breakdown-mark"></span><div class="breakdown-copy"><span>Missed</span><strong>${stats.missed}</strong></div></div><div class="breakdown-row"><span class="breakdown-mark"></span><div class="breakdown-copy"><span>Force completed</span><strong>${stats.forced}</strong></div></div></div><p class="chart-caption">Completed totals include scheduled and anytime tasks; on-time rate uses scheduled completions only. The timer reflects a saved Start event, not continuous work.</p></section></div>`;
}
function renderProfile() {
  const provider = state.mode === "demo" ? "Interactive demo" : (state.user?.providerData?.map(item => item.providerId).filter(id => id !== "firebase").join(", ") || "Email and password").replace("google.com", "Google");
  const email = state.user?.email || "Not available";
  const verified = Boolean(state.user?.emailVerified);
  refs.view.innerHTML = `<div class="page-heading"><div><p class="eyebrow">YOUR CORNER OF DAYMARK</p><h1>Profile & preferences.</h1><p class="page-subtitle">A few details about the person behind the plans.</p></div></div><div class="profile-layout"><section class="profile-card"><div class="profile-identity"><div class="profile-avatar">${safeText(initials())}</div><div><h2>${safeText(state.user?.displayName || email.split("@")[0])}</h2><p>${safeText(email)}</p></div></div><div class="profile-details"><div><span class="detail-label">Sign-in method</span><span class="detail-value">${safeText(provider)}</span></div><div><span class="detail-label">Email status</span><span class="verified-badge">${verified ? "✓ Verified" : "! Not verified"}</span></div><div><span class="detail-label">Timezone</span><span class="detail-value">${safeText(Intl.DateTimeFormat().resolvedOptions().timeZone || "Local time")}</span></div><div><span class="detail-label">Workspace</span><span class="detail-value">${state.mode === "demo" ? "Demo · this browser" : "Private to your account"}</span></div></div><section class="preference-row"><div><strong>Appearance</strong><p>Choose Light, Dark, or follow your device setting.</p></div><label class="visually-hidden" for="theme-preference">Appearance</label><select id="theme-preference" class="input theme-select"><option value="system" ${themePreference === "system" ? "selected" : ""}>System</option><option value="light" ${themePreference === "light" ? "selected" : ""}>Light mode</option><option value="dark" ${themePreference === "dark" ? "selected" : ""}>Dark mode</option></select></section><div class="profile-actions">${state.mode === "live" && provider.toLowerCase().includes("password") ? '<button id="profile-reset-password" class="button button-subtle">Send password reset</button>' : ""}<button id="profile-signout" class="button button-subtle">${state.mode === "demo" ? "Exit demo" : "Sign out"}</button></div></section><aside class="profile-aside"><p class="eyebrow" style="color:#a5bd9d">YOUR NOTES STAY YOURS</p><h3>A private place to think.</h3><p>Task notes are available after you start a task. They’re saved with that task and scoped to your account.</p><button class="button" data-view="tasks">Back to my tasks <span>→</span></button></aside></div>`;
}
function openTaskDialog(task = null) {
  state.editingTaskId = task?.id || null;
  $("#task-dialog-title").textContent = task ? "Edit your task" : "Create a task";
  $("#task-save").innerHTML = task ? 'Save changes <span>→</span>' : 'Save task <span>→</span>';
  $("#task-title").value = task?.title || "";
  $("#task-list").innerHTML = `<option value="" ${task && task.listId ? "" : "selected"}>No list</option>` + state.lists.map(list => `<option value="${safeText(list.id)}" ${task?.listId === list.id ? "selected" : ""}>${safeText(list.name)}</option>`).join("");
  const now = new Date();
  const start = task?.scheduledStart ? new Date(task.scheduledStart) : new Date(now.getTime() + 15 * 60000);
  const end = task?.scheduledEnd ? new Date(task.scheduledEnd) : new Date(start.getTime() + 45 * 60000);
  $("#task-start").value = toLocalInputValue(start);
  $("#task-end").value = toLocalInputValue(end);
  $("#schedule-enabled").checked = Boolean(task?.scheduledStart && task?.scheduledEnd);
  updateScheduleFields();
  $("#task-form-error").hidden = true;
  refs.taskDialog.showModal();
  setTimeout(() => $("#task-title").focus(), 30);
}
function updateScheduleFields() {
  const enabled = $("#schedule-enabled").checked;
  $("#schedule-fields").hidden = !enabled;
  $("#task-start").required = enabled;
  $("#task-end").required = enabled;
}
function openListDialog(list = null) {
  if (!list && state.lists.length >= MAX_LISTS) { toast("List limit reached", "error", `You can have up to ${MAX_LISTS} lists. Delete one to make room.`); return; }
  state.editingListId = list?.id || null;
  $("#list-name").value = list?.name || "";
  $("#list-dialog-title").textContent = list ? "Rename your list" : "Create a list";
  $("#list-save").textContent = list ? "Save changes" : "Create list";
  refs.listDialog.showModal(); setTimeout(() => $("#list-name").focus(), 30);
}
async function createTask(form) {
  const title = $("#task-title").value.trim();
  const listId = $("#task-list").value || null;
  const hasSchedule = $("#schedule-enabled").checked;
  const start = hasSchedule ? localInputToIso($("#task-start").value) : null;
  const end = hasSchedule ? localInputToIso($("#task-end").value) : null;
  const errorNode = $("#task-form-error");
  const startDate = start ? new Date(start) : null, endDate = end ? new Date(end) : null;
  if (!title || (hasSchedule && (!start || !end || !(endDate > startDate)))) {
    errorNode.textContent = !title ? "Add a short title for your task." : "The end time needs to be later than the start time.";
    errorNode.hidden = false; return;
  }
  const task = { title, listId, scheduledStart: start, scheduledEnd: end, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone };
  try {
    if (state.mode === "demo") {
      if (state.editingTaskId) {
        const old = state.tasks.find(item => item.id === state.editingTaskId);
        Object.assign(old, task, { updatedAt: new Date().toISOString() });
      } else state.tasks.unshift({ ...task, id: `demo-${crypto.randomUUID()}`, startedAt: null, noteText: "", completedAt: null, completionMode: null, createdAt: new Date().toISOString(), updatedAt: new Date().toISOString() });
      saveCurrentDemo();
    } else if (state.editingTaskId) {
      await apiRequest(`/tasks/${encodeURIComponent(state.editingTaskId)}`, { method: "PATCH", body: JSON.stringify(task) });
      const old = state.tasks.find(item => item.id === state.editingTaskId);
      if (old) Object.assign(old, task);
    } else {
      const created = await apiRequest("/tasks", { method: "POST", body: JSON.stringify(task) });
      state.tasks.unshift(created.task);
    }
    refs.taskDialog.close();
    render();
    toast(state.editingTaskId ? "Task updated" : "Task added", "success", hasSchedule ? "Your time window is ready." : "Pick it up whenever you are ready.");
  } catch (error) { errorNode.textContent = error.message; errorNode.hidden = false; }
}
async function createList() {
  const name = $("#list-name").value.trim();
  if (!name) return;
  try {
    if (state.editingListId) {
      const list = state.lists.find(item => item.id === state.editingListId);
      if (state.mode === "demo") { list.name = name; saveCurrentDemo(); }
      else await apiRequest(`/lists/${encodeURIComponent(list.id)}`, { method: "PATCH", body: JSON.stringify({ name }) });
      refs.listDialog.close(); render(); toast("List renamed", "success", `“${name}” is ready.`);
      return;
    }
    let list;
    if (state.mode === "demo") { list = { id: `demo-list-${crypto.randomUUID()}`, name }; state.lists.push(list); saveCurrentDemo(); }
    else { const data = await apiRequest("/lists", { method: "POST", body: JSON.stringify({ name }) }); list = data.list; state.lists.push(list); }
    state.listId = list.id;
    refs.listDialog.close(); render(); toast("List created", "success", `${name} is ready for a task.`);
  } catch (error) {
    toast("Couldn't save the list", "error", error.message);
    if (state.lists.length >= MAX_LISTS) renderSidebar();
  }
}
function openActions(type, id) {
  state.actionTarget = { type, id };
  const item = type === "list" ? state.lists.find(entry => entry.id === id) : state.tasks.find(entry => entry.id === id);
  if (!item) return;
  $("#actions-title").textContent = type === "list" ? item.name : "Task options";
  $("#action-options").innerHTML = type === "list"
    ? `<button class="action-option" data-action="rename-list"><span class="action-symbol">✎</span>Rename list</button><button class="action-option danger" data-action="delete-list"><span class="action-symbol">×</span>Delete list and its tasks</button>`
    : `<button class="action-option" data-action="edit-task"><span class="action-symbol">✎</span>Edit task details</button><button class="action-option danger" data-action="delete-task"><span class="action-symbol">×</span>Delete this task</button>`;
  refs.actionsDialog.showModal();
}
function askConfirmation({ title, copy, label, kind, id }) {
  state.pendingConfirmation = { kind, id };
  $("#confirm-title").textContent = title;
  $("#confirm-copy").textContent = copy;
  $("#confirm-yes").textContent = label;
  refs.confirmDialog.showModal();
}
async function deleteList(id) {
  const list = state.lists.find(item => item.id === id);
  if (!list) return;
  try {
    if (state.mode === "demo") { state.tasks = state.tasks.filter(task => task.listId !== id); state.lists = state.lists.filter(item => item.id !== id); saveCurrentDemo(); }
    else await apiRequest(`/lists/${encodeURIComponent(id)}`, { method: "DELETE" });
    state.tasks = state.tasks.filter(task => task.listId !== id); state.lists = state.lists.filter(item => item.id !== id);
    if (state.listId === id) state.listId = "all";
    render(); toast("List deleted", "success", "Its tasks were removed too.");
  } catch (error) { toast("Couldn't delete the list", "error", error.message); }
}
async function startTask(id) {
  const task = state.tasks.find(item => item.id === id);
  if (!task || !["due", "anytime"].includes(classifyTask(task))) return;
  try {
    if (state.mode === "demo") { task.startedAt ||= new Date().toISOString(); task.updatedAt = new Date().toISOString(); saveCurrentDemo(); }
    else { const result = await apiRequest(`/tasks/${encodeURIComponent(id)}/start`, { method: "POST", body: "{}" }); Object.assign(task, result.task); }
    render(); toast("Task started", "success", task.scheduledStart ? "Your notes are ready below the countdown." : "Your notes are ready below.");
  } catch (error) { toast("Couldn't start this task", "error", error.message); }
}
async function setComplete(task, force = false) {
  try {
    if (state.mode === "demo") {
      task.completedAt = new Date().toISOString(); task.completionMode = task.startedAt ? "started" : force ? "forced" : "standard"; task.updatedAt = task.completedAt; saveCurrentDemo();
    } else {
      const result = await apiRequest(`/tasks/${encodeURIComponent(task.id)}/complete`, { method: "POST", body: JSON.stringify({ force }) });
      Object.assign(task, result.task);
    }
    render(); toast(task.completionMode === "forced" ? "Marked complete" : "Nicely done", "success", "One thoughtful step at a time.");
  } catch (error) { toast("Couldn't complete the task", "error", error.message); }
}
async function reopenTask(task) {
  try {
    if (state.mode === "demo") { task.completedAt = null; task.completionMode = null; task.updatedAt = new Date().toISOString(); saveCurrentDemo(); }
    else { const result = await apiRequest(`/tasks/${encodeURIComponent(task.id)}/reopen`, { method: "POST", body: "{}" }); Object.assign(task, result.task); }
    render(); toast("Task reopened", "success", "It’s back in the group that fits its schedule.");
  } catch (error) { toast("Couldn't reopen the task", "error", error.message); }
}
async function saveNote(task, value) {
  if (state.mode === "demo") { task.noteText = value; task.updatedAt = new Date().toISOString(); saveCurrentDemo(); return; }
  await apiRequest(`/tasks/${encodeURIComponent(task.id)}/note`, { method: "PATCH", body: JSON.stringify({ noteText: value }) });
  task.noteText = value;
}
async function deleteTask(task) {
  try {
    if (state.mode === "demo") { state.tasks = state.tasks.filter(item => item.id !== task.id); saveCurrentDemo(); }
    else await apiRequest(`/tasks/${encodeURIComponent(task.id)}`, { method: "DELETE" });
    state.tasks = state.tasks.filter(item => item.id !== task.id); render(); toast("Task deleted");
  } catch (error) { toast("Couldn't delete task", "error", error.message); }
}
function onMainClick(event) {
  if (event.target.closest("#profile-signout")) { state.mode === "demo" ? exitDemo() : signOut(); return; }
  if (event.target.closest("#profile-reset-password")) { sendResetEmail(state.user.email).then(() => toast("Reset email sent", "success", "Check your inbox.")).catch(error => toast("Couldn't send reset email", "error", authMessage(error))); return; }
  const viewButton = event.target.closest("[data-view]");
  if (viewButton) { navigate(viewButton.dataset.view); return; }
  const group = event.target.closest("[data-group-filter]");
  if (group) { state.group = group.dataset.groupFilter; renderTasks(); return; }
  const range = event.target.closest("[data-range]");
  if (range) { state.range = range.dataset.range; renderAnalytics(); return; }
  const add = event.target.closest("#new-task-button,#empty-add-task");
  if (add) { openTaskDialog(); return; }
  const addList = event.target.closest("#empty-add-list");
  if (addList) { openListDialog(); return; }
  const start = event.target.closest("[data-start]");
  if (start) { startTask(start.dataset.start); return; }
  const edit = event.target.closest("[data-edit]");
  if (edit) { const task = state.tasks.find(item => item.id === edit.dataset.edit); if (task) openTaskDialog(task); return; }
  const listMenu = event.target.closest("[data-list-menu]");
  if (listMenu) { event.stopPropagation(); openActions("list", listMenu.dataset.listMenu); return; }
  const taskMenu = event.target.closest("[data-task-menu]");
  if (taskMenu) { openActions("task", taskMenu.dataset.taskMenu); return; }
  const list = event.target.closest("[data-list]");
  if (list) { state.listId = list.dataset.list; state.group = "all"; render(); return; }
}
function onMainChange(event) {
  const themeSelect = event.target.closest("#theme-preference");
  if (themeSelect) { setThemePreference(themeSelect.value); return; }
  const checkbox = event.target.closest("[data-complete]");
  if (checkbox) {
    const task = state.tasks.find(item => item.id === checkbox.dataset.complete);
    if (!task) return;
    if (task.completedAt) reopenTask(task);
    else if (!task.startedAt && classifyTask(task) !== "anytime") {
      state.pendingCompleteId = task.id;
      askConfirmation({ title: "Complete without starting?", copy: `You haven’t started “${task.title}”. Complete it anyway?`, label: "Complete anyway", kind: "force-complete", id: task.id });
    } else setComplete(task, false);
    return;
  }
  const select = event.target.closest("#task-list-filter");
  if (select) { state.listId = select.value; renderTasks(); }
}
function onMainInput(event) {
  const note = event.target.closest("[data-note]");
  if (!note) return;
  const task = state.tasks.find(item => item.id === note.dataset.note);
  if (!task || !task.startedAt) return;
  task.noteText = note.value;
  const status = $(`[data-note-status="${CSS.escape(task.id)}"]`, note.parentElement);
  queueNoteSave(task.id, note.value, { save: value => saveNote(task, value), status });
}
function updateCountdowns() {
  let signature = "";
  for (const node of $$('[data-countdown]', refs.view)) {
    const task = state.tasks.find(item => item.id === node.dataset.countdown);
    if (!task) continue;
    const group = classifyTask(task);
    signature += `${task.id}:${group};`;
    node.textContent = task.completedAt ? "Done" : formatRemaining(task.scheduledEnd);
  }
  if (signature !== state.lastGroupSignature) {
    if (state.lastGroupSignature !== undefined) render();
    state.lastGroupSignature = signature;
  }
}

refs.actionsDialog.addEventListener("click", event => {
  const option = event.target.closest("[data-action]");
  if (!option || !state.actionTarget) return;
  const target = state.actionTarget;
  refs.actionsDialog.close();
  if (option.dataset.action === "rename-list") {
    const list = state.lists.find(item => item.id === target.id);
    if (list) openListDialog(list);
  } else if (option.dataset.action === "delete-list") {
    const list = state.lists.find(item => item.id === target.id);
    if (list) askConfirmation({ title: "Delete this list?", copy: `“${list.name}” and all its tasks will be permanently removed.`, label: "Delete list", kind: "delete-list", id: target.id });
  } else if (option.dataset.action === "edit-task") {
    const task = state.tasks.find(item => item.id === target.id);
    if (task) openTaskDialog(task);
  } else if (option.dataset.action === "delete-task") {
    const task = state.tasks.find(item => item.id === target.id);
    if (task) askConfirmation({ title: "Delete this task?", copy: `“${task.title}” and its notes will be permanently removed.`, label: "Delete task", kind: "delete-task", id: target.id });
  }
});
refs.authSwitcher.addEventListener("click", () => { state.authMode = state.authMode === "signup" ? "signin" : "signup"; updateAuthMode(); });
refs.authForm.addEventListener("submit", async event => {
  event.preventDefault(); setAuthError(""); refs.authSubmit.disabled = true;
  try {
    const user = state.authMode === "signup" ? await signUp(refs.authEmail.value.trim(), refs.authPassword.value) : await signIn(refs.authEmail.value.trim(), refs.authPassword.value);
    if (user && !user.emailVerified && !(user.providerData || []).some(item => item.providerId === "google.com")) {
      $("#verify-email").textContent = user.email || refs.authEmail.value;
      showOnly("verify");
    } else await connectWorkspace(user);
  } catch (error) { setAuthError(authMessage(error)); }
  finally { refs.authSubmit.disabled = false; }
});
$("#google-signin").addEventListener("click", async () => { setAuthError(""); try { const user = await signInWithGoogle(); await connectWorkspace(user); } catch (error) { setAuthError(authMessage(error)); } });
$("#forgot-password").addEventListener("click", async () => {
  const email = refs.authEmail.value.trim();
  if (!email) { setAuthError("Enter your email address first, then choose password reset."); refs.authEmail.focus(); return; }
  try { await sendResetEmail(email); toast("Password reset sent", "success", "Check your inbox for the link."); }
  catch (error) { setAuthError(authMessage(error)); }
});
$("#demo-enter").addEventListener("click", enterDemo);
$("#demo-exit").addEventListener("click", exitDemo);
$("#verify-refresh").addEventListener("click", async () => {
  try { const user = await refreshCurrentUser(); if (user?.emailVerified) await connectWorkspace(user); else { $("#verify-error").textContent = "We haven't seen the verification yet. Open the email link, then try again."; $("#verify-error").hidden = false; } }
  catch (error) { $("#verify-error").textContent = authMessage(error); $("#verify-error").hidden = false; }
});
$("#verify-resend").addEventListener("click", async () => { try { await resendVerification(); $("#verify-error").textContent = "A fresh verification link is on its way."; $("#verify-error").hidden = false; } catch (error) { $("#verify-error").textContent = authMessage(error); $("#verify-error").hidden = false; } });
$("#verify-signout").addEventListener("click", async () => { await signOut(); showOnly("auth"); });
$("#add-list").addEventListener("click", openListDialog);
$("#new-list-inline").addEventListener("click", openListDialog);
refs.listForm.addEventListener("submit", event => { event.preventDefault(); createList(); });
refs.taskForm.addEventListener("submit", event => { event.preventDefault(); createTask(event.currentTarget); });
$("#schedule-enabled").addEventListener("change", updateScheduleFields);
$$("[data-close-dialog]").forEach(button => button.addEventListener("click", () => button.closest("dialog").close()));
$("#confirm-cancel").addEventListener("click", () => { refs.confirmDialog.close(); state.pendingConfirmation = null; state.pendingCompleteId = null; render(); });
$("#confirm-yes").addEventListener("click", async () => {
  const pending = state.pendingConfirmation;
  refs.confirmDialog.close(); state.pendingConfirmation = null; state.pendingCompleteId = null;
  if (!pending) return;
  if (pending.kind === "force-complete") { const task = state.tasks.find(item => item.id === pending.id); if (task) await setComplete(task, true); }
  else if (pending.kind === "delete-list") await deleteList(pending.id);
  else if (pending.kind === "delete-task") { const task = state.tasks.find(item => item.id === pending.id); if (task) await deleteTask(task); }
});
refs.view.addEventListener("click", onMainClick);
$("#sidebar").addEventListener("click", onMainClick);
$(".mobile-nav").addEventListener("click", onMainClick);
refs.view.addEventListener("change", onMainChange);
refs.view.addEventListener("input", onMainInput);
$("#account-chip").addEventListener("click", () => navigate("profile"));
$("#top-profile").addEventListener("click", () => navigate("profile"));
$("#mobile-menu").addEventListener("click", () => $("#sidebar").classList.toggle("mobile-open"));
$("#workspace-menu").addEventListener("click", () => toast("Your workspace", "success", "Private, calm, and yours."));

document.addEventListener("keydown", event => { if (event.key === "Escape") $("#sidebar").classList.remove("mobile-open"); });
window.addEventListener("online", () => { if (state.mode === "live") toast("Back online", "success", "You can keep working."); });

updateAuthMode();
authReady.then(({ configured, error }) => {
  if (!configured && error) console.warn("Firebase initialization failed. The interactive demo remains available.", error);
  if (!configured) {
    showOnly("auth");
    if (new URLSearchParams(window.location.search).get("demo") === "1") enterDemo();
  }
});
watchAuth(async user => {
  if (!user) {
    if (state.mode !== "demo") { state.mode = "auth"; state.user = null; showOnly("auth"); }
  } else if (user.emailVerified || (user.providerData || []).some(item => item.providerId === "google.com")) {
    await connectWorkspace(user);
  } else {
    $("#verify-email").textContent = user.email || "your email";
    showOnly("verify");
  }
});
setInterval(updateCountdowns, 1000);
