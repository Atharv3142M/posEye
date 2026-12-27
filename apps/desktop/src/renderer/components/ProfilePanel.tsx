import { useEffect, useRef, useState } from "react";
import type { XY } from "../utils/map";
import { along, heightRange, nearestSample, profileCsv, profilePath, ticks, type Profile } from "../utils/profile";
import Button from "./Button";

const HEIGHT = 170, LEFT = 58, RIGHT = 74, TOP = 12, BOTTOM = 26;
const SERIES = [["dsm", "Surface"], ["dtm", "Ground"]] as const;

type Props = { name: string; epsg: number | null; line: XY[]; profile: Profile | null; error?: string; onHover: (at: XY | null) => void };

/** Heights along the line drawn on the map. */
export default function ProfilePanel({ name, epsg, line, profile, error, onHover }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [at, setAt] = useState<number | null>(null);

  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(Math.max(260, entry.contentRect.width)));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);

  useEffect(() => setAt(null), [profile]);

  const count = profile ? profile.distance.length : 0;
  const range = profile && heightRange(profile);
  useEffect(() => { onHover(at != null && profile && at < count ? along(line, profile.distance[at] / profile.length) : null); }, [at, count, profile, line, onHover]);
  useEffect(() => () => onHover(null), [onHover]);

  const hint = line.length < 2 ? "The heights along the line appear here after its second point." : error ? `The heights could not be read. ${error}` : !profile ? "Reading heights" : !range ? "There are no heights along this line." : null;
  const chart = () => {
    const [lo, hi] = range!, pad = Math.max((hi - lo) * 0.08, 0.05);
    const x = (i: number) => LEFT + (profile!.distance[i] / profile!.length) * (width - LEFT - RIGHT);
    const y = (z: number) => TOP + ((hi + pad - z) / (hi - lo + 2 * pad)) * (HEIGHT - TOP - BOTTOM);
    const exaggeration = (HEIGHT - TOP - BOTTOM) / (hi - lo + 2 * pad) / ((width - LEFT - RIGHT) / profile!.length);
    const step = (by: number) => setAt((now) => Math.max(0, Math.min(count - 1, (now ?? 0) + by)));
    const shown = SERIES.filter(([key]) => profile![key]);
    const value = (key: "dsm" | "dtm", i: number) => { const z = profile![key]?.[i]; return z == null ? "none" : `${z.toFixed(2)} m`; };
    const ends = shown.map(([key, label]) => ({ key, label, y: y(profile![key]!.filter((z) => z != null).pop() ?? lo) }));
    if (ends.length === 2 && Math.abs(ends[0].y - ends[1].y) < 14) { const mid = (ends[0].y + ends[1].y) / 2; ends[0].y = mid - 7; ends[1].y = mid + 7; }
    const first = (key: "dsm" | "dtm") => { const z = profile![key]; return z && z[0] != null && z[z.length - 1] != null ? z[z.length - 1]! - z[0] : null; };
    const read = at != null ? [`${profile!.distance[at].toFixed(1)} m along`, ...shown.map(([key, label]) => `${label} ${value(key, at)}`)] : [
      `${profile!.length.toFixed(1)} m long`,
      ...shown.map(([key, label]) => { const d = first(key); return `${label} ${d == null ? "has no height at one end" : `${d >= 0 ? "rises" : "falls"} ${Math.abs(d).toFixed(2)} m from start to end`}`; }),
    ];
    return (
      <>
        <p className="profile-read" aria-live="polite">{read.map((r) => <span key={r}>{r}</span>)}</p>
        <svg
          width={width} height={HEIGHT} tabIndex={0} role="img"
          aria-label={`Heights along a line ${profile!.length.toFixed(0)} m long, from ${lo.toFixed(1)} to ${hi.toFixed(1)} m. Left and right arrow keys read single places.`}
          onMouseMove={(e) => setAt(nearestSample(profile!.distance, ((e.clientX - e.currentTarget.getBoundingClientRect().left - LEFT) / (width - LEFT - RIGHT)) * profile!.length))}
          onMouseLeave={() => setAt(null)}
          onBlur={() => setAt(null)}
          onKeyDown={(e) => {
            const by = { ArrowLeft: -1, ArrowRight: 1, PageDown: -count, PageUp: count, Home: -count, End: count }[e.key];
            if (!by) return;
            e.preventDefault();
            step(Math.abs(by) === 1 ? by * Math.max(1, Math.round(count / (e.shiftKey ? 400 : 100))) : by);
          }}
        >
          {ticks(lo - pad, hi + pad, 4).map((z) => (
            <g key={z}><line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(z)} y2={y(z)} /><text x={LEFT - 8} y={y(z) + 4} textAnchor="end">{z} m</text></g>
          ))}
          {ticks(0, profile!.length, Math.max(2, Math.floor(width / 130))).map((d) => (
            <text key={d} x={LEFT + (d / profile!.length) * (width - LEFT - RIGHT)} y={HEIGHT - 6} textAnchor="middle">{d} m</text>
          ))}
          {/* The ground goes on top: where both are the same, there is nothing above it. */}
          {shown.map(([key]) => <path key={key} className={key} d={profilePath(profile![key]!, x, y)} />)}
          {ends.map((e) => <g key={e.key}><line className={e.key} x1={width - RIGHT + 6} x2={width - RIGHT + 16} y1={e.y} y2={e.y} /><text x={width - RIGHT + 20} y={e.y + 4}>{e.label}</text></g>)}
          {at != null && <line className="cursor" x1={x(at)} x2={x(at)} y1={TOP} y2={HEIGHT - BOTTOM} />}
          {at != null && shown.map(([key]) => { const z = profile![key]![at]; return z != null && <circle key={key} className={key} cx={x(at)} cy={y(z)} r={4} />; })}
        </svg>
        <p className="muted small">Heights are drawn {exaggeration >= 10 ? exaggeration.toFixed(0) : exaggeration.toFixed(1)} times as tall as lengths, one every {(profile!.length / (count - 1)).toFixed(2)} m. The line breaks where a file has no height.</p>
      </>
    );
  };

  function save() {
    const url = URL.createObjectURL(new Blob([profileCsv(profile!, line, epsg)], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${name}-profile.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  return (
    <section className="profile" aria-label="Elevation profile">
      <header>
        <h2>Elevation profile</h2>
        {range && <Button variant="ghost" onClick={save}>Save as CSV</Button>}
      </header>
      <div ref={box}>{hint ? <p className="muted" role="status">{hint}</p> : chart()}</div>
    </section>
  );
}
