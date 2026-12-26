"use client";

import { AlertTriangle, ArrowLeft, BadgeCheck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { PageTitle } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { type Options, RATE_LABEL, addDays, toISO } from "@/lib/bookings";
import { type Request, membersFrom, membersText } from "@/lib/corporate";
import { useApi } from "@/lib/useApi";
import { cn, inr } from "@/lib/utils";

type RoomType = { room_category: number; name: string; sold_per_bed: boolean; total: number; free: number; kept_for_govt: number; rate: number | null };
type Quote = {
  room_amount: string; discount_amount: string; extra_amount: string; meal_amount: string; tax_amount: string; total_amount: string;
  rate_type: keyof typeof RATE_LABEL; problems: Record<string, string>; approvals_needed: string[]; agreed_percent: number | null;
  credit: { limit: number | string; owed: number | string; booked: number | string; after: number | string; over: boolean } | null;
};
type Mode = "booking" | "request" | "edit" | "allot";

const PURPOSES = ["Official tour", "Training or meeting", "Conference", "LTC", "Tour group"];
const TEXT: Record<Mode, { title: string; sub: string; button: string }> = {
  booking: { title: "Official or group booking", sub: "Rooms for a department, company or travel agent, booked straight away.", button: "Confirm booking" },
  request: { title: "Enter a room request", sub: "Copy the details from the letter. No room is held until someone allots it.", button: "Save the request" },
  edit: { title: "Change the room request", sub: "Until it is answered, everything can be corrected.", button: "Save changes" },
  allot: { title: "Allot rooms", sub: "Check the rooms. You can choose another guest house, other dates or other rooms than the letter asks for.", button: "Allot rooms" },
};

export default function OfficialPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Loader />
    </Suspense>
  );
}

/** Opens as: ?account= a new booking, ?mode=request a new letter, ?request=ID allot rooms for it, &edit=1 change it. */
function Loader() {
  const params = useSearchParams();
  const id = params.get("request");
  const opts = useApi<Options>("/api/bookings/options/");
  const req = useApi<Request>(id ? `/api/corporate/requisitions/${id}/` : null);
  const mode: Mode = id ? (params.get("edit") ? "edit" : "allot") : params.get("mode") === "request" ? "request" : "booking";
  const error = opts.error ?? req.error;
  if (error) return <p className="text-sm text-bad">{error}</p>;
  if (!opts.data || (id && !req.data)) return <p className="text-sm text-mute">Loading…</p>;
  if (req.data && !req.data.actions.includes(mode === "edit" ? "edit" : "allot"))
    return <p className="text-sm text-mute">{req.data.waiting ? "Your role cannot do this." : `This request is already answered (${req.data.status_name.toLowerCase()}).`} <Link className="font-semibold text-acc" href="/corporate">Back to Corporate & govt</Link></p>;
  return <OfficialForm key={`${mode}-${id}`} mode={mode} o={opts.data} r={req.data ?? null} account={params.get("account") ?? ""} />;
}

function OfficialForm({ mode, o, r, account }: { mode: Mode; o: Options; r: Request | null; account: string }) {
  const router = useRouter();
  const today = toISO(new Date());
  const letter = mode === "request" || mode === "edit";
  const allot = mode === "allot";
  const [f, setF] = useState({
    account: String(r?.account ?? account), property: String(r?.property ?? o.properties[0]?.id ?? ""),
    check_in: r?.check_in ?? addDays(today, 1), check_out: r?.check_out ?? addDays(today, 3), guest_category: String(r?.guest_category ?? ""),
    meal_plan: String(r?.meal_plan ?? ""), adults: String(r?.adults ?? ""), leader_name: r?.leader_name ?? "", leader_mobile: r?.leader_mobile ?? "",
    leader_designation: r?.leader_designation ?? "", names: membersText(r?.members ?? []), purpose: r?.purpose ?? "", letter_no: r?.letter_no ?? "",
    letter_date: r?.letter_date ?? "", received_on: r?.received_on ?? today, pay_at_desk: r?.pay_at_desk ?? false, note: r?.note ?? "",
  });
  const [rooms, setRooms] = useState<Record<number, number>>(Object.fromEntries((r?.rooms ?? []).map((x) => [x.room_category, x.quantity])));
  const [priced, setPriced] = useState<{ key: string; quote: Quote | null; error: string | null }>({ key: "", quote: null, error: null });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const acc = o.accounts.find((a) => String(a.id) === f.account);
  // A department's officers are on duty unless someone picks another category; companies pay the public rate.
  const category = f.guest_category || String(o.guest_categories.find((g) => g.code === (acc?.type_code === "GOVT" ? "GOVT_DUTY" : "PUBLIC"))?.id ?? "");
  const cat = o.guest_categories.find((g) => String(g.id) === category);
  const members = membersFrom(f.names);
  const adults = Math.max(Number(f.adults) || 0, members.length + 1);
  const datesOk = !!f.check_in && f.check_out > f.check_in;
  const avail = useApi<{ nights: number; room_types: RoomType[] }>(
    f.property && category && datesOk ? `/api/bookings/availability/?property=${f.property}&check_in=${f.check_in}&check_out=${f.check_out}&guest_category=${category}` : null);
  const types = avail.data?.room_types ?? [];
  const list = types.filter((t) => rooms[t.room_category] > 0).map((t) => ({ room_category: t.room_category, quantity: rooms[t.room_category] }));
  const missing = r && avail.data ? r.rooms.filter((x) => rooms[x.room_category] > 0 && !types.some((t) => t.room_category === x.room_category)) : [];
  const stay = {
    account: Number(f.account), property: Number(f.property), check_in: f.check_in, check_out: f.check_out, guest_category: Number(category),
    meal_plan: Number(f.meal_plan) || null, adults, members, pay_at_desk: f.pay_at_desk, rooms: list,
  };
  const key = f.account && datesOk && list.length ? JSON.stringify(stay) : "";
  const now = key && priced.key === key ? priced : null;
  const quote = now?.quote ?? null;

  useEffect(() => {
    if (!key) return;
    let alive = true;
    const t = setTimeout(() => {
      api<Quote>("/api/bookings/quote/", { method: "POST", body: key })
        .then((q) => alive && setPriced({ key, quote: q, error: null }))
        .catch((e) => alive && setPriced({ key, quote: null, error: e instanceof Error ? e.message : String(e) }));
    }, 250);
    return () => { alive = false; clearTimeout(t); };
  }, [key]);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const problems = quote ? Object.values(quote.problems) : [];
  const ready = !!f.account && !!list.length && f.leader_name.trim().length > 2 && !!f.leader_mobile &&
    (letter ? !!f.letter_no.trim() && !!f.letter_date : !!quote && !problems.length && !(cat?.needs_requisition && !f.letter_no.trim()));

  async function save() {
    setSaving(true);
    setError(null);
    const send = <T,>(path: string, body: unknown, method = "POST") => api<T>(path, { method, body: JSON.stringify(body) });
    try {
      if (letter) {
        const body = { ...stay, letter_no: f.letter_no.trim(), letter_date: f.letter_date, received_on: f.received_on, purpose: f.purpose, note: f.note, leader_name: f.leader_name.trim(), leader_mobile: f.leader_mobile, leader_designation: f.leader_designation };
        await (r ? send(`/api/corporate/requisitions/${r.id}/`, body, "PATCH") : send("/api/corporate/requisitions/", body));
        router.push("/corporate?tab=requests");
        return;
      }
      const b = allot
        ? await send<{ id: number }>(`/api/corporate/requisitions/${r!.id}/allot/`, { property: stay.property, check_in: stay.check_in, check_out: stay.check_out, rooms: list })
        : await send<{ id: number }>("/api/bookings/", {
            ...stay, source: o.sources.find((x) => x.channel_type === "govt")?.id, requisition_ref: f.letter_no.trim(), purpose: f.purpose, special_requests: f.note,
            guest: { full_name: f.leader_name.trim(), mobile: f.leader_mobile, designation: f.leader_designation },
          });
      router.push(`/bookings/${b.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setSaving(false);
    }
  }

  return (
    <div>
      <Link href="/corporate" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Corporate & govt
      </Link>
      <PageTitle title={TEXT[mode].title} subtitle={r ? `${r.req_no}, ${r.account_name}, letter ${r.letter_no}. ${TEXT[mode].sub}` : TEXT[mode].sub} />
      <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
        <div className="min-w-0 space-y-5">
          <Card>
            <CardHeader title={letter ? "1. Letter" : "1. Account"} />
            <CardBody className="grid gap-4 sm:grid-cols-3">
              <Field label="Department or company" className="sm:col-span-3">
                <Select className="w-full" disabled={allot} value={f.account} onChange={set("account")}>
                  <option value="">Choose</option>
                  {o.accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </Select>
              </Field>
              <Field label={letter || cat?.needs_requisition ? "Letter / order no. (required)" : "Letter / order no."}><Input disabled={allot} value={f.letter_no} onChange={set("letter_no")} /></Field>
              {letter && <Field label="Date of the letter"><Input type="date" max={today} value={f.letter_date} onChange={set("letter_date")} /></Field>}
              {letter && <Field label="Received on"><Input type="date" max={today} value={f.received_on} onChange={set("received_on")} /></Field>}
              <Field label="Purpose" className={letter ? "sm:col-span-3" : "sm:col-span-2"}>
                <Input disabled={allot} list="purposes" value={f.purpose} onChange={set("purpose")} placeholder="Choose or type" />
                <datalist id="purposes">{PURPOSES.map((x) => <option key={x} value={x} />)}</datalist>
              </Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="2. Stay and rooms" />
            <CardBody>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <Field label="Guest house" className="sm:col-span-2">
                  <Select className="w-full" value={f.property} onChange={set("property")}>
                    {!o.properties.some((p) => String(p.id) === f.property) && <option value={f.property}>{r?.property_name ?? "Choose"}</option>}
                    {o.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </Select>
                </Field>
                <Field label="Check-in"><Input type="date" min={letter ? undefined : today} value={f.check_in} onChange={(e) => setF({ ...f, check_in: e.target.value, check_out: e.target.value >= f.check_out ? addDays(e.target.value || today, 1) : f.check_out })} /></Field>
                <Field label="Check-out"><Input type="date" min={addDays(f.check_in || today, 1)} value={f.check_out} onChange={set("check_out")} /></Field>
                <Field label="Guest category" className="sm:col-span-2">
                  <Select className="w-full" disabled={allot} value={category} onChange={set("guest_category")}>
                    {o.guest_categories.map((g) => <option key={g.id} value={g.id}>{g.name} ({RATE_LABEL[g.tariff_basis as keyof typeof RATE_LABEL]})</option>)}
                  </Select>
                </Field>
                <Field label="Meals" className="sm:col-span-2">
                  <Select className="w-full" disabled={allot} value={f.meal_plan} onChange={set("meal_plan")}>
                    <option value="">Room only</option>
                    {o.meal_plans.filter((m) => Number(m.price_per_person) > 0).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </Select>
                </Field>
              </div>
              {avail.error && <p className="mt-4 text-sm text-bad">{avail.error}</p>}
              {missing.length > 0 && <p className="mt-4 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">The letter asks for {missing.map((x) => `${x.quantity} × ${x.name}`).join(", ")}, which this guest house does not have.</p>}
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute">
                      <th className="py-2 font-semibold">Room type</th><th className="px-2 py-2 text-right font-semibold">Free</th><th className="px-2 py-2 text-right font-semibold">Rate / night</th><th className="py-2 text-right font-semibold">Number</th>
                    </tr>
                  </thead>
                  <tbody>
                    {types.map((t) => {
                      const n = rooms[t.room_category] || 0;
                      return (
                        <tr key={t.room_category} className="border-b border-line last:border-0">
                          <td className="py-2 text-ink">{t.name}{t.sold_per_bed && <span className="text-mute"> (beds)</span>}{t.kept_for_govt > 0 && <span className="block text-xs text-mute">{t.kept_for_govt} more kept for govt</span>}</td>
                          <td className={cn("tabular px-2 py-2 text-right", n > t.free ? "font-semibold text-bad" : "text-mute")}>{t.free} of {t.total}</td>
                          <td className="tabular px-2 py-2 text-right">{t.rate == null ? "not set" : inr(Number(t.rate))}</td>
                          <td className="py-2 text-right"><Input type="number" min={0} max={letter ? undefined : t.free} className="ml-auto w-20 text-right" aria-label={`${t.name}: number`} value={n || ""} placeholder="0" onChange={(e) => setRooms({ ...rooms, [t.room_category]: Math.max(0, Math.floor(Number(e.target.value) || 0)) })} /></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="3. People" subtitle="The leader checks in for the group." />
            <CardBody className="grid gap-4 sm:grid-cols-3">
              <Field label="Leader's name"><Input disabled={allot} value={f.leader_name} onChange={set("leader_name")} /></Field>
              <Field label="Mobile"><Input disabled={allot} inputMode="tel" value={f.leader_mobile} onChange={set("leader_mobile")} /></Field>
              <Field label="Designation"><Input disabled={allot} value={f.leader_designation} onChange={set("leader_designation")} /></Field>
              <Field label="Others, one per line" hint="Name, then a comma and the designation if there is one." className="sm:col-span-2"><Textarea disabled={allot} value={f.names} onChange={set("names")} placeholder={"Renu Joshi, Range Officer\nPrakash Arya"} /></Field>
              <Field label="People in all" hint={members.length ? `${members.length + 1} named` : undefined}><Input disabled={allot} type="number" min={members.length + 1} value={f.adults} placeholder={String(members.length + 1)} onChange={set("adults")} /></Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="4. Payment" />
            <CardBody className="grid gap-4 sm:grid-cols-2">
              <Field label="Who pays">
                <Select className="w-full" disabled={allot} value={f.pay_at_desk ? "desk" : "credit"} onChange={(e) => setF({ ...f, pay_at_desk: e.target.value === "desk" })}>
                  <option value="credit">Bill to the account, pay later</option>
                  <option value="desk">Pay at the guest house</option>
                </Select>
              </Field>
              <Field label={letter || allot ? "Note" : "Special requests"}><Input disabled={allot} maxLength={250} value={f.note} onChange={set("note")} /></Field>
            </CardBody>
          </Card>
        </div>

        <div className="lg:sticky lg:top-20 lg:self-start">
          <Card>
            <CardHeader title={letter ? "Estimate" : "Price"} subtitle={quote ? RATE_LABEL[quote.rate_type] : !f.account ? "Choose the account first." : "Enter the rooms to see the price."} />
            <CardBody className="space-y-2 text-sm">
              {quote && (
                <>
                  <Row k={`Rooms, ${avail.data?.nights ?? ""} night${avail.data?.nights === 1 ? "" : "s"}`} v={Number(quote.room_amount)} />
                  {Number(quote.discount_amount) > 0 && <Row k={`Agreed discount ${Number(quote.agreed_percent)}%`} v={-Number(quote.discount_amount)} />}
                  {Number(quote.extra_amount) > 0 && <Row k="Extra adults" v={Number(quote.extra_amount)} />}
                  {Number(quote.meal_amount) > 0 && <Row k="Meals" v={Number(quote.meal_amount)} />}
                  <Row k="GST" v={Number(quote.tax_amount)} />
                  <div className="flex justify-between border-t border-line pt-2 text-base font-bold text-ink"><span>Total</span><span className="tabular">{inr(Number(quote.total_amount))}</span></div>
                  {quote.credit && (
                    <div className="rounded-xl bg-bg px-3 py-2">
                      <Row k="Unpaid bills" v={Number(quote.credit.owed)} />
                      <Row k="Booked, not billed" v={Number(quote.credit.booked)} />
                      <div className={cn("flex justify-between font-semibold", quote.credit.over ? "text-bad" : "text-ink")}><span>With this booking</span><span className="tabular">{inr(Number(quote.credit.after))}</span></div>
                      <p className="text-xs text-mute">{Number(quote.credit.limit) ? `Credit limit ${inr(Number(quote.credit.limit))}` : "No credit limit set"}</p>
                    </div>
                  )}
                  {problems.map((x) => <p key={x} className="flex gap-2 rounded-xl bg-red-50 px-3 py-2 text-red-700"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{x}</p>)}
                  {!letter && quote.approvals_needed.length > 0 && (
                    <div className="rounded-xl bg-amber-50 px-3 py-2 text-amber-800">
                      <p className="font-semibold">Will wait for approval</p>
                      <ul className="mt-1 list-disc pl-4 text-xs">{quote.approvals_needed.map((x) => <li key={x}>{x}</li>)}</ul>
                      <p className="mt-1 text-xs">The rooms are held meanwhile.</p>
                    </div>
                  )}
                  {!letter && !problems.length && !quote.approvals_needed.length && <p className="flex items-center gap-2 text-ok"><BadgeCheck className="h-4 w-4" /> Confirmed straight away</p>}
                </>
              )}
              <div className="pt-2"><ErrorNote error={error ?? now?.error ?? null} /></div>
              <Button className="w-full" size="lg" disabled={!ready || saving} onClick={save}>{saving ? "Saving…" : !letter && quote?.approvals_needed.length ? "Send for approval" : TEXT[mode].button}</Button>
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Row({ k, v }: { k: string; v: number }) {
  return <div className="flex justify-between text-mute"><span>{k}</span><span className="tabular text-ink">{v < 0 ? `-${inr(-v)}` : inr(v)}</span></div>;
}
