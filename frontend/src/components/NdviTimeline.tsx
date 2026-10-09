import type { Observation } from "../api";

function dateValue(value: string) { return new Date(value + "T00:00:00").getTime(); }
function formatDate(value: string) { return new Intl.DateTimeFormat("en-IN", { month: "short", day: "numeric", year: "numeric" }).format(new Date(value + "T00:00:00")); }
function formatPercent(value: number | null) { return value == null ? "—" : value.toLocaleString("en-IN", { maximumFractionDigits: 1 }) + "%"; }

export function NdviTimeline({ observations, lossDate }: { observations: Observation[]; lossDate: string }) {
  const series = [...observations].sort((a, b) => dateValue(a.window_start) - dateValue(b.window_start));
  const values = series.map((item) => item.mean_ndvi).filter((value): value is number => value != null);
  const min = values.length ? Math.min(0, ...values) : 0;
  const max = values.length ? Math.max(1, ...values) : 1;
  const firstDate = series.length ? dateValue(series[0].window_start) : dateValue(lossDate);
  const lastDate = series.length ? dateValue(series[series.length - 1].window_end) : dateValue(lossDate);
  const span = Math.max(lastDate - firstDate, 1);
  const point = (item: Observation, index: number) => {
    const x = 8 + ((dateValue(item.window_start) - firstDate) / span) * 84;
    const y = item.mean_ndvi == null ? 86 : 86 - ((item.mean_ndvi - min) / Math.max(max - min, 1)) * 68;
    return { x, y, item, index };
  };
  const points = series.map(point);
  const line = points.filter(({ item }) => item.mean_ndvi != null).map(({ x, y }) => `${x},${y}`).join(" " );
  const lossX = 8 + ((dateValue(lossDate) - firstDate) / span) * 84;
  const clampedLossX = Math.max(8, Math.min(92, lossX));
  const hasPilot = series.some((item) => item.source === "sentinel2_pilot");
  const hasFixture = series.some((item) => item.source !== "sentinel2_pilot");

  return <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm" aria-label="Stored NDVI observations">
    <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-end"><div><h3 className="text-lg font-semibold">NDVI timeline</h3><p className="mt-1 text-sm text-slate-500">Stored satellite composites and coverage metadata. NDVI is an observation and is not a crop-loss percentage. The loss date is shown for chronology.</p><div className="mt-2 flex flex-wrap gap-2 text-xs">{hasPilot && <span className="rounded-full bg-blue-100 px-2 py-1 font-medium text-blue-800">Recorded Sentinel-2 pilot</span>}{hasFixture && <span className="rounded-full bg-slate-100 px-2 py-1 font-medium text-slate-700">Recorded demo fixture</span>}</div></div><span className="text-xs text-slate-500">{series.length} window{series.length === 1 ? "" : "s"}</span></div>
    {series.length === 0 ? <p className="mt-6 rounded-lg bg-slate-50 px-4 py-5 text-sm text-slate-500">No stored observations are available for this parcel.</p> : <div className="mt-5">
      <div className="relative h-56 overflow-hidden rounded-xl border border-slate-100 bg-slate-50" data-testid="ndvi-chart">
        <svg viewBox="0 0 100 100" className="h-full w-full" role="img" aria-label="NDVI values over stored observation windows" preserveAspectRatio="none"><line x1="8" y1="18" x2="92" y2="18" stroke="#e2e8f0" strokeWidth="0.5" /><line x1="8" y1="52" x2="92" y2="52" stroke="#e2e8f0" strokeWidth="0.5" /><line x1="8" y1="86" x2="92" y2="86" stroke="#e2e8f0" strokeWidth="0.5" /><line x1={clampedLossX} y1="8" x2={clampedLossX} y2="90" stroke="#c2410c" strokeDasharray="2 2" strokeWidth="0.7" />{line && <polyline points={line} fill="none" stroke="#0f766e" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />}{points.map(({ x, y, item, index }) => item.mean_ndvi == null ? <circle key={item.id} cx={x} cy="86" r="1.4" fill="#94a3b8" aria-label={`Missing NDVI for window ${index + 1}`} /> : <circle key={item.id} cx={x} cy={y} r="1.7" fill="#0f766e" stroke="white" strokeWidth="0.6" aria-label={`NDVI ${item.mean_ndvi.toFixed(2)} for ${formatDate(item.window_start)}`} />)}</svg>
        <span className="absolute left-2 top-2 text-[11px] text-slate-500">NDVI {max.toFixed(1)}</span><span className="absolute left-2 bottom-8 text-[11px] text-slate-500">NDVI {min.toFixed(1)}</span><span className="absolute top-2 -translate-x-1/2 text-[11px] font-medium text-orange-700" style={{ left: `${clampedLossX}%` }}>Loss date</span>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{series.map((item) => <article key={item.id} className="rounded-lg border border-slate-200 p-3 text-sm"><div className="flex items-baseline justify-between gap-2"><span className="font-medium">{formatDate(item.window_start)}</span><span className="text-lg font-semibold text-teal-700">{item.mean_ndvi == null ? "—" : item.mean_ndvi.toFixed(2)}</span></div><p className="mt-1 text-xs text-slate-500">Through {formatDate(item.window_end)}</p><dl className="mt-3 grid grid-cols-2 gap-2 text-xs"><div><dt className="text-slate-500">Valid pixels</dt><dd className="font-medium text-slate-700">{formatPercent(item.valid_pixel_pct)}</dd></div><div><dt className="text-slate-500">Clear images</dt><dd className="font-medium text-slate-700">{item.cloud_free_obs_count}</dd></div></dl></article>)}</div>
    </div>}
  </section>;
}
