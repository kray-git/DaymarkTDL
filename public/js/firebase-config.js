// The public Firebase web config is served at runtime so forks can use their own project.
// This endpoint intentionally exposes only client-side identifiers, never Admin credentials.
export async function loadFirebaseConfig() {
  const response = await fetch("/api/public-config", { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error("Could not load Firebase configuration.");
  const payload = await response.json();
  return {
    firebaseConfig: payload.firebase || null,
    firebaseConfigured: payload.configured === true && Boolean(payload.firebase)
  };
}
