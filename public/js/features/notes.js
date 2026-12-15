const timers = new Map();
export function queueNoteSave(taskId, value, { save, status }) {
  const key = String(taskId);
  clearTimeout(timers.get(key));
  status.textContent = "Unsaved changes";
  status.classList.remove("error");
  timers.set(key, setTimeout(async () => {
    status.textContent = "Saving…";
    try {
      await save(value);
      status.textContent = "Saved";
      timers.delete(key);
    } catch (error) {
      status.textContent = "Not synced · will retry when you edit";
      status.classList.add("error");
      status.title = error.message;
    }
  }, 550));
}
