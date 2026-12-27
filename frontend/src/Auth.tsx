import { useEffect, useState } from "react";
import { api, setToken } from "./api";

const DIETS = [
  ["nonveg", "Non-vegetarian (everything)"],
  ["eggetarian", "Eggetarian (veg + egg)"],
  ["veg", "Vegetarian"],
  ["jain", "Jain (veg + Jain-friendly)"],
];
export const ALLERGENS = ["peanut", "dairy", "gluten", "soy", "egg", "tree_nut", "shellfish"];

export function ProfileFields({ v, set, cities }: { v: any; set: (p: any) => void; cities: string[] }) {
  const toggle = (a: string) => set({ allergens: v.allergens.includes(a) ? v.allergens.filter((x: string) => x !== a) : [...v.allergens, a] });
  return (
    <div className="grid gap-3">
      <label className="grid gap-1 text-sm font-medium">
        Diet
        <select className="input" value={v.diet} onChange={(e) => set({ diet: e.target.value })}>
          {DIETS.map(([k, l]) => (
            <option key={k} value={k}>{l}</option>
          ))}
        </select>
      </label>
      <label className="grid gap-1 text-sm font-medium">
        Delivery city
        <select className="input" value={v.city ?? ""} onChange={(e) => set({ city: e.target.value || null })}>
          <option value="">Select a city...</option>
          {cities.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
      <label className="grid gap-1 text-sm font-medium">
        Budget per order incl. delivery (Rs , optional)
        <input className="input" type="number" min={1} step={1} inputMode="numeric" value={v.budget ?? ""} onChange={(e) => set({ budget: e.target.value ? parseInt(e.target.value, 10) : null })} />
      </label>
      <fieldset className="grid gap-1">
        <legend className="text-sm font-medium">Allergens to avoid</legend>
        <div className="flex flex-wrap gap-2">
          {ALLERGENS.map((a) => (
            <label key={a} className={`cursor-pointer rounded-full border px-3 py-1 text-sm ${v.allergens.includes(a) ? "border-brand-600 bg-brand-50 font-semibold text-brand-700" : "border-stone-300 bg-white"}`}>
              <input type="checkbox" className="sr-only" checked={v.allergens.includes(a)} onChange={() => toggle(a)} />
              {a.replace("_", " ")}
            </label>
          ))}
        </div>
        <p className="text-xs text-stone-600">Catalogue allergen data is a filter, not medical advice. Dishes with missing allergen data are hidden for you.</p>
      </fieldset>
    </div>
  );
}

export default function Auth({ onAuthed, notice }: { onAuthed: (profile: any) => void; notice: string | null }) {
  const [mode, setMode] = useState<"signup" | "login">("signup");
  const [cities, setCities] = useState<string[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [profile, setProfile] = useState<any>({ diet: "nonveg", allergens: [], city: null, budget: null });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<{ cities: string[] }>("/api/cities", { auth: false }).then((r) => setCities(r.cities)).catch(() => {});
  }, []);
  const patch = (p: any) => setProfile((x: any) => ({ ...x, ...p }));
  const cleaned = () => Object.fromEntries(Object.entries(profile).filter(([, v]) => v !== null && v !== ""));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api(mode === "signup" ? "/api/auth/signup" : "/api/auth/login", {
        method: "POST", auth: false, body: mode === "signup" ? { email, password, ...cleaned() } : { email, password },
      });
      setToken(r.token);
      onAuthed(r.profile);
    } catch (x: any) {
      setErr(x.message);
    } finally {
      setBusy(false);
    }
  }
  async function guest() {
    setBusy(true);
    setErr(null);
    try {
      const r = await api<{ token: string }>("/api/eval/token", { method: "POST", auth: false, body: cleaned() });
      setToken(r.token);
      const me = await api("/api/auth/me");
      onAuthed(me.profile);
    } catch (x: any) {
      setErr(x.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="mx-auto grid max-w-5xl gap-8 px-4 py-10 md:grid-cols-2">
      <section aria-labelledby="hero">
        <h1 id="hero" className="text-4xl font-extrabold tracking-tight text-stone-900">Twiggy <span className="text-brand-600">Genie</span></h1>
        <p className="mt-3 text-lg text-stone-700">Tell Genie what you crave. It searches real menus that respect your diet, allergens, city and budget - then waits for <strong>your</strong> explicit approval before anything is ordered.</p>
        <ul className="mt-4 list-disc space-y-1 pl-5 text-stone-700">
          <li>Guardrails enforced by the backend, never by the chatbot</li>
          <li>Full quote with fees and ETA before every order</li>
          <li>Simulated commerce only - no payment, no real delivery</li>
        </ul>
        {notice && <p role="alert" className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">{notice}</p>}
      </section>
      <section className="card" aria-label="Account">
        <div className="mb-3 flex gap-2" role="tablist">
          {(["signup", "login"] as const).map((m) => (
            <button key={m} role="tab" aria-selected={mode === m} className={mode === m ? "btn-primary" : "btn-ghost"} onClick={() => setMode(m)}>
              {m === "signup" ? "Create account" : "Sign in"}
            </button>
          ))}
        </div>
        <form onSubmit={submit} className="grid gap-3">
          <label className="grid gap-1 text-sm font-medium">E-mail
            <input className="input" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="grid gap-1 text-sm font-medium">Password (10+ characters)
            <input className="input" type="password" required minLength={10} autoComplete={mode === "signup" ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          {mode === "signup" && <ProfileFields v={profile} set={patch} cities={cities} />}
          {err && <p role="alert" className="rounded-lg bg-red-50 p-2 text-sm text-red-800">{err}</p>}
          <button className="btn-primary" disabled={busy}>{busy ? "Please wait..." : mode === "signup" ? "Create account" : "Sign in"}</button>
        </form>
        <div className="mt-4 border-t pt-4">
          <p className="mb-2 text-sm text-stone-700">Just looking? Create a fresh disposable guest account with the profile above.</p>
          <button className="btn-ghost w-full" onClick={guest} disabled={busy}>Continue as a new guest</button>
        </div>
      </section>
    </main>
  );
}
