// Spike B: the same 10-second flat motion-graphics test scene as spike A, in Remotion (React + SVG,
// rendered by headless Chrome). Every frame is a pure function of useCurrentFrame().
import React from "react";
import {AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig} from "remotion";

const FPS = 30;
const BG = "#f3e9d6", INK = "#262936", SKIN = "#d6a078", HAIR = "#2c2422", SUIT = "#344a70",
  SUIT_D = "#283a5a", SHIRT = "#faf8f2", TIE = "#c43e34", ACC = "#e8a034", GREEN = "#4a966e",
  SKY = "#b0d2de", GROUND = "#cebea0";
const FONT = "'Helvetica Neue', Helvetica, Arial, sans-serif";

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const outCubic = (x: number) => 1 - Math.pow(1 - clamp(x), 3);
const inOut = (x: number) => { x = clamp(x); return x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2; };
const outBack = (x: number, s = 1.70158) => { x = clamp(x); return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2; };

function keys(t: number, pts: [number, number[]][]): number[] {
  if (t <= pts[0][0]) return pts[0][1];
  for (let i = 0; i < pts.length - 1; i++) {
    const [t0, v0] = pts[i], [t1, v1] = pts[i + 1];
    if (t <= t1) { const k = inOut((t - t0) / (t1 - t0)); return v0.map((a, j) => a + (v1[j] - a) * k); }
  }
  return pts[pts.length - 1][1];
}

const POSES: Record<string, number[]> = {          // sh_l, el_l, sh_r, el_r, head
  idle: [8, -6, -8, 6, 0], wave: [8, -6, 145, 30, -4], point: [8, -6, -95, -5, 6],
};
const pose = (t: number, track: [number, string][]) => keys(t, track.map(([tt, p]) => [tt, POSES[p]]));

const Arm: React.FC<{x: number; y: number; sh: number; el: number; fill: string}> = ({x, y, sh, el, fill}) => (
  <g transform={`translate(${x} ${y}) rotate(${sh})`}>
    <rect x={-13} y={-6} width={26} height={92} rx={13} fill={fill} />
    <g transform={`translate(0 80) rotate(${el})`}>
      <rect x={-12} y={-6} width={24} height={84} rx={12} fill={fill} />
      <circle cx={0} cy={86} r={14} fill={SKIN} />
    </g>
  </g>
);

const Founder: React.FC<{t: number; x: number; y: number; s: number; p: number[]; walk: number; talk: number}> =
  ({t, x, y, s, p, walk, talk}) => {
  const br = Math.sin(t * 2.2) * 2, bob = -Math.abs(Math.sin(walk * Math.PI)) * 6, sw = Math.sin(walk * Math.PI) * 26;
  const blink = (t % 3.1) < 0.12 ? 0.15 : 1;
  const mouth = 2 + 8 * Math.abs(Math.sin(t * 14)) * talk;
  return (
    <g transform={`translate(${x} ${y}) scale(${s})`}>
      <ellipse cx={0} cy={0} rx={75} ry={11} fill={INK} opacity={0.12} />
      {[[-1, sw], [1, -sw]].map(([side, a], i) => (
        <g key={i} transform={`translate(${side * 18} ${-150 + bob}) rotate(${a})`}>
          <rect x={-14} y={0} width={28} height={145} rx={12} fill={SUIT_D} />
          <rect x={-16} y={135} width={40} height={16} rx={8} fill={INK} />
        </g>
      ))}
      <g transform={`translate(0 ${bob})`}>
        <Arm x={46} y={-300 + br} sh={p[0] + sw * 0.6} el={p[1]} fill={SUIT_D} />
        <path d={`M-52 ${-320 + br} C-62 -250 -54 -190 -44 -150 L44 -150 C54 -190 62 -250 52 ${-320 + br} Z`} fill={SUIT} />
        <path d={`M-20 ${-322 + br} L0 ${-270 + br} L20 ${-322 + br} Z`} fill={SHIRT} />
        <path d={`M-7 ${-300 + br} L7 ${-300 + br} L10 ${-228 + br} L0 ${-215 + br} L-10 ${-228 + br} Z`} fill={TIE} />
        <g transform={`translate(0 ${-340 + br}) rotate(${p[4]})`}>
          <rect x={-10} y={-10} width={20} height={24} rx={6} fill={SKIN} />
          <ellipse cx={0} cy={-52} rx={42} ry={48} fill={SKIN} />
          <path d="M-44 -50 C-50 -110 40 -125 46 -60 C30 -80 -10 -84 -44 -50 Z" fill={HAIR} />
          <circle cx={-34} cy={-48} r={9} fill={SKIN} />
          {[2, 24].map((ex) => <ellipse key={ex} cx={ex} cy={-53} rx={4} ry={5 * blink} fill={INK} />)}
          <rect x={6} y={-30} width={18} height={mouth} rx={4} fill="#783232" />
        </g>
        <Arm x={-46} y={-300 + br} sh={p[2] - sw * 0.6} el={p[3]} fill={SUIT} />
      </g>
    </g>
  );
};

const Factory: React.FC<{t: number}> = ({t}) => (
  <g transform="translate(1300 720)">
    <ellipse cx={0} cy={0} rx={260} ry={20} fill={INK} opacity={0.12} />
    <rect x={-230} y={-220} width={460} height={220} fill="#c45c46" />
    <path d="M-230 -220 L-115 -300 L-115 -220 L0 -300 L0 -220 L115 -300 L115 -220 L230 -300 L230 -220 Z" fill="#a84a3a" />
    <rect x={120} y={-440} width={50} height={180} fill="#964234" />
    {[0, 1, 2, 3, 4].map((i) => <rect key={i} x={-200 + i * 85} y={-170} width={56} height={70} rx={6} fill="#fcd678" />)}
    <rect x={-40} y={-110} width={80} height={110} rx={8} fill={INK} />
    {[0, 1, 2, 3].map((i) => { const ph = (t * 0.6 + i / 4) % 1; return (
      <circle key={i} cx={145 + 30 * Math.sin(ph * 6 + i)} cy={-460 - 220 * ph} r={20 + 40 * ph} fill="#e6e2dc" opacity={1 - ph} />); })}
  </g>
);

const Coin: React.FC<{x: number; y: number; r: number; tIn: number; t: number}> = ({x, y, r, tIn, t}) => {
  const k = outBack((t - tIn) / 0.45);
  if (k <= 0) return null;
  const lift = 40 * Math.sin(clamp((t - tIn) / 0.45) * Math.PI);
  return (
    <g transform={`translate(${x} ${y - lift}) scale(${k})`}>
      <circle cy={6} r={r} fill="#c4821e" /><circle r={r} fill={ACC} /><circle r={r * 0.74} fill="#f6c45a" />
      <text y={r * 0.36} fontSize={r} fontFamily={FONT} fontWeight={700} fill="#966014" textAnchor="middle">₹</text>
    </g>
  );
};

const SceneOne: React.FC<{t: number}> = ({t}) => {
  const wx = interpolate(t, [0.2, 1.8], [-200, 620], {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
  const walking = t > 0.2 && t < 1.8;
  const p = pose(t, [[1.8, "idle"], [2.1, "wave"], [3.0, "wave"], [3.3, "point"], [5.4, "point"]]);
  return (<>
    <rect x={-2000} y={-2000} width={6000} height={2720} fill={SKY} />
    <rect x={-2000} y={720} width={6000} height={1700} fill={GROUND} />
    {[[300, 220, 70], [1500, 170, 90], [1100, 300, 55]].map(([cx, cy, r], i) => {
      const dx = ((t * 12 * (1 + i * 0.4)) % 2400 - 200) * 0.2;
      return [[0, 0, r], [r * 0.9, 10, r * 0.8], [-r * 0.9, 12, r * 0.75]].map(([ox, oy, rr], j) =>
        <circle key={`${i}${j}`} cx={cx + dx + ox} cy={cy + oy} r={rr} fill="#fafaf8" opacity={0.9} />);
    })}
    <Factory t={t} />
    <Founder t={t} x={wx} y={760} s={1.15} p={p} walk={walking ? t * 2 : 0} talk={t > 2 && t < 4.6 ? 1 : 0} />
    {[0, 1, 2, 3, 4].map((i) => <Coin key={i} x={1050 + i * 120} y={560 - (i % 2) * 60} r={44} tIn={3.6 + i * 0.12} t={t} />)}
  </>);
};

const DATA: [string, number][] = [["FY20", 1200], ["FY21", 1900], ["FY22", 2600], ["FY23", 3400], ["FY24", 4200]];

const SceneTwo: React.FC<{t: number}> = ({t}) => {
  const bw = 120, gap = 46, hmax = 420, total = DATA.length * bw + (DATA.length - 1) * gap, x0 = 960 - total / 2, y = 820;
  const v = Math.round(4200 * outCubic((t - 7.4) / 1.4));
  const kb = outBack((t - 7.3) / 0.5), pa = outCubic((t - 8.4) / 0.6);
  return (<>
    <rect x={-2000} y={-2000} width={6000} height={6000} fill={BG} />
    {Array.from({length: 12}, (_, i) => <circle key={i} cx={160 * i - 100} cy={980 + 30 * Math.sin(i)} r={90} fill="#ecdec4" />)}
    <text x={960} y={170} fontSize={64} fontFamily={FONT} fontWeight={700} fill={INK} textAnchor="middle">REVENUE, ₹ CRORE</text>
    <line x1={x0 - 30} y1={y} x2={x0 + total + 30} y2={y} stroke={INK} strokeOpacity={0.8} strokeWidth={6} strokeLinecap="round" />
    {DATA.map(([lab, val], i) => {
      const k = outCubic((t - (5.6 + i * 0.28)) / 0.7);
      if (k <= 0) return null;
      const h = hmax * val / 4200 * k, bx = x0 + i * (bw + gap), fill = i === DATA.length - 1 ? GREEN : SUIT;
      return (<g key={lab}>
        <rect x={bx} y={y - h} width={bw} height={h} rx={Math.min(14, h / 2)} fill={fill} />
        <rect x={bx} y={y - Math.min(h, 14)} width={bw} height={Math.min(h, 14)} fill={fill} />
        <text x={bx + bw / 2} y={y + 48} fontSize={34} fontFamily={FONT} fontWeight={700} fill={INK} opacity={0.8} textAnchor="middle">{lab}</text>
        <text x={bx + bw / 2} y={y - h - 18} fontSize={36} fontFamily={FONT} fontWeight={700} fill={INK} opacity={clamp(k * 2)} textAnchor="middle">
          ₹{Math.floor(val * k).toLocaleString("en-US")}</text>
      </g>);
    })}
    {t > 7.3 && <g transform={`translate(1560 360) scale(${kb})`}>
      <rect x={-210} y={-110} width={420} height={190} rx={28} fill={GREEN} />
      <text y={10} fontSize={82} fontFamily={FONT} fontWeight={700} fill={SHIRT} textAnchor="middle">₹{v.toLocaleString("en-US")} cr</text>
      <text y={62} fontSize={34} fontFamily={FONT} fontWeight={700} fill={SHIRT} opacity={0.9} textAnchor="middle">+250% in 4 years</text>
    </g>}
    {t > 8.4 && <path d={`M1380 420 Q1300 520 1250 ${560 * pa + 420 * (1 - pa)}`} stroke={INK} strokeOpacity={0.85} strokeWidth={10} fill="none" strokeLinecap="round" />}
  </>);
};

const camera = (t: number) => t < 5
  ? keys(t, [[0, [960, 540, 1]], [2, [960, 540, 1]], [4.2, [880, 520, 1.18]], [5, [900, 520, 1.2]]])
  : keys(t, [[5, [960, 540, 1.08]], [6, [960, 540, 1]], [8.6, [1060, 500, 1.06]], [10, [1080, 490, 1.08]]]);

const World: React.FC<{t: number; w: number; h: number; which: 1 | 2}> = ({t, w, h, which}) => {
  const [cx, cy, z] = camera(t);
  const k = h > w ? (h / 1080) * 0.62 : Math.min(w / 1920, h / 1080);
  return (
    <svg width={w} height={h} style={{position: "absolute"}}>
      <g transform={`translate(${w / 2} ${h / 2}) scale(${k * z}) translate(${-cx} ${-cy})`}>
        {which === 1 ? <SceneOne t={t} /> : <SceneTwo t={t} />}
      </g>
    </svg>
  );
};

const Hud: React.FC<{t: number; w: number}> = ({t, w}) => {
  const title = "THE FOUNDER WHO BUILT A ₹4,200 CR EMPIRE";
  const n = Math.floor(clamp((t - 0.4) / 1.6) * title.length), a = 1 - clamp((t - 4.4) / 0.4);
  if (!n || a <= 0) return null;
  const k = w / 1920;
  return (
    <svg width={w} height={w} style={{position: "absolute"}}>
      <g transform={`scale(${k})`} opacity={a}>
        <rect x={120} y={70} width={1060} height={92} rx={18} fill={INK} fillOpacity={0.92} />
        <text x={150} y={135} fontSize={46} fontFamily={FONT} fontWeight={700} fill={SHIRT}>{title.slice(0, n)}</text>
      </g>
    </svg>
  );
};

export const Scene: React.FC = () => {
  const frame = useCurrentFrame();
  const {width: w, height: h} = useVideoConfig();
  const t = frame / FPS;
  if (t < 4.8) return <AbsoluteFill><World t={t} w={w} h={h} which={1} /><Hud t={t} w={w} /></AbsoluteFill>;
  if (t > 5.4) return <AbsoluteFill><World t={t} w={w} h={h} which={2} /></AbsoluteFill>;
  const r = inOut((t - 4.8) / 0.6) * Math.hypot(w, h) * 0.55;
  const cx = w * 0.68, cy = h * 0.45;
  return (
    <AbsoluteFill>
      <World t={t} w={w} h={h} which={1} /><Hud t={t} w={w} />
      <AbsoluteFill style={{clipPath: `circle(${Math.max(r, 0.1)}px at ${cx}px ${cy}px)`}}>
        <World t={t} w={w} h={h} which={2} />
      </AbsoluteFill>
      <svg width={w} height={h} style={{position: "absolute"}}>
        <circle cx={cx} cy={cy} r={Math.max(r, 0.1)} fill="none" stroke={ACC} strokeWidth={10 * h / 1080} />
      </svg>
    </AbsoluteFill>
  );
};
void Easing;
