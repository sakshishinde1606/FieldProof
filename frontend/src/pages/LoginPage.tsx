import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api";
import { useAuth } from "../auth";

export function LoginPage() {
  const navigate = useNavigate();
  const { signIn } = useAuth();
  const [email, setEmail] = useState("admin@example.test");
  const [password, setPassword] = useState("change-me");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(null); setIsSubmitting(true);
    try { await signIn(email, password); navigate("/claims", { replace: true }); }
    catch (caught) { setError(caught instanceof ApiError ? caught.message : "Unable to sign in"); }
    finally { setIsSubmitting(false); }
  }

  return <main className="min-h-screen bg-paper px-6 py-12 text-ink"><div className="mx-auto grid max-w-5xl overflow-hidden rounded-3xl bg-white shadow-xl md:grid-cols-[1.1fr_0.9fr]">
    <section className="bg-navy px-8 py-12 text-white md:px-12"><p className="text-sm font-semibold uppercase tracking-[0.28em] text-blue-200">FieldProof</p><h1 className="mt-20 max-w-md text-4xl font-semibold leading-tight">Prioritize claims for analyst review.</h1><p className="mt-6 max-w-md text-blue-100">Stored evidence and explainable scores help analysts decide what to verify next.</p><p className="mt-24 text-sm text-blue-200">Ranking for analyst review; not proof of fraud.</p></section>
    <section className="px-8 py-12 md:px-12"><h2 className="text-2xl font-semibold">Sign in</h2><p className="mt-2 text-sm text-slate-500">Use an analyst or admin account to view the queue.</p><form className="mt-8 space-y-5" onSubmit={handleSubmit}>
      <label className="block text-sm font-medium text-slate-700">Email<input className="mt-2 w-full rounded-xl border border-slate-300 px-4 py-3 outline-none transition focus:border-navy focus:ring-2 focus:ring-blue-100" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" required /></label>
      <label className="block text-sm font-medium text-slate-700">Password<input className="mt-2 w-full rounded-xl border border-slate-300 px-4 py-3 outline-none transition focus:border-navy focus:ring-2 focus:ring-blue-100" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required /></label>
      {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">{error}</p>}
      <button className="w-full rounded-xl bg-coral px-4 py-3 font-semibold text-white transition hover:bg-[#bf5944] disabled:cursor-not-allowed disabled:opacity-60" type="submit" disabled={isSubmitting}>{isSubmitting ? "Signing in…" : "Sign in"}</button>
    </form></section>
  </div></main>;
}
