import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { LEVEL, centroidOf, levelColor, pathOf, rainBucket, rainColor, rainExtra } from "../lib.js";
import { t } from "../i18n.js";

/**
 * Choropleth of the 25 districts. Districts drop in on first load, colours cross-fade when
 * the alert level changes, Warning districts pulse, and the selected one lifts forward.
 * layer "rain" colours districts by extra rainy days instead, with falling rain over the wettest.
 * When a district's alert changes within the same view (a case count was saved), it ripples and says how it moved.
 */
export default function MapView({ geo, levelOf, selected, onSelect, softOf = () => false, layer = "alerts", rainOf = () => null, scope = "" }) {
  const rain = layer === "rain";
  const extraOf = (n) => rainExtra(rainOf(n));
  const fillOf = (n) => (softOf(n) ? "watch_rain" : levelOf(n));
  const colourOf = (n) => (rain ? rainColor(rainBucket(extraOf(n))) : levelColor(fillOf(n)));
  const shapes = useMemo(() => geo.features.map((f) => ({
    name: f.properties.name, d: pathOf(f.geometry), c: centroidOf(f.geometry),
  })), [geo]);
  const [hover, setHover] = useState(null);
  const box = useRef(null);

  // alert changes within one view: compare with the levels last drawn for the same scope
  const seen = useRef(null);
  const [moves, setMoves] = useState([]);
  useEffect(() => {
    const now = Object.fromEntries(shapes.map((s) => [s.name, levelOf(s.name)]));
    const before = seen.current?.scope === scope ? seen.current.levels : null;
    seen.current = { scope, levels: now };
    if (!before) return undefined;
    const changed = shapes.filter((s) => before[s.name] !== now[s.name] && before[s.name] !== "nodata")
      .map((s) => ({ ...s, from: before[s.name], to: now[s.name], id: `${s.name}-${Date.now()}` }));
    if (!changed.length) return undefined;
    setMoves(changed);
    const timer = setTimeout(() => setMoves([]), 4200);
    return () => clearTimeout(timer);
  }, [levelOf, shapes, scope]);

  // falling rain: a fixed scatter of short streaks per wet district, clipped to its outline
  const streaks = useMemo(() => shapes.map((s, i) => {
    let seed = (i + 1) * 9301;
    const rnd = () => { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; };
    return { name: s.name, lines: Array.from({ length: 10 }, (_, k) => ({
      x: s.c[0] + (rnd() * 2 - 1) * 18, y: s.c[1] + (rnd() * 2 - 1) * 22, delay: -(rnd() * 1.2 + k * 0.01) })) };
  }), [shapes]);

  const move = (e, name) => {
    const r = box.current.getBoundingClientRect();
    setHover({ name, x: e.clientX - r.left, y: e.clientY - r.top });
  };
  const sel = shapes.find((s) => s.name === selected);
  const textOf = (s) => {
    if (!rain) return levelOf(s.name) === "warning" ? `⚠ ${s.name}` : s.name;
    const x = extraOf(s.name);
    return s.name === selected ? `${s.name} ${x > 0 ? "+" : ""}${x ?? ""}` : x == null ? "" : `${x > 0 ? "+" : ""}${x}`;
  };
  // labels sit on district centroids; where two would overlap (Mannar and Vavuniya), the lower one moves down a line
  const labelled = shapes.filter((s) => s.name === selected || (rain ? extraOf(s.name) != null : levelOf(s.name) === "warning"))
    .sort((a, b) => a.c[1] - b.c[1])
    .reduce((placed, s) => {
      const w = textOf(s).length * 4.4;
      let y = s.c[1] + 2.5;
      for (const p of placed) {
        if (Math.abs(p.x - s.c[0]) < (w + p.w) / 2 && Math.abs(p.y - y) < 8.5) y = p.y + 8.5;
      }
      return [...placed, { ...s, x: s.c[0], y, w }];
    }, []);

  return (
    <div className="mapwrap" ref={box}>
      <svg id="map" className={rain ? "rain-layer" : ""} viewBox="0 0 250 410" role="img"
        aria-label={rain ? "Sri Lanka districts coloured by extra rainy days" : "Sri Lanka districts coloured by alert level"}>
        <defs>
          <filter id="lift" x="-10%" y="-10%" width="120%" height="120%">
            <feDropShadow dx="0" dy="1.2" stdDeviation="1.6" floodColor="#0f172a" floodOpacity="0.18" />
          </filter>
          <filter id="pop" x="-30%" y="-30%" width="160%" height="160%">
            <feDropShadow dx="0" dy="3" stdDeviation="3.5" floodColor="#0f172a" floodOpacity="0.35" />
          </filter>
          {rain && shapes.map((s, i) => <clipPath key={s.name} id={`clip-${i}`}><path d={s.d} /></clipPath>)}
        </defs>

        {/* sea names and a soft shallow-water ring around the coast */}
        <g className="sea-names" aria-hidden="true">
          <text x="206" y="70">Bay of Bengal</text>
          <text x="150" y="404">Indian Ocean</text>
          <text x="22" y="356">Laccadive</text>
          <text x="22" y="364">Sea</text>
        </g>
        <motion.g className="shore" aria-hidden="true" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 1.2, delay: 0.4 }}>
          {shapes.map((s) => <path key={s.name} d={s.d} />)}
        </motion.g>

        <g filter="url(#lift)">
          {shapes.map((s, i) => {
            const lv = levelOf(s.name);
            return (
              <motion.path
                key={s.name}
                d={s.d}
                className="district"
                tabIndex={0}
                role="button"
                aria-label={rain ? `${s.name}: ${t("rain_tip", { days: rainOf(s.name)?.rainy_days ?? "—", usual: Math.round(rainOf(s.name)?.rainy_days_normal ?? 0) })}` : `${s.name}: ${LEVEL[lv]}`}
                initial={{ y: -8 }}
                animate={{ opacity: selected && selected !== s.name ? 0.55 : 1, y: 0, fill: colourOf(s.name) }}
                transition={{
                  opacity: { duration: 0.35, delay: i * 0.025 }, y: { duration: 0.5, delay: i * 0.025, ease: [0.22, 1, 0.36, 1] },
                  fill: { duration: 0.6 },
                }}
                whileHover={{ opacity: 1 }}
                onClick={() => onSelect(s.name)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(s.name); } }}
                onMouseMove={(e) => move(e, s.name)}
                onMouseLeave={() => setHover(null)}
              />
            );
          })}
        </g>

        {/* falling rain over districts with 5 or more extra rainy days */}
        {rain && (
          <g className="rain-streaks" aria-hidden="true">
            {shapes.map((s, i) => {
              const b = rainBucket(extraOf(s.name));
              if (b == null || b < 3) return null;
              return (
                <g key={s.name} clipPath={`url(#clip-${i})`}>
                  {streaks[i].lines.slice(0, b === 4 ? 10 : 6).map((l, k) => (
                    <line key={k} x1={l.x} y1={l.y} x2={l.x - 1.4} y2={l.y + 5} style={{ animationDelay: `${l.delay}s` }} />
                  ))}
                </g>
              );
            })}
          </g>
        )}

        {/* pulsing ring on every Warning district */}
        {!rain && shapes.filter((s) => levelOf(s.name) === "warning").map((s) => (
          <motion.path key={`pulse-${s.name}`} d={s.d} className="pulse"
            initial={{ strokeOpacity: 0 }}
            animate={{ strokeOpacity: [0.9, 0.1, 0.9], strokeWidth: [1.2, 3.2, 1.2] }}
            transition={{ duration: 1.8, repeat: Infinity, ease: "easeInOut" }} />
        ))}

        {/* selected district drawn again on top, lifted with a shadow */}
        <AnimatePresence>
          {sel && (
            <motion.path key={`sel-${sel.name}`} d={sel.d} className="selected" filter="url(#pop)"
              style={{ transformOrigin: `${sel.c[0]}px ${sel.c[1]}px`, transformBox: "view-box" }}
              initial={{ scale: 1, opacity: 0 }}
              animate={{ scale: 1.06, opacity: 1, fill: colourOf(sel.name) }}
              exit={{ scale: 1, opacity: 0 }}
              transition={{ type: "spring", stiffness: 300, damping: 22 }}
              onClick={() => onSelect(sel.name)} />
          )}
        </AnimatePresence>

        {/* a saved count changed the alert: ripple in the new colour, then say what moved */}
        {!rain && moves.map((m) => (
          <g key={m.id} className="move" aria-hidden="true">
            <path d={m.d} className="move-ring" style={{ stroke: levelColor(m.to) }} />
            <path d={m.d} className="move-ring late" style={{ stroke: levelColor(m.to) }} />
          </g>
        ))}

        <AnimatePresence>
          {labelled.map((s) => (
            <motion.text key={`lbl-${s.name}`} x={s.x} y={s.y} className="label"
              initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
              transition={{ duration: 0.3 }}>
              {textOf(s)}
            </motion.text>
          ))}
        </AnimatePresence>

        {!rain && moves.map((m) => {
          const text = `${LEVEL[m.from]} → ${LEVEL[m.to]}`;
          const w = text.length * 4.1 + 10;
          return (
            <g key={`chip-${m.id}`} className="move-chip" transform={`translate(${m.c[0]} ${m.c[1] - 16})`} aria-hidden="true">
              <rect x={-w / 2} y={-7} width={w} height={12} rx={6} style={{ fill: levelColor(m.to) }} />
              <text y={1.5} className={m.to === "warning" ? "on-dark" : ""}>{text}</text>
            </g>
          );
        })}
      </svg>
      <p className="sr-only" role="status">{moves.map((m) => t("moved", { district: m.name, from: LEVEL[m.from], to: LEVEL[m.to] })).join(". ")}</p>

      <AnimatePresence>
        {hover && (
          <motion.div className="tip" style={{ left: hover.x, top: hover.y }}
            initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }}
            transition={{ duration: 0.12 }}>
            <i className="key" style={{ background: colourOf(hover.name) }} />
            {rain ? `${hover.name} — ${t("rain_tip", { days: rainOf(hover.name)?.rainy_days ?? "—", usual: Math.round(rainOf(hover.name)?.rainy_days_normal ?? 0) })}`
              : <>{hover.name} — {LEVEL[levelOf(hover.name)]}{softOf(hover.name) ? ` · ${t("rain_only")}` : ""}</>}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
