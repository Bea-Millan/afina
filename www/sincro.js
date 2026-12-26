// Casa una grabación con su partitura, para que las notas sigan el pulso de quien toca.
// Corre aparte (Worker), para no parar la pantalla. No sale nada del móvil.
//
// Recibe { audio, rate, steps }: el sonido en mono (Float32Array, unos 22 kHz) y la partitura en trocitos
// de media negra seguidos, cada uno { ms, chroma, attack }: lo que dura escrito, cuánto suena cada una de
// las 12 notas (do = 0) y si empieza alguna nota.
// Devuelve { times, match }: en qué segundo de la grabación empieza cada trocito, más el final del último,
// y cuánto se parecen (de -1 a 1). Mientras tanto manda { progress } de 0 a 1.
//
// Compara las notas que suenan y los ataques con lo escrito, y elige el camino que más se parece sin
// cambiar de velocidad más de lo razonable (programación dinámica con la velocidad como estado).
const HOP = 256;
const SPEEDS = 30, SPEED_STEP = Math.log(1.035); // velocidades posibles alrededor de la media: ×0,6 a ×1,66
const REACH = 4;             // cuántas de esas velocidades puede cambiar de un trocito al siguiente
const CHANGE_COST = 20;
const ATTACK_WEIGHT = 0.5;

function makeFFT(n) {
  const cos = new Float32Array(n / 2), sin = new Float32Array(n / 2), rev = new Uint32Array(n);
  for (let i = 0; i < n / 2; i++) { cos[i] = Math.cos((2 * Math.PI * i) / n); sin[i] = Math.sin((2 * Math.PI * i) / n); }
  for (let i = 1; i < n; i++) rev[i] = (rev[i >> 1] >> 1) | (i & 1 ? n >> 1 : 0);
  const window = Float32Array.from({ length: n }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / n));
  const re = new Float32Array(n), im = new Float32Array(n), mag = new Float32Array(n / 2);
  // Espectro del trozo centrado en la muestra center.
  return (x, center) => {
    const from = center - n / 2;
    for (let i = 0; i < n; i++) { re[rev[i]] = (x[from + i] || 0) * window[i]; im[i] = 0; }
    for (let size = 2; size <= n; size *= 2) {
      const half = size / 2, step = n / size;
      for (let i = 0; i < n; i += size) {
        for (let j = 0; j < half; j++) {
          const a = i + j, b = a + half, c = cos[j * step], s = sin[j * step];
          const tr = re[b] * c + im[b] * s, ti = im[b] * c - re[b] * s;
          re[b] = re[a] - tr; im[b] = im[a] - ti;
          re[a] += tr; im[a] += ti;
        }
      }
    }
    for (let i = 0; i < n / 2; i++) mag[i] = Math.hypot(re[i], im[i]);
    return mag;
  };
}

// Resta la media y deja el vector con longitud 1. El silencio queda a cero.
function normalize(v, at) {
  let mean = 0, size = 0;
  for (let k = 0; k < 12; k++) mean += v[at + k] / 12;
  for (let k = 0; k < 12; k++) { v[at + k] -= mean; size += v[at + k] ** 2; }
  size = Math.sqrt(size);
  for (let k = 0; k < 12; k++) v[at + k] = size > 1e-6 ? v[at + k] / size : 0;
}

// Qué notas suenan en cada momento, sin mirar la octava.
function chromaOf(audio, rate, frames, progress) {
  const n = 4096, fft = makeFFT(n), hz = rate / n, out = new Float32Array(frames * 12);
  const first = Math.ceil(110 / hz), last = Math.min(n / 2 - 2, Math.floor(2100 / hz));
  for (let f = 0; f < frames; f += 2) {
    const mag = fft(audio, f * HOP);
    for (let i = first; i <= last; i++) {
      if (mag[i] < mag[i - 1] || mag[i] < mag[i + 1]) continue; // solo los picos
      const a = mag[i - 1], b = mag[i], c = mag[i + 1], den = a - 2 * b + c;
      const midi = 69 + 12 * Math.log2(((i + (den ? (a - c) / (2 * den) : 0)) * hz) / 440);
      out[f * 12 + (((Math.round(midi) % 12) + 12) % 12)] += b;
    }
    if (f % 1000 === 0) progress(f / frames);
  }
  const all = Float32Array.from(out).sort(), top = all[Math.floor(all.length * 0.999)] || 1;
  for (let f = 0; f < frames; f += 2) {
    for (let k = 0; k < 12; k++) out[f * 12 + k] = Math.log1p((5 * out[f * 12 + k]) / top);
    normalize(out, f * 12);
    if (f + 1 < frames) out.copyWithin((f + 1) * 12, f * 12, (f + 1) * 12);
  }
  return out;
}

// Cuánto empieza a sonar algo en cada momento, de 0 a 1.
function attacksOf(audio, rate, frames, progress) {
  const n = 1024, fft = makeFFT(n), bands = 48, edges = [];
  for (let b = 0; b <= bands; b++) edges.push(Math.round((80 * (8000 / 80) ** (b / bands) * n) / rate));
  const raw = new Float32Array(frames);
  let before = null;
  for (let f = 0; f < frames; f++) {
    const mag = fft(audio, f * HOP), now = new Float32Array(bands);
    for (let b = 0; b < bands; b++) {
      let e = 0;
      for (let i = edges[b]; i < Math.max(edges[b] + 1, edges[b + 1]); i++) e += mag[i] ** 2;
      now[b] = Math.log10(e + 1e-3);
      if (before) raw[f] += Math.max(0, now[b] - before[b]);
    }
    before = now;
    if (f % 1000 === 0) progress(f / frames);
  }
  const sorted = Float32Array.from(raw).sort(), top = sorted[Math.floor(frames * 0.99)] || 1;
  // Vale también un poquito antes o después.
  return raw.map((x, f) => Math.min(1, Math.max(x, 0.8 * Math.max(raw[f - 1] || 0, raw[f + 1] || 0)) / top));
}

function align({ audio, rate, steps }, progress) {
  const frames = Math.floor(audio.length / HOP), fps = rate / HOP;
  // Dónde empieza y acaba el sonido.
  const loud = new Float32Array(frames);
  for (let f = 0; f < frames; f++) { let e = 0; for (let i = f * HOP; i < (f + 1) * HOP; i++) e += audio[i] ** 2; loud[f] = Math.sqrt(e / HOP); }
  const peak = loud.reduce((a, b) => Math.max(a, b), 0);
  const first = loud.findIndex((x) => x > peak * 0.03), end = loud.findLastIndex((x) => x > peak * 0.01);
  if (peak < 1e-4 || end - first < 5 * fps) throw new Error('silencio');

  const chroma = chromaOf(audio, rate, frames, (p) => progress(p * 0.35));
  const attacks = attacksOf(audio, rate, frames, (p) => progress(0.35 + p * 0.25));

  const P = steps.length, total = steps.reduce((t, s) => t + s.ms, 0);
  const perMs = (end - first) / total; // fotogramas por milisegundo escrito, a la velocidad media
  // Solo se busca cerca de donde caería a velocidad fija.
  const slack = Math.round(5 * fps + (end - first) * 0.05), width = 2 * slack + 1;
  let written = 0;
  const lows = [first - slack];
  steps.forEach((s) => { written += s.ms; lows.push(Math.round(first + written * perMs) - slack); });

  let prev = new Float32Array(SPEEDS * width).fill(-1e9), next = new Float32Array(SPEEDS * width);
  const from = new Uint8Array(P * SPEEDS * width);
  const early = Math.round(0.3 * fps), late = Math.round(3 * fps);
  for (let v = 0; v < SPEEDS; v++) for (let t = slack - early; t <= slack + late; t++) prev[v * width + t] = 0;
  const costs = Array.from({ length: 2 * REACH + 1 }, (_, w) => CHANGE_COST * ((w - REACH) * SPEED_STEP) ** 2);
  const lengths = steps.map((s) => Array.from({ length: SPEEDS }, (_, v) => Math.max(1, Math.round(s.ms * perMs * Math.exp((v - (SPEEDS - 1) / 2) * SPEED_STEP)))));
  const like = new Float32Array(frames + 1); // suma acumulada del parecido con el trocito
  const want = new Float32Array(12);

  for (let p = 0; p < P; p++) {
    want.set(steps[p].chroma.map((x) => Math.log1p(x)));
    normalize(want, 0);
    const lo = lows[p], hi = lows[p + 1], a0 = Math.max(0, lo), a1 = Math.min(frames, hi + width);
    let sum = 0;
    like[a0] = 0;
    for (let f = a0; f < a1; f++) {
      for (let k = 0; k < 12; k++) sum += want[k] * chroma[f * 12 + k];
      like[f + 1] = sum;
    }
    next.fill(-1e9);
    for (let v = 0; v < SPEEDS; v++) {
      const d = lengths[p][v];
      for (let i = 0; i < width; i++) {
        const start = lo + i, stop = start + d, j = stop - hi;
        if (start < 0 || stop > frames || j < 0 || j >= width) continue;
        let best = -1e9, arg = 0;
        for (let w = Math.max(0, REACH - v); w <= 2 * REACH && v + w - REACH < SPEEDS; w++) {
          const x = prev[(v + w - REACH) * width + i] - costs[w];
          if (x > best) { best = x; arg = w; }
        }
        if (best < -1e8) continue;
        next[v * width + j] = best + (like[stop] - like[start]) / d + (steps[p].attack ? ATTACK_WEIGHT * attacks[start] : 0);
        from[(p * SPEEDS + v) * width + j] = arg;
      }
    }
    [prev, next] = [next, prev];
    if (p % 20 === 0) progress(0.6 + (0.4 * p) / P);
  }

  let at = 0;
  prev.forEach((x, i) => { if (x > prev[at]) at = i; });
  if (prev[at] < -1e8) throw new Error('no casa');
  let v = Math.floor(at / width), t = lows[P] + (at % width);
  const cuts = [t];
  for (let p = P - 1; p >= 0; p--) {
    const arg = from[(p * SPEEDS + v) * width + t - lows[p + 1]];
    t -= lengths[p][v];
    v += arg - REACH;
    cuts.push(t);
  }
  cuts.reverse();

  let match = 0, counted = 0;
  steps.forEach((s, p) => {
    want.set(s.chroma.map((x) => Math.log1p(x)));
    normalize(want, 0);
    if (!want.some((x) => x)) return;
    let sum = 0;
    for (let f = cuts[p]; f < cuts[p + 1]; f++) for (let k = 0; k < 12; k++) sum += want[k] * chroma[f * 12 + k];
    match += sum / (cuts[p + 1] - cuts[p]);
    counted++;
  });
  return { times: cuts.map((f) => (f * HOP) / rate), match: counted ? match / counted : 0 };
}

if (typeof WorkerGlobalScope !== 'undefined') {
  self.onmessage = ({ data }) => {
    try {
      self.postMessage(align(data, (progress) => self.postMessage({ progress })));
    } catch (e) {
      self.postMessage({ error: e.message });
    }
  };
} else if (typeof module !== 'undefined') module.exports = { align };
