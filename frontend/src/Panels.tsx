import { useCallback, useEffect, useState } from "react";
import { api, inr } from "./api";
import { DishCard } from "./Chat";
import { ProfileFields } from "./Auth";

export function Cart({ cart, reload, onOrdered }: { cart: any; reload: () => void; onOrdered: (id: string) => void }) {
  const [quote, setQuote] = useState<any>(null);
  const [renewal, setRenewal] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (!quote) return;
    const t = setInterval(() => setLeft(Math.max(0, Math.floor((new Date(quote.expires_at).getTime() - Date.now()) / 1000))), 500);
    return () => clearInterval(t);
  }, [quote]);
  useEffect(() => { setQuote(null); setRenewal(null); }, [cart?.version]);

  async function run(fn: () => Promise<void>) {
    setBusy(true); setMsg(null);
    try { await fn(); } catch (e: any) {
      setMsg(e.message);
      if (["CONFIRMATION_EXPIRED", "CONFIRMATION_INVALIDATED", "PRICE_CHANGED", "STALE_CART"].includes(e.code)) { setQuote(null); setRenewal(null); }
    } finally { setBusy(false); reload(); }
  }
  const change = (id: number, q: number) => run(async () => { await api(`/api/cart/items/${id}`, { method: "PATCH", body: { quantity: q } }); });
  const del = (id: number) => run(async () => { await api(`/api/cart/items/${id}`, { method: "DELETE" }); });
  const review = () => run(async () => { const q = await api("/api/orders/preview", { method: "POST" }); setQuote(q); setLeft(300); });
  const approve = () => run(async () => {
    const body: any = { confirmation_id: quote.confirmation_id };
    if (renewal) body.renewal_id = renewal;
    const r = await api("/api/orders", { method: "POST", body });
    if (!r.placed) { setRenewal(r.renewal_id); setMsg(r.message); return; }
    setQuote(null); setRenewal(null); onOrdered(r.order.id);
  });
  const items = cart?.items ?? [];
  return (
    <section className="card" aria-label="Cart">
      <h2 className="text-lg font-bold">Your cart</h2>
      {!cart ? <p className="text-sm text-stone-600" role="status">Loading cart...</p> : items.length === 0 ? <p className="text-sm text-stone-600">Your cart is empty. Ask Genie or browse dishes.</p> : (
        <>
          <p className="text-sm text-stone-600">{cart.restaurant?.name} - {cart.restaurant?.city}</p>
          <ul className="mt-2 divide-y">
            {items.map((i: any) => (
              <li key={i.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                <span className="min-w-0 flex-1"><strong>{i.name}</strong><br /><span className="text-stone-600">{inr(i.unit_price)} each</span>
                  {i.issue && <span className="block text-red-700" role="alert">⚠ {i.issue.message}</span>}</span>
                <label className="sr-only" htmlFor={`cq-${i.id}`}>Quantity of {i.name}</label>
                <input id={`cq-${i.id}`} className="input w-16" type="number" min={1} max={cart.limits.max_item_quantity} defaultValue={i.quantity} key={`${i.id}-${i.quantity}`}
                  onBlur={(e) => { const v = parseInt(e.target.value, 10); if (v && v !== i.quantity) change(i.id, v); }} />
                <span className="w-16 text-right font-semibold">{inr(i.line_total)}</span>
                <button className="btn-ghost px-2" aria-label={`Remove ${i.name}`} onClick={() => del(i.id)}>✕</button>
              </li>
            ))}
          </ul>
          <dl className="mt-2 grid grid-cols-2 gap-1 text-sm">
            <dt>Subtotal</dt><dd className="text-right">{inr(cart.subtotal)}</dd>
            <dt>Delivery fee</dt><dd className="text-right">{inr(cart.delivery_fee)}</dd>
            <dt className="font-bold">Total</dt><dd className="text-right font-bold">{inr(cart.total)}</dd>
          </dl>
          {cart.eta && <p className="mt-1 text-xs text-stone-600">ETA ~{cart.eta.estimated_delivery_minutes} min - {cart.eta.basis}</p>}
          {cart.issues?.map((i: any, k: number) => <p key={k} className="mt-1 text-sm text-red-700" role="alert">⚠ {i.message}</p>)}
          {!quote && <button className="btn-primary mt-3 w-full" disabled={busy || !cart.can_checkout} onClick={review}>Review order</button>}
        </>
      )}
      {quote && (
        <div className="mt-3 rounded-xl border-2 border-brand-500 bg-brand-50 p-3" role="region" aria-label="Order quote">
          <h3 className="font-bold">Confirm this quote</h3>
          <p className="text-sm">{quote.restaurant.name} ({quote.restaurant.city})</p>
          <ul className="my-1 text-sm">{quote.items.map((i: any) => <li key={i.dish_id}>{i.quantity} x {i.name} @ {inr(i.unit_price)} = {inr(i.line_total)}</li>)}</ul>
          <p className="text-sm">Subtotal {inr(quote.subtotal)} + delivery {inr(quote.delivery_fee)} = <strong>{inr(quote.total)}</strong></p>
          <p className="text-xs text-stone-700">ETA ~{quote.estimated_delivery_minutes} min - {quote.eta_basis}</p>
          <p className={`text-xs ${left === 0 ? "font-bold text-red-700" : "text-stone-700"}`} role="timer">{left === 0 ? "Quote expired - review again." : `Expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`}</p>
          {quote.requires_renewed_approval && !renewal && <p className="mt-1 text-xs font-semibold">Above Rs 2,000: you must approve twice (two separate clicks).</p>}
          {renewal && <p className="mt-1 text-sm font-semibold" role="alert">First approval recorded. Approve once more to place the {inr(quote.total)} order.</p>}
          <div className="mt-2 flex gap-2">
            <button className="btn-primary flex-1" disabled={busy || left === 0} onClick={approve}>{renewal ? "Approve again & place order" : "I approve - place order"}</button>
            <button className="btn-ghost" disabled={busy} onClick={() => { setQuote(null); setRenewal(null); }}>Cancel</button>
          </div>
          <p className="mt-1 text-xs text-stone-600">Simulated order. No payment is taken.</p>
        </div>
      )}
      {msg && <p className="mt-2 rounded-lg bg-red-50 p-2 text-sm text-red-800" role="alert">{msg}</p>}
    </section>
  );
}

const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

export function Orders({ focus }: { focus: string | null }) {
  const [orders, setOrders] = useState<any[] | null>(null);
  const [open, setOpen] = useState<string | null>(focus);
  const [track, setTrack] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { setOrders((await api("/api/orders")).items); } catch (e: any) { setErr(e.message); }
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [load]);
  useEffect(() => { if (focus) setOpen(focus); }, [focus]);
  useEffect(() => {
    if (!open) { setTrack(null); return; }
    let live = true;
    const f = () => api(`/api/orders/${open}/track`).then((t) => live && setTrack(t)).catch((e) => live && setErr(e.message));
    f(); const t = setInterval(f, 3000);
    return () => { live = false; clearInterval(t); };
  }, [open]);
  async function cancel(id: string) {
    setErr(null);
    try { setTrack(await api(`/api/orders/${id}/cancel`, { method: "POST" })); load(); } catch (e: any) { setErr(e.message); }
  }
  return (
    <section className="card" aria-label="Orders">
      <h2 className="text-lg font-bold">Orders</h2>
      {err && <p className="rounded bg-red-50 p-2 text-sm text-red-800" role="alert">{err}</p>}
      {orders === null ? <p role="status" className="text-sm">Loading orders...</p> : orders.length === 0 ? <p className="text-sm text-stone-600">No orders yet.</p> : (
        <ul className="mt-2 space-y-2">
          {orders.map((o) => (
            <li key={o.id} className="rounded-lg border p-2 text-sm">
              <button className="flex w-full items-center justify-between text-left" aria-expanded={open === o.id} onClick={() => setOpen(open === o.id ? null : o.id)}>
                <span><strong className="font-mono">{o.id}</strong> - {o.restaurant.name}</span>
                <span className="rounded-full bg-stone-100 px-2 py-0.5 text-xs font-semibold">{o.status.replaceAll("_", " ")}</span>
              </button>
              {open === o.id && track?.id === o.id && (
                <div className="mt-2">
                  <p>{o.items.map((i: any) => `${i.quantity}x ${i.name}`).join(", ")} - <strong>{inr(o.total)}</strong></p>
                  <p className="text-xs text-stone-600">ETA ~{track.estimated_delivery_minutes} min - {track.eta_basis}</p>
                  <ol className="mt-2 space-y-1" aria-label="Order timeline">
                    {STEPS.map((s) => {
                      const ev = track.timeline.find((e: any) => e.status === s);
                      return <li key={s} className={ev ? "font-semibold text-green-800" : "text-stone-500"}>{ev ? "●" : "○"} {s.replaceAll("_", " ")} {ev && <span className="font-normal text-xs">- {new Date(ev.at).toLocaleTimeString()}</span>}</li>;
                    })}
                    {track.status === "CANCELLED" && <li className="font-semibold text-red-700">✕ CANCELLED - {new Date(track.timeline.at(-1).at).toLocaleTimeString()}</li>}
                  </ol>
                  {track.cancellable && <button className="btn-danger mt-2" onClick={() => cancel(o.id)}>Cancel order</button>}
                  {!track.cancellable && track.status !== "CANCELLED" && track.status !== "DELIVERED" && <p className="mt-1 text-xs text-stone-600">Too late to cancel (only while placed/accepted).</p>}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Browse({ onAdd }: { onAdd: (id: string, q: number) => void }) {
  const [q, setQ] = useState("");
  const [budget, setBudget] = useState("");
  const [spice, setSpice] = useState("");
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const search = useCallback(async () => {
    setLoading(true); setErr(null);
    const p = new URLSearchParams({ limit: "24" });
    if (q.trim()) p.set("q", q.trim());
    if (budget) p.set("budget", budget);
    if (spice) p.set("max_spice", spice);
    try { setData(await api(`/api/dishes?${p}`)); } catch (e: any) { setErr(e.message); } finally { setLoading(false); }
  }, [q, budget, spice]);
  useEffect(() => { search(); /* initial */ }, []); // eslint-disable-line
  return (
    <section className="card" aria-label="Browse dishes">
      <h2 className="text-lg font-bold">Browse dishes</h2>
      <form className="mt-2 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); search(); }}>
        <label className="sr-only" htmlFor="bq">Search dishes</label>
        <input id="bq" className="input min-w-40 flex-1" placeholder="e.g. paneer biryani" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="sr-only" htmlFor="bb">Max budget</label>
        <input id="bb" className="input w-28" type="number" min={1} placeholder="Budget Rs " value={budget} onChange={(e) => setBudget(e.target.value)} />
        <label className="sr-only" htmlFor="bs">Max spice</label>
        <select id="bs" className="input w-32" value={spice} onChange={(e) => setSpice(e.target.value)}>
          <option value="">Any spice</option>{[0, 1, 2, 3, 4, 5].map((s) => <option key={s} value={s}>Spice ≤ {s}</option>)}
        </select>
        <button className="btn-primary">Search</button>
      </form>
      {err && <p className="mt-2 rounded bg-red-50 p-2 text-sm text-red-800" role="alert">{err}</p>}
      {loading && <p className="mt-2 text-sm" role="status">Searching...</p>}
      {data && (
        <>
          <p className="mt-2 text-xs text-stone-600">{data.total} eligible dishes - filters applied: {data.applied_constraints.diet}, {data.applied_constraints.allergens.join(", ") || "no allergens"}, {data.applied_constraints.city ?? "any city"}{data.applied_constraints.budget_inr_including_fee ? `, ≤ ${inr(data.applied_constraints.budget_inr_including_fee)}` : ""}</p>
          {data.items.length === 0 ? <p className="mt-3 text-sm">No dishes match. Try fewer filters.</p> :
            <div className="mt-2 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{data.items.map((d: any) => <DishCard key={d.id} d={d} onAdd={onAdd} />)}</div>}
        </>
      )}
    </section>
  );
}

export function Profile({ profile, onSaved }: { profile: any; onSaved: (p: any) => void }) {
  const [v, setV] = useState<any>(profile);
  const [cities, setCities] = useState<string[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  useEffect(() => { api("/api/cities", { auth: false }).then((r) => setCities(r.cities)).catch(() => {}); }, []);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      const r = await api("/api/profile", { method: "PUT", body: { diet: v.diet, allergens: v.allergens, city: v.city, budget: v.budget } });
      onSaved(r.profile); setMsg({ ok: true, t: "Saved. Any open order quote is now invalid - request a new one at checkout." });
    } catch (x: any) { setMsg({ ok: false, t: x.message }); }
  }
  return (
    <section className="card max-w-xl" aria-label="Profile">
      <h2 className="mb-2 text-lg font-bold">Your profile</h2>
      <form onSubmit={save} className="grid gap-3">
        <ProfileFields v={v} set={(p: any) => setV((x: any) => ({ ...x, ...p }))} cities={cities} />
        <button className="btn-primary">Save profile</button>
        {msg && <p role={msg.ok ? "status" : "alert"} className={`rounded p-2 text-sm ${msg.ok ? "bg-green-50 text-green-900" : "bg-red-50 text-red-800"}`}>{msg.t}</p>}
      </form>
    </section>
  );
}
