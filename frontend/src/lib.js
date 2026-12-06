import { useMemo } from "react";
import { MONTH_NAMES, byLang, getLang, t } from "./i18n.js";

const monthName = (m) => (MONTH_NAMES[getLang()] || MONTH_NAMES.en)[+m.slice(5) - 1];
export const fmt = (m) => (m ? `${monthName(m)} ${m.slice(0, 4)}` : "—");
export const mon = (m) => (m ? monthName(m) : "—");
/** "9 Nov" from an ISO date. */
export const fmtDay = (d) => (d ? `${+d.slice(8, 10)} ${monthName(d.slice(0, 7))}` : "—");

/** Where a forecast month sits relative to today: "this month", "next month", "last month", ... */
export function whenLabel(m) {
  const now = new Date();
  const d = (+m.slice(0, 4) - now.getFullYear()) * 12 + (+m.slice(5) - 1 - now.getMonth());
  if (d === 0) return t("when_this");
  if (d === 1) return t("when_next");
  if (d === -1) return t("when_last");
  return d > 1 ? t("when_in", { n: d }) : t("when_ago", { n: -d });
}

export const LEVEL = byLang({
  en: { warning: "Warning", watch: "Watch", normal: "Normal", nodata: "No data", needcount: "Needs case count" },
  si: { warning: "අනතුරු ඇඟවීම", watch: "සුපරීක්ෂාව", normal: "සාමාන්‍ය", nodata: "දත්ත නැත", needcount: "රෝගී සංඛ්‍යාව අවශ්‍යයි" },
  ta: { warning: "எச்சரிக்கை", watch: "கண்காணிப்பு", normal: "இயல்பு", nodata: "தரவு இல்லை", needcount: "நோயாளர் எண்ணிக்கை தேவை" },
});
export const LEVEL_MEANING = byLang({
  en: { warning: "Priority follow-up needed", watch: "Monitor conditions closely", normal: "No signal above the threshold", nodata: "Not enough data to assess", needcount: "Wetter than usual; add the last 4 weeks' cases to decide" },
  si: { warning: "ප්‍රමුඛ පසු විපරම් අවශ්‍යයි", watch: "තත්ත්වය සමීපව නිරීක්ෂණය කරන්න", normal: "සීමාවට වඩා සංඥාවක් නැත", nodata: "තක්සේරු කිරීමට ප්‍රමාණවත් දත්ත නැත", needcount: "සුපුරුදු ප්‍රමාණයට වඩා තෙත්; තීරණය කිරීමට පසුගිය සති 4 රෝගී සංඛ්‍යාව ඇතුළත් කරන්න" },
  ta: { warning: "முன்னுரிமைப் பின்தொடர்தல் தேவை", watch: "நிலைமையை உன்னிப்பாகக் கண்காணியுங்கள்", normal: "வரம்புக்கு மேல் சமிக்ஞை இல்லை", nodata: "மதிப்பிடப் போதுமான தரவு இல்லை", needcount: "வழக்கத்தை விட ஈரமானது; தீர்மானிக்கக் கடந்த 4 வார நோயாளர் எண்ணிக்கையைச் சேர்க்கவும்" },
});
export const LEVELS = ["warning", "watch", "normal"];
const COLOR_VAR = { warning: "--warning", watch: "--watch", watch_rain: "--watch-rain", needcount: "--needcount", normal: "--normal", nodata: "--nodata" };
/** Weekly map categories, in order: a Watch with no case count yet is shown on its own (see shownLevel). */
/** One alert covers the next 8 weeks: both scored windows come from the same rule and data on the decision day
 * (research/PREREG_weekly_lead2.md), so the record shown is the first, stretched to the end of the second. */
export function eightWeeks(w) {
  if (!w?.districts) return w;
  const districts = Object.fromEntries(Object.entries(w.districts).map(([n, d]) => [n,
    d?.["1"] ? { ...d, "1": { ...d["1"], target_end: d["2"]?.target_end || d["1"].target_end } } : d]));
  return { ...w, districts };
}

export const SHOWN = ["warning", "watch", "needcount", "normal"];

/** What the weekly map shows. A Watch with no case count at all is "needs case count": in the back-test, rain alone
 * was right only about as often as chance, so it should not look like a Watch until cases are known. */
export const shownLevel = (c) => (!c ? "nodata" : c.level === "watch" && c.case_signal == null && !zeroUsual(c) ? "needcount" : c.level);

/** A case count is known but there is no usual to compare it with: the district usually has no cases at this time of
 * year, so its usual is treated as unknown (README, Known limits). Display only; the rule is unchanged. */
export const zeroUsual = (c) => !!c && c.case_signal == null && c.cases_data_month != null;

/** A Watch on rain alone where the case count is known and not above usual. Shown paler on the map. */
export const rainOnly = (c) => !!c && c.level === "watch" && !!c.rain_signal && c.case_signal === false;

export const WHY = new Proxy({}, { get: (_, k) => t(`why_${String(k)}`) });

/** Plain explanation of why the current outlook has its level, given which signals are known. */
export function whyText(c) {
  if (!c) return WHY.nodata;
  if (zeroUsual(c) && c.level !== "warning") {
    return t(c.level === "watch" ? "why_zero_watch" : "why_zero_normal", { n: c.cases_data_month });
  }
  const caseKnown = c.case_signal != null;
  if (c.level === "warning") return WHY.warning;
  if (c.level === "watch") {
    if (c.rain_signal && !caseKnown) return t("why_rain_only");
    if (c.rain_signal && c.case_signal) return t("why_rain_cases_low");   // weekly: cases up but below 1.4 x normal
    if (c.rain_signal) return t("why_rain_not_cases");
    return t("why_cases_not_rain");
  }
  return caseKnown ? WHY.normal : t("why_normal_nocase");
}

/** The "based on" line for a weekly record: an up-to-date count, the latest (late) public report, or rain only. */
export function weeklyBasis(c) {
  if (c.case_signal == null && !zeroUsual(c)) return t("wk_basis_rain", { date: fmtDay(c.decided) });
  if (!c.officer && c.cases_to && c.cases_to !== c.decided) {
    return t("wk_basis_public", { date: fmtDay(c.decided), cases: fmtDay(c.cases_to) });
  }
  return t("wk_basis", { date: fmtDay(c.decided) });
}

/** For a rain-only Watch: the smallest case count that would turn it into a Warning (cases must exceed the usual). */
export function casesForWarning(c) {
  if (!c || c.level !== "watch" || !c.rain_signal || c.case_signal === true || c.cases_normal == null) return null;
  return Math.floor(c.cases_normal) + 1;
}

export const ACTIONS = byLang({
  en: {
    warning: [
      "Review the situation with the Regional Epidemiologist and the district leptospirosis steering committee",
      "Start preventive outreach in farming villages, following the paddy-season guideline",
      "Ask hospitals to be ready for a possible rise in cases",
      "Ask health authorities whether preventive measures for high-exposure farmers are needed",
    ],
    watch: [
      "Check the latest case count from hospital and PHI reports, and enter it here",
      "Brief Public Health Inspectors on the higher rainfall",
      "Remind farming communities of routine precautions",
    ],
    normal: ["Continue routine seasonal prevention"],
    nodata: [],
  },
  si: {
    warning: [
      "ප්‍රාදේශීය වසංගත රෝග විද්‍යාඥයා සහ දිස්ත්‍රික් මී උණ මෙහෙයුම් කමිටුව සමඟ තත්ත්වය සමාලෝචනය කරන්න",
      "කුඹුරු කන්න මාර්ගෝපදේශය අනුව ගොවි ගම්මානවල වැළැක්වීමේ දැනුවත් කිරීම් අරඹන්න",
      "රෝගීන් වැඩිවිය හැකි බැවින් සූදානම්ව සිටින ලෙස රෝහල්වලට දන්වන්න",
      "වැඩි අවදානමක් ඇති ගොවීන් සඳහා වැළැක්වීමේ පියවර අවශ්‍යදැයි සෞඛ්‍ය බලධාරීන්ගෙන් විමසන්න",
    ],
    watch: [
      "රෝහල් සහ මහජන සෞඛ්‍ය පරීක්ෂක වාර්තාවලින් නවතම රෝගී සංඛ්‍යාව පරීක්ෂා කර මෙහි ඇතුළත් කරන්න",
      "වැඩි වර්ෂාපතනය ගැන මහජන සෞඛ්‍ය පරීක්ෂකවරුන් දැනුවත් කරන්න",
      "සුපුරුදු ආරක්ෂිත පියවර ගැන ගොවි ප්‍රජාවට මතක් කරන්න",
    ],
    normal: ["සුපුරුදු කන්න වැළැක්වීමේ කටයුතු දිගටම කරන්න"],
    nodata: [],
  },
  ta: {
    warning: [
      "பிராந்திய தொற்றுநோயியல் நிபுணர் மற்றும் மாவட்ட எலிக்காய்ச்சல் வழிநடத்தல் குழுவுடன் நிலைமையை மீளாய்வு செய்யுங்கள்",
      "நெல் பருவ வழிகாட்டலின்படி விவசாயக் கிராமங்களில் தடுப்பு விழிப்புணர்வைத் தொடங்குங்கள்",
      "நோயாளர்கள் அதிகரிக்கக்கூடும் என்பதால் தயாராக இருக்குமாறு மருத்துவமனைகளிடம் கேளுங்கள்",
      "அதிக ஆபத்துள்ள விவசாயிகளுக்குத் தடுப்பு நடவடிக்கைகள் தேவையா என்று சுகாதார அதிகாரிகளிடம் கேளுங்கள்",
    ],
    watch: [
      "மருத்துவமனை மற்றும் PHI அறிக்கைகளிலிருந்து சமீபத்திய நோயாளர் எண்ணிக்கையைச் சரிபார்த்து இங்கே உள்ளிடுங்கள்",
      "அதிக மழைவீழ்ச்சி பற்றி பொதுச் சுகாதாரப் பரிசோதகர்களுக்குத் தெரிவியுங்கள்",
      "வழக்கமான முன்னெச்சரிக்கைகளை விவசாயச் சமூகங்களுக்கு நினைவூட்டுங்கள்",
    ],
    normal: ["வழக்கமான பருவகாலத் தடுப்பைத் தொடருங்கள்"],
    nodata: [],
  },
});

export const PROVINCE = {
  Colombo: "Western", Gampaha: "Western", Kalutara: "Western", Kandy: "Central", Matale: "Central",
  "Nuwara Eliya": "Central", Galle: "Southern", Matara: "Southern", Hambantota: "Southern", Jaffna: "Northern",
  Kilinochchi: "Northern", Mannar: "Northern", Vavuniya: "Northern", Mullaitivu: "Northern", Batticaloa: "Eastern",
  Ampara: "Eastern", Trincomalee: "Eastern", Kurunegala: "North Western", Puttalam: "North Western",
  Anuradhapura: "North Central", Polonnaruwa: "North Central", Badulla: "Uva", Monaragala: "Uva",
  Ratnapura: "Sabaragamuwa", Kegalle: "Sabaragamuwa",
};

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
export const levelColor = (lv) => cssVar(COLOR_VAR[lv] || "--nodata");

/* ---------- rain layer: rainy days in the last 8 weeks against the usual for those weeks ---------- */
export const RAIN_BUCKETS = [0, 1, 2, 3, 4];
/** Extra rainy days over usual, or null when the record has no rain. */
export const rainExtra = (c) => (c?.rainy_days == null || c?.rainy_days_normal == null ? null
  : c.rainy_days - Math.round(c.rainy_days_normal));
/** 0 fewer than usual, 1 about usual (0–1 more), 2: 2–4 more, 3: 5–7 more, 4: 8 or more. */
export const rainBucket = (extra) => (extra == null ? null : extra < 0 ? 0 : extra <= 1 ? 1 : extra <= 4 ? 2 : extra <= 7 ? 3 : 4);
export const rainColor = (b) => (b == null ? cssVar("--nodata") : cssVar(`--rain-${b}`));

/* ---------- map geometry ---------- */
const project = ([lon, lat]) => [(lon - 79.5) * 95 + 4, (9.95 - lat) * 95 + 4];

export function pathOf(geom) {
  return geom.coordinates
    .map((poly) => poly.map((ring) => "M" + ring.map((p) => project(p).map((v) => v.toFixed(1)).join(",")).join("L") + "Z").join(""))
    .join("");
}

export function centroidOf(geom) {
  let best = [0, 0], bestA = 0;
  for (const poly of geom.coordinates) {
    const ring = poly[0].map(project);
    let a = 0, cx = 0, cy = 0;
    for (let i = 0; i < ring.length - 1; i++) {
      const [x0, y0] = ring[i], [x1, y1] = ring[i + 1], f = x0 * y1 - x1 * y0;
      a += f; cx += (x0 + x1) * f; cy += (y0 + y1) * f;
    }
    if (Math.abs(a) > bestA) { bestA = Math.abs(a); best = [cx / (3 * a), cy / (3 * a)]; }
  }
  return best;
}

const ALL = () => true;

/** Count of districts at each level, and the Warning/Watch districts in priority order. */
export function useTally(summary, levelOf, keep = ALL) {
  return useMemo(() => {
    const tally = { warning: 0, watch: 0, needcount: 0, normal: 0 };
    const rank = { warning: 0, watch: 1, needcount: 2 };
    const names = summary ? Object.keys(summary.districts).filter(keep) : [];
    names.forEach((n) => { const l = levelOf(n); if (l in tally) tally[l]++; });
    const attention = names.filter((n) => levelOf(n) in rank)
      .sort((a, b) => rank[levelOf(a)] - rank[levelOf(b)] || a.localeCompare(b))
      .map((n) => ({ name: n, level: levelOf(n) }));
    return { tally, attention };
  }, [summary, levelOf, keep]);
}

/* ---------- API ---------- */
const TOKEN_KEY = "lw-officer-token";
let promptHandler = null;

export function setApiPromptHandler(fn) {
  promptHandler = fn;
}

export async function api(url, opts = {}) {
  const send = async (extraHeaders = {}) => {
    const headers = { ...(opts.headers || {}), ...extraHeaders };
    try {
      const tok = sessionStorage.getItem(TOKEN_KEY);
      if (tok && opts.method === "POST") headers["X-Officer-Token"] = tok;
    } catch { /* storage blocked */ }
    const r = await fetch(url, { ...opts, headers });
    const body = await r.json();
    return { r, body };
  };

  let { r, body } = await send();
  if (!r.ok && (r.status === 401 || r.status === 403) && body.auth_required && typeof window !== "undefined") {
    const entered = promptHandler
      ? await promptHandler({ kind: "auth" })
      : window.prompt("Enter officer token to submit district counts:");
    if (entered != null && String(entered).trim()) {
      const tok = String(entered).trim();
      try { sessionStorage.setItem(TOKEN_KEY, tok); } catch { /* ignore */ }
      ({ r, body } = await send({ "X-Officer-Token": tok }));
    }
  }
  if (!r.ok && r.status === 422 && body.requires_confirm && typeof window !== "undefined") {
    const ok = promptHandler
      ? await promptHandler({ kind: "confirm", message: body.error })
      : window.confirm(`${body.error}\n\nSubmit this count anyway?`);
    if (ok) {
      ({ r, body } = await send({ "X-Confirm-Outlier": "1" }));
    }
  }
  if (!r.ok) throw new Error(body.error || r.statusText);
  return body;
}
