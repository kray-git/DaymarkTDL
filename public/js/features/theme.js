export function normalizeThemePreference(value) {
  return ["light", "dark", "system"].includes(value) ? value : "system";
}

export function resolveTheme(preference, systemPrefersDark = false) {
  const normalized = normalizeThemePreference(preference);
  return normalized === "system" ? (systemPrefersDark ? "dark" : "light") : normalized;
}
