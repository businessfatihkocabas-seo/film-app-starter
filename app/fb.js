// Firebase-Anbindung der Film-App.
// Stellt window.FB bereit: ein Datenbank-Objekt in derselben Form wie früher die Artefakt-DB
// (collection().onSnapshot, doc().onSnapshot/set/update/delete), dazu Login/Logout.
// Wichtig: update() speichert mit {merge: true}. Ein normales Firestore-update({heat: {first: 80}})
// würde die ganze Map "heat" ersetzen und deren Wert löschen; merge führt Maps zusammen wie die Artefakt-DB.
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.3.0/firebase-app.js";
import { getAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut, setPersistence, indexedDBLocalPersistence } from "https://www.gstatic.com/firebasejs/13.3.0/firebase-auth.js";
import { initializeFirestore, persistentLocalCache, persistentMultipleTabManager, collection, doc, onSnapshot, setDoc, deleteDoc } from "https://www.gstatic.com/firebasejs/13.3.0/firebase-firestore.js";

// beides aus config.json, eingesetzt von tools/build.py. Der apiKey ist kein Geheimnis: Schutz über Login + firestore.rules
const config = %%FIREBASE%%;
const WHO = %%WHO%%; // Firebase-Nutzer-ID → Person (dieselben IDs stehen in firestore.rules)

const app = initializeApp(config);
const auth = getAuth(app);
setPersistence(auth, indexedDBLocalPersistence).catch(() => {});
let fs;
try {
  // Offline-Kopie: Die App öffnet sofort mit dem letzten Stand und gleicht dann ab.
  fs = initializeFirestore(app, { localCache: persistentLocalCache({ tabManager: persistentMultipleTabManager() }), ignoreUndefinedProperties: true });
} catch (e) {
  console.warn("Offline-Kopie nicht verfügbar", e);
  fs = initializeFirestore(app, { ignoreUndefinedProperties: true });
}

const wrapDoc = s => ({ id: s.id, exists: s.exists(), data: () => s.data() });
const db = {
  collection: name => ({
    onSnapshot: (next, err) => onSnapshot(collection(fs, name), s => next({ docs: s.docs.map(wrapDoc) }), err),
  }),
  doc: path => {
    const ref = doc(fs, path);
    return {
      onSnapshot: (next, err) => onSnapshot(ref, s => next(wrapDoc(s)), err),
      set: data => setDoc(ref, data),
      update: data => setDoc(ref, data, { merge: true }),
      delete: () => deleteDoc(ref),
    };
  },
};

// Bekannte Fehlercodes in verständliche Sätze übersetzen
function message(e) {
  const c = (e && e.code) || "";
  if (/invalid-credential|wrong-password|user-not-found|invalid-email/.test(c)) return "E-Mail oder Passwort stimmt nicht. · E-posta veya şifre yanlış.";
  if (/too-many-requests/.test(c)) return "Zu viele Versuche. Bitte kurz warten. · Çok fazla deneme, biraz bekle.";
  if (/network/.test(c)) return "Keine Verbindung zum Internet. · İnternet bağlantısı yok.";
  return "Anmelden hat nicht geklappt (" + c + "). · Giriş yapılamadı.";
}

window.FB = {
  db,
  // ruft cb(who) bei jedem Wechsel auf: "first", "second", null (abgemeldet) oder "unknown" (fremdes Konto)
  onUser: cb => onAuthStateChanged(auth, u => cb(u ? WHO[u.uid] || "unknown" : null)),
  signIn: (email, pw) => signInWithEmailAndPassword(auth, email.trim(), pw).then(() => null, message),
  signOut: () => signOut(auth),
  // Login-Token für eigene Server-Funktionen (/api/…), die selbst prüfen, dass ihr es seid
  token: () => (auth.currentUser ? auth.currentUser.getIdToken() : Promise.resolve(null)),
};
window.dispatchEvent(new Event("fb-ready"));
