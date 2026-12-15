import { loadFirebaseConfig } from "./firebase-config.js";

let firebaseConfig = null;
let firebaseConfigured = false;
let configError = null;
try {
  ({ firebaseConfig, firebaseConfigured } = await loadFirebaseConfig());
} catch (error) {
  configError = error;
}

let firebase = null;
let auth = null;
let initError = configError;

if (firebaseConfigured) {
  try {
    const version = "12.6.0";
    const [appModule, authModule] = await Promise.all([
      import(`https://www.gstatic.com/firebasejs/${version}/firebase-app.js`),
      import(`https://www.gstatic.com/firebasejs/${version}/firebase-auth.js`)
    ]);
    firebase = { ...appModule, ...authModule };
    const app = firebase.initializeApp(firebaseConfig);
    auth = firebase.getAuth(app);
  } catch (error) {
    initError = error;
  }
}

export const authReady = Promise.resolve({ configured: Boolean(auth), error: initError });
export function watchAuth(callback) {
  if (!auth) return () => {};
  return firebase.onAuthStateChanged(auth, callback);
}
export function getCurrentUser() { return auth?.currentUser ?? null; }
export async function signUp(email, password) {
  if (!auth) throw new Error("Firebase Auth is not configured yet.");
  const result = await firebase.createUserWithEmailAndPassword(auth, email, password);
  await firebase.sendEmailVerification(result.user);
  return result.user;
}
export async function signIn(email, password) {
  if (!auth) throw new Error("Firebase Auth is not configured yet.");
  return (await firebase.signInWithEmailAndPassword(auth, email, password)).user;
}
export async function signInWithGoogle() {
  if (!auth) throw new Error("Firebase Auth is not configured yet.");
  const provider = new firebase.GoogleAuthProvider();
  provider.setCustomParameters({ prompt: "select_account" });
  return (await firebase.signInWithPopup(auth, provider)).user;
}
export async function signOut() { if (auth) await firebase.signOut(auth); }
export async function sendResetEmail(email) {
  if (!auth) throw new Error("Firebase Auth is not configured yet.");
  return firebase.sendPasswordResetEmail(auth, email);
}
export async function resendVerification() {
  if (!auth?.currentUser) throw new Error("Sign in again to resend the verification email.");
  return firebase.sendEmailVerification(auth.currentUser);
}
export async function refreshCurrentUser() {
  if (!auth?.currentUser) return null;
  await firebase.reload(auth.currentUser);
  return auth.currentUser;
}
export async function getIdToken() {
  if (!auth?.currentUser) return null;
  return auth.currentUser.getIdToken();
}
