// Demo ohne Firebase: gleiche Schnittstelle wie app/fb.js, Daten nur im Arbeitsspeicher (weg nach dem Neuladen).
const store = new Map(), subs = new Set(); // "titles/tt1" → Daten
const clone = v => JSON.parse(JSON.stringify(v));
const merge = (a, b) => { for (const [k, v] of Object.entries(b)) a[k] = v && typeof v === "object" && !Array.isArray(v) && a[k] && typeof a[k] === "object" && !Array.isArray(a[k]) ? merge(a[k], v) : v; return a; };
const snap = p => ({ id: p.split("/")[1], exists: store.has(p), data: () => clone(store.get(p) || {}) });
const changed = () => subs.forEach(f => f());
const sub = f => { subs.add(f); setTimeout(f); return () => subs.delete(f); };
const db = {
  collection: n => ({ onSnapshot: next => sub(() => next({ docs: [...store.keys()].filter(p => p.startsWith(n + "/")).map(snap) })) }),
  doc: p => ({
    onSnapshot: next => sub(() => next(snap(p))),
    set: async d => { store.set(p, clone(d)); changed(); },
    update: async d => { store.set(p, merge(clone(store.get(p) || {}), clone(d))); changed(); },
    delete: async () => { store.delete(p); changed(); },
  }),
};
const me = new URLSearchParams(location.search).get("me") === "second" ? "second" : "first"; // ?me=second = Ansicht der anderen Person
window.FB = { db, onUser: cb => setTimeout(() => cb(me)), signIn: async () => null, signOut: async () => {}, token: async () => "demo" };
window.dispatchEvent(new Event("fb-ready"));
