// The colour scale of the result map (Result → Map), tunable to find hot spots: how strongly a country is coloured for
// its value. Pure functions, no DOM (tests/test_browser_ui.py runs them in the page).
'use strict';

export const SCALES = ['log', 'lin', 'rank'];
// "highlight from": a share of the product's score; countries below stay grey
export const HOT_STEPS = [0, 0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2];
export const CLASSES = 5;  // steps of the rank scale, each with as many countries
export const DECADES = { min: 1, max: 8, start: 4 };
export const DEFAULTS = { scale: 'log', decades: DECADES.start, hot: 0 };

// the options as stored or set by hand, kept within what the map offers
export function clean(o) {
  const x = { ...DEFAULTS, ...(o || {}) };
  if (!SCALES.includes(x.scale)) x.scale = DEFAULTS.scale;
  x.decades = Math.round(Math.min(DECADES.max, Math.max(DECADES.min, Number(x.decades) || DECADES.start)));
  if (!HOT_STEPS.includes(Number(x.hot))) x.hot = 0; else x.hot = Number(x.hot);
  return { scale: x.scale, decades: x.decades, hot: x.hot };
}

// the scale over the countries' values (their size: a credit is coloured like an impact, in blue):
// {kind, lo, hi, bounds (rank), t(v) → 0…1}. Logarithmic: the largest value 1, `decades` powers of ten below it 0, each
// power of ten one step, smaller values 0. Linear: the share of the largest value. Rank: CLASSES steps with about as
// many countries each, whatever their values; bounds are the smallest value of steps 2…CLASSES.
export function makeScale(values, { scale = 'log', decades = DECADES.start } = {}) {
  const a = values.map(Math.abs).filter(v => v > 0 && isFinite(v)).sort((x, y) => x - y);
  const hi = a.length ? a[a.length - 1] : 0;
  if (!hi) return { kind: scale, lo: 0, hi: 0, bounds: [], t: () => 0 };
  if (scale === 'lin') return { kind: 'lin', lo: 0, hi, bounds: [], t: v => Math.min(1, Math.abs(v) / hi) };
  if (scale === 'rank') {
    const bounds = Array.from({ length: CLASSES - 1 }, (_, i) => a[Math.floor((i + 1) * a.length / CLASSES)]);
    const t = v => { const x = Math.abs(v); let k = 0; while (k < bounds.length && x >= bounds[k]) k++; return (k + 1) / CLASSES; };
    return { kind: 'rank', lo: a[0], hi, bounds, t };
  }
  const d = Math.max(1, decades), lo = hi / 10 ** d;
  return { kind: 'log', lo, hi, decades: d, bounds: [], t: v => Math.max(0, Math.min(1, 1 + Math.log10(Math.abs(v) / hi) / d)) };
}

// is a value a hot spot: at least `share` of the score (by size; share 0: every value that is not 0)
export const isHot = (v, score, share) => !!v && (!share || Math.abs(v) >= share * Math.abs(score || 0));

// the fill of a country: none, grey below the threshold, else from the light to the full colour (CSS)
export function fill(v, sc, hot) {
  if (!v) return 'var(--surface)';
  if (!hot) return 'color-mix(in srgb, var(--fg) 18%, var(--surface))';
  return mix(v < 0, sc.t(v));
}
export const mix = (neg, t) => `color-mix(in srgb, var(${neg ? '--neg' : '--hot'}) ${Math.round(20 + 80 * t)}%, var(${neg ? '--neg-soft' : '--hot-soft'}))`;

// the box around a country's path (absolute M/L/Z in the map's pixels, as /api/regional/map draws them): [x0, y0, x1, y1]
export function bbox(d) {
  const n = (d.match(/-?\d+(?:\.\d+)?/g) || []).map(Number);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i + 1 < n.length; i += 2) {
    x0 = Math.min(x0, n[i]); x1 = Math.max(x1, n[i]); y0 = Math.min(y0, n[i + 1]); y1 = Math.max(y1, n[i + 1]);
  }
  return isFinite(x0) ? [x0, y0, x1, y1] : null;
}
// a hot spot too small to see on the world map (Switzerland, Singapore …) gets a ring around it
export const RING_BELOW = 16;  // pixels of the 960 × 480 map, the larger side of the box
export const needsRing = b => !!b && Math.max(b[2] - b[0], b[3] - b[1]) < RING_BELOW;
