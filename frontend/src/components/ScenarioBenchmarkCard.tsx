import { useQuery } from "@tanstack/react-query";
import { getScenarioBenchmark } from "../api";
import { useAuth } from "../auth";

function percent(value: number) { return (value * 100).toFixed(1) + "%"; }

export function ScenarioBenchmarkCard() {
  const { token } = useAuth();
  const query = useQuery({ queryKey: ["scenario-benchmark"], queryFn: () => getScenarioBenchmark(token as string), enabled: Boolean(token) });

  if (query.isPending) return <section aria-label="Synthetic scenario benchmark" className="mb-6 rounded-2xl border border-slate-200 bg-white p-5 text-sm text-slate-500">Loading synthetic scenario benchmark...</section>;
  if (query.isError) return <section aria-label="Synthetic scenario benchmark" className="mb-6 rounded-2xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">Synthetic scenario results are unavailable.</section>;

  const report = query.data;
  return <section aria-labelledby="benchmark-heading" className="mb-6 rounded-2xl border border-blue-200 bg-blue-50/70 p-6">
    <div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-wide text-blue-800">{report.result_type}</p><h2 id="benchmark-heading" className="mt-1 text-lg font-semibold">Scenario benchmark</h2><p className="mt-1 max-w-3xl text-sm text-slate-600">{report.target_definition}</p></div><span className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-slate-600">Scoring {report.scoring_version}</span></div>
    <p className="mt-3 text-sm font-semibold text-blue-950">{report.disclaimer}</p>
    <p className="mt-1 text-xs text-slate-600">Satellite evidence in these scenarios is recorded fixture data, not live Sentinel-2.</p>
    <p className="mt-1 text-xs text-slate-600">{report.interpretation_note}</p>
    <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><p className="rounded-lg bg-white p-3 text-sm">Precision@{report.metrics.k}<strong className="float-right">{percent(report.metrics.precision_at_k)}</strong></p><p className="rounded-lg bg-white p-3 text-sm">Recall@{report.metrics.k}<strong className="float-right">{percent(report.metrics.recall_at_k)}</strong></p><p className="rounded-lg bg-white p-3 text-sm">Top-decile lift<strong className="float-right">{report.metrics.top_decile_lift.toFixed(2)}x</strong></p><p className="rounded-lg bg-white p-3 text-sm">Missing-data rate<strong className="float-right">{percent(report.missing_data_rate)}</strong></p></div>
    <details className="mt-4 text-sm"><summary className="cursor-pointer font-semibold">Component ablation</summary><div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
      {Object.entries(report.component_ablation).map(([component, metrics]) => <p key={component} className="rounded-lg bg-white p-3 capitalize">Without {component.replaceAll("_", " ")}<br /><span className="text-xs text-slate-600">P@{metrics.k} {percent(metrics.precision_at_k)} / R@K {percent(metrics.recall_at_k)} / lift {metrics.top_decile_lift.toFixed(2)}x</span></p>)}
    </div></details>
    <div className="mt-4 overflow-x-auto"><table className="min-w-full divide-y divide-blue-100 text-left text-xs"><thead><tr><th className="px-3 py-2">Synthetic archetype</th><th className="px-3 py-2">Score</th><th className="px-3 py-2">Review priority</th><th className="px-3 py-2">Unavailable evidence</th></tr></thead><tbody>{report.scenarios.map((scenario) => <tr key={scenario.scenario_id} className="border-t border-blue-100"><td className="px-3 py-2">{scenario.archetype}</td><td className="px-3 py-2">{scenario.score.toFixed(1)}</td><td className="px-3 py-2">{scenario.review_priority ? "Yes" : "No"}</td><td className="px-3 py-2">{scenario.missing_components.length ? scenario.missing_components.join(", ") : "None"}</td></tr>)}</tbody></table></div>
  </section>;
}
