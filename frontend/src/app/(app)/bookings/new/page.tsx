"use client";

import { AlertTriangle, ArrowLeft, BadgeCheck, Minus, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { GuestHint, useGuestLookup } from "@/components/guests/lookup";
import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { type Options, RATE_LABEL, addDays, toISO } from "@/lib/bookings";
import { useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

type RoomType = { room_category: number; code: string; name: string; short_name: string; sold_per_bed: boolean; max_occupancy: number; total: number; free: number; kept_for_govt: number; rate: number | null };
type Avail = { nights: number; rate_type: string; room_types: RoomType[] };
type Quote = {
  room_amount: string; discount_amount: string; extra_amount: string; meal_amount: string; tax_amount: string; total_amount: string;
  rate_type: "public" | "govt" | "free"; problems: Record<string, string>; approvals_needed: string[]; agreed_percent: number | null;
};

export default function NewBookingPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <NewBooking />
    </Suspense>
  );
}

function NewBooking() {
  const router = useRouter();
  // The room calendar opens this page with ?property=&check_in=&check_out=&room_category= filled in,
  // a guest's page with ?guest=&mobile=.
  const params = useSearchParams();
  const opts = useApi<Options>("/api/bookings/options/");
  const o = opts.data;
  const today = toISO(new Date());
  const qIn = params.get("check_in");
  const startIn = qIn && qIn >= today ? qIn : today;
  const qOut = params.get("check_out");
  const startOut = qOut && qOut > startIn ? qOut : addDays(startIn, 1);
  const [f, setF] = useState({
    property: params.get("property") ?? "", check_in: startIn, check_out: startOut, adults: 2, children: 0, guest_category: "", source: "",
    meal_plan: "", discount_type: "", discount_percent: "", account: "", govt_grade: "", requisition_ref: "", ota_ref: "", pay_at_desk: false,
    purpose: "", special_requests: "",
  });
  const [guest, setGuest] = useState({ full_name: params.get("guest") ?? "", mobile: params.get("mobile") ?? "", email: "", city: "", designation: "", id_proof_type: "", id_proof_no: "" });
  const [advance, setAdvance] = useState({ amount: "", mode: "", reference: "" });
  const [rooms, setRooms] = useState<Record<number, number>>(() => {
    const c = Number(params.get("room_category"));
    return c ? { [c]: 1 } : {};
  });
  const [priced, setPriced] = useState<{ key: string; quote: Quote | null }>({ key: "", quote: null });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Until the user picks, use sensible first choices from the lists.
  const property = f.property || String(o?.properties[0]?.id ?? "");
  const guestCategory = f.guest_category || String(o?.guest_categories.find((g) => g.code === "PUBLIC")?.id ?? "");
  const source = f.source || String(o?.sources.find((s) => s.code === "WALKIN")?.id ?? "");

  const cat = o?.guest_categories.find((g) => String(g.id) === guestCategory);
  const src = o?.sources.find((s) => String(s.id) === source);
  const isGovt = cat && cat.tariff_basis !== "public";
  const datesOk = !!f.check_in && f.check_out > f.check_in;
  const avail = useApi<Avail>(property && guestCategory && datesOk ? `/api/bookings/availability/?property=${property}&check_in=${f.check_in}&check_out=${f.check_out}&guest_category=${guestCategory}` : null);

  const roomList = Object.entries(rooms).filter(([, q]) => q > 0).map(([c, q]) => ({ room_category: Number(c), quantity: q }));
  const stay = {
    property: Number(property), check_in: f.check_in, check_out: f.check_out, rooms: roomList, adults: f.adults,
    children: f.children, guest_category: Number(guestCategory), meal_plan: Number(f.meal_plan) || null,
    discount_type: Number(f.discount_type) || null, discount_percent: f.discount_percent || "0",
    govt_grade: isGovt ? Number(f.govt_grade) || null : null, account: Number(f.account) || null, pay_at_desk: !!f.account && f.pay_at_desk,
  };
  const canPrice = !!stay.property && !!stay.guest_category && datesOk && stay.rooms.length > 0;
  const stayKey = canPrice ? JSON.stringify(stay) : "";
  const quote = stayKey && priced.key === stayKey ? priced.quote : null;

  // Price the stay whenever it changes (a short pause first, so typing does not flood the server).
  useEffect(() => {
    if (!stayKey) return;
    let alive = true;
    const t = setTimeout(() => {
      api<Quote>("/api/bookings/quote/", { method: "POST", body: stayKey })
        .then((q) => alive && setPriced({ key: stayKey, quote: q }))
        .catch(() => alive && setPriced({ key: stayKey, quote: null }));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [stayKey]);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const setG = (k: keyof typeof guest) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setGuest({ ...guest, [k]: e.target.value });
  const bump = (id: number, by: number, max: number) => setRooms((r) => ({ ...r, [id]: Math.max(0, Math.min(max, (r[id] ?? 0) + by)) }));

  async function save() {
    setSaving(true);
    setError(null);
    const body = {
      ...stay, source: Number(source), requisition_ref: f.requisition_ref,
      ota_ref: f.ota_ref, purpose: f.purpose, special_requests: f.special_requests,
      guest: { ...guest, id_proof_type: Number(guest.id_proof_type) || null },
      advance: Number(advance.amount) > 0 ? { amount: advance.amount, mode: Number(advance.mode), reference: advance.reference } : null,
    };
    try {
      const r = await api<{ id: number }>("/api/bookings/", { method: "POST", body: JSON.stringify(body) });
      router.push(`/bookings/${r.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setSaving(false);
    }
  }

  const known = useGuestLookup(guest.mobile);
  const waits = [...(quote?.approvals_needed ?? []), ...(known?.blocked && !known.may_allow ? ["The guest is on the block list."] : [])];
  const problems = quote ? Object.values(quote.problems) : [];
  const ready = !!quote && !problems.length && guest.full_name && guest.mobile && source && (!(Number(advance.amount) > 0) || advance.mode);

  return (
    <div>
      <Link href="/bookings" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Bookings
      </Link>
      <PageTitle title="New booking" subtitle="Choose the dates and rooms, then fill in the guest. The price and any approval needed show on the right." />
      <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
        <div className="space-y-5">
          <Card>
            <CardHeader title="1. Stay" />
            <CardBody className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="Guest house" className="sm:col-span-2">
                <Select className="w-full" value={property} onChange={(e) => { setRooms({}); set("property")(e); }}>
                  {o?.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
              </Field>
              <Field label="Check-in"><Input type="date" min={today} value={f.check_in} onChange={(e) => setF({ ...f, check_in: e.target.value, check_out: e.target.value >= f.check_out ? addDays(e.target.value, 1) : f.check_out })} /></Field>
              <Field label="Check-out"><Input type="date" min={addDays(f.check_in, 1)} value={f.check_out} onChange={set("check_out")} /></Field>
              <Field label="Guest category" className="sm:col-span-2">
                <Select className="w-full" value={guestCategory} onChange={set("guest_category")}>
                  {o?.guest_categories.map((g) => <option key={g.id} value={g.id}>{g.name} ({RATE_LABEL[g.tariff_basis as keyof typeof RATE_LABEL]})</option>)}
                </Select>
              </Field>
              <Field label="Adults"><Input type="number" min={1} value={f.adults} onChange={(e) => setF({ ...f, adults: Math.max(1, Number(e.target.value)) })} /></Field>
              <Field label="Children"><Input type="number" min={0} value={f.children} onChange={(e) => setF({ ...f, children: Math.max(0, Number(e.target.value)) })} /></Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="2. Rooms" subtitle={avail.data ? `Free on every night of the ${avail.data.nights}-night stay. Rate per night for this guest category.` : "Pick dates first."} />
            <CardBody>
              {avail.error && <p className="text-sm text-bad">{avail.error}</p>}
              <div className="grid gap-3 sm:grid-cols-2">
                {avail.data?.room_types.map((t) => {
                  const n = rooms[t.room_category] ?? 0;
                  return (
                    <div key={t.room_category} className="flex items-center justify-between gap-3 rounded-xl border border-line p-3">
                      <div>
                        <p className="font-semibold text-ink">{t.name}</p>
                        <p className="text-xs text-mute">
                          {t.free} of {t.total} {t.sold_per_bed ? "beds" : "rooms"} free · {t.rate != null ? `${inr(Number(t.rate))}/night` : "no rate set"}
                          {!t.sold_per_bed && ` · up to ${t.max_occupancy}`}
                        </p>
                        {t.kept_for_govt > 0 && <p className="text-xs font-medium text-[#7c3aed]">{t.kept_for_govt} more kept for govt bookings (govt quota)</p>}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Button size="icon" variant="outline" aria-label="Fewer" disabled={!n} onClick={() => bump(t.room_category, -1, t.free)}><Minus className="h-4 w-4" /></Button>
                        <span className="tabular w-6 text-center font-semibold">{n}</span>
                        <Button size="icon" variant="outline" aria-label="More" disabled={n >= t.free || t.rate == null} onClick={() => bump(t.room_category, 1, t.free)}><Plus className="h-4 w-4" /></Button>
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="mt-4 grid gap-4 sm:grid-cols-3">
                <Field label="Meals">
                  <Select className="w-full" value={f.meal_plan} onChange={set("meal_plan")}>
                    <option value="">Room only</option>
                    {o?.meal_plans.filter((m) => Number(m.price_per_person) > 0).map((m) => <option key={m.id} value={m.id}>{m.name} ({inr(Number(m.price_per_person))}/person/night)</option>)}
                  </Select>
                </Field>
                <Field label="Discount">
                  <Select className="w-full" value={f.discount_type} onChange={(e) => {
                    const d = o?.discount_types.find((x) => String(x.id) === e.target.value);
                    setF({ ...f, discount_type: e.target.value, discount_percent: d ? String(Number(d.value) || "") : "" });
                  }}>
                    <option value="">None</option>
                    {o?.discount_types.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </Select>
                </Field>
                <Field label="Discount %" hint={o ? `You may give up to ${Number(o.my_limits.discount_percent)}% yourself` : undefined}>
                  <Input type="number" min={0} max={100} disabled={!f.discount_type} value={f.discount_percent} onChange={set("discount_percent")} />
                </Field>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="3. Guest" subtitle="A returning guest is found again by name and mobile number." />
            <CardBody className="grid gap-4 sm:grid-cols-2">
              <Field label="Full name"><Input value={guest.full_name} onChange={setG("full_name")} placeholder="Name as on ID" /></Field>
              <Field label="Mobile"><Input inputMode="tel" value={guest.mobile} onChange={setG("mobile")} placeholder="98765 43210" /></Field>
              <GuestHint found={known} name={guest.full_name} onUse={(g) => setGuest({ ...guest, full_name: g.full_name, email: g.email || guest.email, city: g.city || guest.city, designation: g.designation || guest.designation })} />
              <Field label="Email"><Input type="email" value={guest.email} onChange={setG("email")} /></Field>
              <Field label="City"><Input value={guest.city} onChange={setG("city")} /></Field>
              <Field label="ID proof" hint={cat?.needs_id ? "Needed at check-in; can be added then." : undefined}>
                <Select className="w-full" value={guest.id_proof_type} onChange={setG("id_proof_type")}>
                  <option value="">–</option>
                  {o?.id_proof_types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </Select>
              </Field>
              <Field label="ID number"><Input value={guest.id_proof_no} onChange={setG("id_proof_no")} /></Field>
              {isGovt && <Field label="Designation"><Input value={guest.designation} onChange={setG("designation")} placeholder="e.g. Deputy Secretary" /></Field>}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="4. Channel and billing" />
            <CardBody className="grid gap-4 sm:grid-cols-2">
              <Field label="Booked through">
                <Select className="w-full" value={source} onChange={set("source")}>
                  {o?.sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </Select>
              </Field>
              {src?.channel_type === "ota" && <Field label="OTA booking reference"><Input value={f.ota_ref} onChange={set("ota_ref")} /></Field>}
              <Field label="Bill to department or company" hint="Leave empty if the guest pays.">
                <Select className="w-full" value={f.account} onChange={set("account")}>
                  <option value="">Guest pays</option>
                  {o?.accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </Select>
              </Field>
              {f.account && (
                <Field label="Payment">
                  <Select className="w-full" value={f.pay_at_desk ? "desk" : "credit"} onChange={(e) => setF({ ...f, pay_at_desk: e.target.value === "desk" })}>
                    <option value="credit">Bill to the account, pay later</option>
                    <option value="desk">Pay at the guest house</option>
                  </Select>
                </Field>
              )}
              {isGovt && (
                <>
                  <Field label="Govt grade" hint="Limits room type, nights and rooms.">
                    <Select className="w-full" value={f.govt_grade} onChange={set("govt_grade")}>
                      <option value="">From the account, or none</option>
                      {o?.govt_grades.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
                    </Select>
                  </Field>
                  <Field label={cat?.needs_requisition ? "Requisition / letter no. (required)" : "Requisition / letter no."}>
                    <Input value={f.requisition_ref} onChange={set("requisition_ref")} />
                  </Field>
                </>
              )}
              <Field label="Purpose of visit"><Input value={f.purpose} onChange={set("purpose")} /></Field>
              <Field label="Special requests" className="sm:col-span-2"><Textarea value={f.special_requests} onChange={set("special_requests")} /></Field>
              <Field label="Advance received (₹)"><Input type="number" min={0} value={advance.amount} onChange={(e) => setAdvance({ ...advance, amount: e.target.value })} /></Field>
              {Number(advance.amount) > 0 && (
                <>
                  <Field label="Paid by" hint={advance.mode ? undefined : "Needed when an advance is taken."}>
                    <Select className="w-full" value={advance.mode} onChange={(e) => setAdvance({ ...advance, mode: e.target.value })}>
                      <option value="">Choose</option>
                      {o?.payment_modes.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                    </Select>
                  </Field>
                  <Field label="Reference"><Input value={advance.reference} onChange={(e) => setAdvance({ ...advance, reference: e.target.value })} placeholder="UPI / card ref." /></Field>
                </>
              )}
            </CardBody>
          </Card>
        </div>

        <div className="lg:sticky lg:top-6 lg:self-start">
          <Card>
            <CardHeader title="Price" subtitle={quote ? RATE_LABEL[quote.rate_type] : "Add a room to see the price."} />
            <CardBody className="space-y-2 text-sm">
              {quote && (
                <>
                  <Row label="Rooms" value={quote.room_amount} />
                  {Number(quote.discount_amount) > 0 && <Row label={quote.agreed_percent ? `Agreed discount ${Number(quote.agreed_percent)}%` : "Discount"} value={`-${quote.discount_amount}`} />}
                  {Number(quote.extra_amount) > 0 && <Row label="Extra adults" value={quote.extra_amount} />}
                  {Number(quote.meal_amount) > 0 && <Row label="Meals" value={quote.meal_amount} />}
                  <Row label="GST" value={quote.tax_amount} />
                  <div className="flex justify-between border-t border-line pt-2 text-base font-bold text-ink">
                    <span>Total</span><span className="tabular">{inr(Number(quote.total_amount))}</span>
                  </div>
                  {problems.map((p) => (
                    <p key={p} className="flex gap-2 rounded-xl bg-red-50 px-3 py-2 text-red-700"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{p}</p>
                  ))}
                  {waits.length > 0 ? (
                    <div className="rounded-xl bg-amber-50 px-3 py-2 text-amber-800">
                      <p className="font-semibold">Will wait for approval</p>
                      <ul className="mt-1 list-disc pl-4 text-xs">{waits.map((a) => <li key={a}>{a}</li>)}</ul>
                      <p className="mt-1 text-xs">The rooms are held meanwhile.</p>
                    </div>
                  ) : !problems.length && (
                    <p className="flex items-center gap-2 text-ok"><BadgeCheck className="h-4 w-4" /> Confirmed straight away</p>
                  )}
                </>
              )}
              <div className="pt-2"><ErrorNote error={error} /></div>
              <Button className="w-full" size="lg" disabled={!ready || saving} onClick={save}>
                {saving ? "Saving…" : waits.length ? "Send for approval" : "Confirm booking"}
              </Button>
              {o && !o.my_limits.govt_rate_eligible && isGovt && <Badge tone="amber">You are not govt-rate eligible</Badge>}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between text-mute">
      <span>{label}</span><span className="tabular text-ink">{value.startsWith("-") ? `-${inr(Number(value.slice(1)))}` : inr(Number(value))}</span>
    </div>
  );
}
