import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, downloadClaimQueue, getClaims } from "../api";
import { ScenarioBenchmarkCard } from "../components/ScenarioBenchmarkCard";
import { useAuth } from "../auth";

const statuses = ["", "submitted", "under_review", "closed", "withdrawn"];
const riskBands = ["", "critical", "high", "medium", "low", "insufficient_data"];
function formatDate(value: string) { return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" }).format(new Date(value + "T00:00:00")); }
function riskClass(riskBand: string) { return ({ critical: "bg-red-100 text-red-800", high: "bg-orange-100 text-orange-800", medium: "bg-amber-100 text-amber-800", low: "bg-emerald-100 text-emerald-800", insufficient_data: "bg-slate-200 text-slate-800" } as Record<string, string>)[riskBand] ?? "bg-slate-100 text-slate-700"; }

export function ClaimQueuePage() {
  const navigate = useNavigate();
  const { token, user, signOut } = useAuth();
  const [status, setStatus] = useState("");
  const [riskBand, setRiskBand] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<string[]>([]);
  const limit = 10;
  const query = useQuery({ queryKey: ["claims", { status, riskBand, cursor, limit }], queryFn: () => getClaims(token as string, { status, riskBand, cursor, limit }), enabled: Boolean(token) });
  useEffect(() => { if (query.error instanceof ApiError && query.error.status === 401) { signOut(); navigate("/login", { replace: true }); } }, [navigate, query.error, signOut]);
  function updateFilter(setter: (value: string) => void, value: string) { setter(value); setCursor(null); setCursorHistory([]); }
  function nextPage() { if (!query.data?.next_cursor) return; setCursorHistory((history) => [...history, cursor ?? ""]); setCursor(query.data.next_cursor); }
  function previousPage() { const history = [...cursorHistory]; const previous = history.pop(); setCursorHistory(history); setCursor(previous || null); }

  return <div className="min-h-screen bg-paper text-ink">
    <header className="border-b border-slate-200 bg-white"><div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-5"><div><p className="text-xs font-bold uppercase tracking-[0.25em] text-navy">FieldProof</p><h1 className="mt-1 text-xl font-semibold">Claim ranking queue</h1></div><div className="flex items-center gap-4 text-sm"><span className="hidden text-slate-500 sm:inline">{user?.email}</span><button className="rounded-lg border border-slate-300 px-3 py-2 font-medium hover:bg-slate-50" onClick={signOut}>Sign out</button></div></div></header>
    <main className="mx-auto max-w-7xl px-6 py-8">
      <div className="mb-6 flex flex-col justify-between gap-4 sm:flex-row sm:items-end"><div><p className="text-sm text-slate-500">Review the highest ranked stored evidence first.</p><p className="mt-1 text-xs text-slate-400">Ranking for analyst review; not proof of fraud.</p></div><div className="flex flex-wrap items-center gap-3"><button className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium" onClick={() => void downloadClaimQueue(token as string)}>Download CSV</button><label className="text-sm text-slate-600">Status<select aria-label="Status" className="ml-2 rounded-lg border border-slate-300 bg-white px-3 py-2" value={status} onChange={(event) => updateFilter(setStatus, event.target.value)}>{statuses.map((value) => <option key={value} value={value}>{value ? value.replace("_", " ") : "All statuses"}</option>)}</select></label><label className="text-sm text-slate-600">Risk band<select aria-label="Risk band" className="ml-2 rounded-lg border border-slate-300 bg-white px-3 py-2" value={riskBand} onChange={(event) => updateFilter(setRiskBand, event.target.value)}>{riskBands.map((value) => <option key={value} value={value}>{value ? value.replaceAll("_", " ") : "All bands"}</option>)}</select></label></div></div>
      <ScenarioBenchmarkCard />
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">{query.isPending ? <div className="px-6 py-16 text-center text-slate-500">Loading claims...</div> : query.isError ? <div className="px-6 py-16 text-center text-red-700" role="alert">{query.error.message}</div> : (query.data?.items ?? []).length === 0 ? <div className="px-6 py-16 text-center text-slate-500">No claims match these filters.</div> : <div className="overflow-x-auto"><table className="min-w-full divide-y divide-slate-200 text-left text-sm"><thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500"><tr><th className="px-6 py-4 font-semibold">Policy</th><th className="px-6 py-4 font-semibold">District / crop</th><th className="px-6 py-4 font-semibold">Loss date</th><th className="px-6 py-4 font-semibold">Status</th><th className="px-6 py-4 font-semibold">Risk score</th><th className="px-6 py-4 font-semibold">Band</th></tr></thead><tbody className="divide-y divide-slate-100">{(query.data?.items ?? []).map((claim) => <tr key={claim.id} className="hover:bg-slate-50"><td className="px-6 py-4"><Link className="font-semibold text-navy hover:underline" to={"/claims/" + claim.id}>{claim.policy_ref}</Link><p className="mt-1 text-xs text-slate-400">{claim.id}</p></td><td className="px-6 py-4"><p>{claim.district}</p><p className="mt-1 capitalize text-slate-500">{claim.claimed_crop}</p></td><td className="px-6 py-4 text-slate-600">{formatDate(claim.loss_date)}</td><td className="px-6 py-4"><span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium capitalize text-slate-700">{claim.status.replace("_", " ")}</span></td><td className="px-6 py-4 font-semibold">{claim.latest_assessment ? claim.latest_assessment.score.toFixed(1) : "—"}</td><td className="px-6 py-4">{claim.latest_assessment ? <span className={"rounded-full px-2.5 py-1 text-xs font-semibold capitalize " + riskClass(claim.latest_assessment.risk_band)}>{claim.latest_assessment.risk_band.replaceAll("_", " ")}</span> : <span className="text-slate-400">Unassessed</span>}</td></tr>)}</tbody></table></div>}
        <div className="flex items-center justify-between border-t border-slate-200 px-6 py-4 text-sm text-slate-600"><span>{cursor ? "Showing a later page" : "Showing the first page"}</span><div className="flex gap-2"><button className="rounded-lg border border-slate-300 px-3 py-2 disabled:cursor-not-allowed disabled:opacity-40" onClick={previousPage} disabled={cursorHistory.length === 0 || query.isFetching}>Previous</button><button className="rounded-lg bg-navy px-3 py-2 font-medium text-white disabled:cursor-not-allowed disabled:opacity-40" onClick={nextPage} disabled={!query.data?.next_cursor || query.isFetching}>Next</button></div></div>
      </section>
    </main>
  </div>;
}
