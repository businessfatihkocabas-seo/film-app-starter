// Suchlogik der Film-App – EINE Quelle für die App (als /search.js, window.SearchKit) und den Server (/api/lookup).
// Tests: node tools/search_test.mjs
//
// Was sie kann:
//   - Groß/klein, Akzente, ı/İ, ß, Satzzeichen („:“ „-“ „&“ „'“) sind egal; „II“ = „2“ (II–VIII, nicht I/V/X)
//   - Wörter einzeln und in beliebiger Reihenfolge („ringe herr“), Wortanfänge („gefähr“), Füllwörter (der/the/bir/teil …) optional
//   - Jahreszahl: „Herr der Ringe 2001“ sucht „Herr der Ringe“ und hebt Titel aus 2001 nach oben; steht die Zahl im Titel
//     („Blade Runner 2049“, „1917“), zählt sie als Titelwort – es gewinnt die besser passende Lesart
//   - Tippfehler: 1 falscher/fehlender/vertauschter Buchstabe ab 5 Zeichen, 2 ab 8 Zeichen; bei 4 Zeichen nur ein vergessener
//   - mehrere Namen je Titel (deutsch, englisch, türkisch, Original …): der beste zählt
// Punkte: 100 = genau der Titel, 90 = Titel beginnt so, 75 = als Wortfolge enthalten, 30–70 = alle Wörter einzeln gefunden,
//         +25 passendes Jahr, −15 anderes Jahr; 0 = kein Treffer.

const STOP = new Set(["der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "the", "a", "an", "of", "and", "und", "ve", "bir",
  "le", "la", "les", "el", "il", "lo", "im", "in", "teil", "part", "bolum"]);
const ROMAN = { ii: "2", iii: "3", iv: "4", vi: "6", vii: "7", viii: "8" };

export function fold(s) {
  return String(s || "").toLocaleLowerCase("tr").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ı/g, "i").replace(/ß/g, "ss");
}
export function words(s) {
  return fold(s).replace(/['’`´]/g, "").split(/[^\p{L}\p{N}]+/u).filter(Boolean).map(w => ROMAN[w] || w);
}
// raw → {toks: alle Wörter, year: erkannte Jahreszahl oder null, rest: Wörter ohne die Jahreszahl}
export function parse(raw, now = new Date().getFullYear()) {
  const toks = words(raw);
  let year = null, rest = toks;
  if (toks.length > 1) for (let i = toks.length - 1; i >= 0; i--) {
    const t = toks[i];
    if (/^(19|20)\d\d$/.test(t) && +t <= now + 3) { year = +t; rest = toks.filter((_, j) => j !== i); break; }
  }
  return { raw: String(raw || ""), toks, year, rest };
}
// Rohtext ohne die erkannte Jahreszahl (für Anfragen an TMDB/IMDb)
export function withoutYear(raw, year) {
  return year ? String(raw).replace(new RegExp("(^|\\D)" + year + "(?!\\d)"), "$1").replace(/[\s,;:()\-–]+$/, "").replace(/^[\s,;:()\-–]+/, "").replace(/\s{2,}/g, " ").trim() : String(raw).trim();
}

// Damerau-Levenshtein (vertauschte Nachbarn = 1), bricht ab, sobald max überschritten ist
export function dist(a, b, max = 2) {
  if (a === b) return 0;
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let p2 = null, p1 = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i]; let low = i;
    for (let j = 1; j <= b.length; j++) {
      let v = Math.min(p1[j] + 1, cur[j - 1] + 1, p1[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (p2 && i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, p2[j - 2] + 1);
      cur.push(v); if (v < low) low = v;
    }
    if (low > max) return max + 1;
    p2 = p1; p1 = cur;
  }
  return p1[b.length];
}
// wie gut passt ein Suchwort zu einem Titelwort: {s: 0…1, k: "exact" | "prefix" | "contains" | "fuzzy"}; s = 0 = gar nicht
const NO = { s: 0, k: null };
function tokKind(tok, word) {
  if (tok === word) return { s: 1, k: "exact" };
  const num = /^\d+$/.test(tok);
  if (word.startsWith(tok)) return num ? (/^\d+$/.test(word) ? NO : { s: 0.5, k: "prefix" }) : { s: tok.length >= 2 ? 0.85 : 0.5, k: "prefix" };
  if (num) return NO;
  if (tok.length >= 5 && word.includes(tok)) return { s: 0.6, k: "contains" }; // mitten im Wort erst ab 5 Zeichen, sonst steckt „pate“ in „später“
  if (tok.length >= 5) { // kürzere Wörter nur genau oder als Anfang, sonst wird „baba“ zu „bana“
    const max = tok.length >= 8 ? 2 : 1;
    if (dist(tok, word, max) <= max) return { s: 0.55, k: "fuzzy" };
    if (word.length > tok.length && dist(tok, word.slice(0, tok.length), max) <= max) return { s: 0.45, k: "fuzzy" }; // Tippfehler im Wortanfang
  } else if (tok.length === 4 && word.length === 5 && dist(tok, word, 1) <= 1) return { s: 0.5, k: "fuzzy" }; // 4 Zeichen: nur ein vergessener Buchstabe („rnge“ → „ringe“)
  return NO;
}
const tokMatch = (tok, word) => tokKind(tok, word).s;
// Punkte für einen Namen (Wörter W) und Suchwörter Q
function nameScore(W, Q) {
  if (!W.length || !Q.length) return 0;
  const req = Q.filter(t => !STOP.has(t)), need = req.length ? req : Q;
  let sum = 0;
  for (const t of need) {
    let best = 0;
    for (const w of W) { const s = tokMatch(t, w); if (s > best) { best = s; if (s === 1) break; } }
    if (!best) return 0;
    sum += best;
  }
  const joined = W.join(" "), q = Q.join(" ");
  if (joined === q) return 100;
  if (joined.startsWith(q)) return 90;
  if ((" " + joined + " ").includes(" " + q + " ") || (" " + joined).includes(" " + q)) return 75;
  return Math.round(30 + 35 * (sum / need.length) + 5 * Math.min(1, need.length / W.length));
}
// Punkte für einen Titel mit mehreren Namen; year/yearEnd = Jahr bzw. Zeitraum (Serien)
export function scoreTitle(names, p, year, yearEnd) {
  const lists = [...new Set((names || []).filter(Boolean).map(String))].map(words);
  let a = 0, b = 0;
  for (const W of lists) a = Math.max(a, nameScore(W, p.toks));
  if (p.year) {
    for (const W of lists) b = Math.max(b, nameScore(W, p.rest));
    if (b) { const y0 = +year || 0, y1 = +yearEnd || y0; b += y0 && p.year >= y0 && p.year <= y1 ? 25 : -15; }
  }
  return Math.max(0, a, b);
}
// Personen: nur der Name, ohne Jahr
export function scoreName(name, p) { return nameScore(words(name), p.toks); }

// Wörter eines Textes mit ihrer Stelle im Original (für Hervorheben und „Meintest du“)
function spans(text) {
  const out = [];
  for (const m of String(text || "").matchAll(/[\p{L}\p{N}'’`´]+/gu)) {
    const f = fold(m[0]).replace(/['’`´]/g, "");
    if (f) out.push({ w: ROMAN[f] || f, s: m.index, e: m.index + m[0].length, raw: m[0] });
  }
  return out;
}
// bestes Wort im Text für jedes Suchwort
function bestSpans(text, p) {
  const sp = spans(text), req = p.toks.filter(t => !STOP.has(t)), toks = req.length ? req : p.toks;
  return toks.map(tok => { let best = null;
    for (const x of sp) { const m = tokKind(tok, x.w); if (m.s && (!best || m.s > best.m.s)) best = { x, m, tok }; }
    return best; }).filter(Boolean);
}
// Stellen zum Hervorheben: [[von, bis], …] im Originaltext, sortiert und zusammengefasst
export function marks(text, p) {
  const r = [];
  for (const { x, m, tok } of bestSpans(text, p)) {
    if (m.k === "prefix" && x.raw.length >= tok.length && fold(x.raw).startsWith(tok)) r.push([x.s, x.s + tok.length]);
    else if (m.k === "contains") { const i = fold(x.raw).indexOf(tok); r.push(i >= 0 ? [x.s + i, x.s + i + tok.length] : [x.s, x.e]); }
    else r.push([x.s, x.e]); // genau, Tippfehler, II/2: das ganze Wort
  }
  r.sort((a, b) => a[0] - b[0]);
  return r.reduce((acc, c) => { const l = acc[acc.length - 1]; if (l && c[0] <= l[1]) l[1] = Math.max(l[1], c[1]); else acc.push([...c]); return acc; }, []);
}
// der Name eines Titels, der am besten zur Suche passt (z. B. der türkische, wenn türkisch gesucht wurde)
export function bestName(names, p) {
  let best = null, bs = 0;
  for (const n of [...new Set((names || []).filter(Boolean))]) { const s = scoreTitle([n], p); if (s > bs) { bs = s; best = n; } }
  return best;
}
// „Meintest du …?“: ersetzt Suchwörter, die nur per Tippfehler passten, durch das Wort aus dem Treffer; sonst null
export function suggest(text, p) {
  const q = spans(p.raw), fix = new Map();
  for (const { x, m, tok } of bestSpans(text, p)) if (m.k === "fuzzy") { const qi = q.find(y => y.w === tok && !fix.has(y)); if (qi) fix.set(qi, x.raw); }
  if (!fix.size) return null;
  let out = p.raw;
  [...fix.entries()].sort((a, b) => b[0].s - a[0].s).forEach(([y, raw]) => { out = out.slice(0, y.s) + raw + out.slice(y.e); });
  return out;
}

if (typeof window !== "undefined") window.SearchKit = { fold, words, parse, withoutYear, dist, scoreTitle, scoreName, marks, bestName, suggest };
