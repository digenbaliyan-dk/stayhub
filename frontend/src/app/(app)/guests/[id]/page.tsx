"use client";

import { ArrowLeft, Ban, CalendarPlus, Pencil, ShieldCheck, Star } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { BlockGuest, EditGuest, UnblockGuest } from "@/components/guests/dialogs";
import { IdPhotos } from "@/components/guests/photos";
import { GuestTags } from "@/components/guests/tags";
import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { STATUS_TONE, fmtDate, fmtDateTime } from "@/lib/bookings";
import type { GuestDetail } from "@/lib/guests";
import { send, useApi } from "@/lib/useApi";
import { inr } from "@/lib/utils";

export default function GuestPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const guest = useApi<GuestDetail>(`/api/guests/${id}/`);
  const [dialog, setDialog] = useState<null | "edit" | "block" | "unblock">(null);
  const [error, setError] = useState<string | null>(null);
  const g = guest.data;
  if (!g) return <p className={guest.error ? "text-sm text-bad" : "text-sm text-mute"}>{guest.error ?? "Loading…"}</p>;
  const can = (a: GuestDetail["actions"][number]) => g.actions.includes(a);
  const close = () => setDialog(null);
  const done = () => { setDialog(null); guest.reload(); };

  return (
    <div>
      <Link href="/guests" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Guests
      </Link>
      <PageTitle title={g.full_name} subtitle={[g.mobile, g.designation, g.city].filter(Boolean).join(" · ")}>
        <div className="flex flex-wrap items-center gap-2">
          <GuestTags g={g} />
          {can("vip") && (g.is_vip || !g.vip_by_spend) && <Button variant="outline" onClick={async () => { const e = await send(`/api/guests/${g.id}/vip/`, "POST", { vip: !g.is_vip }); setError(e); if (!e) guest.reload(); }}><Star className="h-4 w-4" /> {g.is_vip ? "Remove VIP mark" : "Mark as VIP"}</Button>}
          {can("block") && <Button variant="outline" onClick={() => setDialog("block")}><Ban className="h-4 w-4" /> Block</Button>}
          {can("unblock") && <Button variant="outline" onClick={() => setDialog("unblock")}><ShieldCheck className="h-4 w-4" /> Unblock</Button>}
          {can("book") && <Button onClick={() => router.push(`/bookings/new?${new URLSearchParams({ guest: g.full_name, mobile: g.mobile })}`)}><CalendarPlus className="h-4 w-4" /> New booking</Button>}
        </div>
      </PageTitle>

      {error && <div className="mb-4"><ErrorNote error={error} /></div>}
      {g.block && (
        <div className="mb-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <b>Blocked: {g.block.reason}.</b> {g.block.note}
          <span className="block text-xs">{g.block.other_name && `The block is on ${g.block.other_name}, who has the same mobile number. `}{g.block.by && `By ${g.block.by}`}{g.block.at && `, ${fmtDateTime(g.block.at)}`}. New bookings wait for head office.</span>
        </div>
      )}

      <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Tile label="Stays" value={String(g.stays)} />
        <Tile label="Nights" value={String(g.nights)} />
        <Tile label="Spend" value={inr(Number(g.spend))} sub={g.vip_by_spend ? "VIP by spend" : undefined} />
        <Tile label="Last stay" value={g.last_stay ? fmtDate(g.last_stay) : "Not yet"} />
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="self-start overflow-hidden lg:col-span-2">
          <CardHeader title="Bookings" subtitle={g.bookings_count > g.bookings.length ? `The latest ${g.bookings.length} of ${g.bookings_count}` : "At the guest houses you can see"} />
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute">
                  <th className="px-5 py-2.5 font-semibold">Check-in</th>
                  <th className="px-3 py-2.5 font-semibold">Guest house</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Nights</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Rooms</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Amount</th>
                  <th className="px-5 py-2.5 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody>
                {g.bookings.map((b) => (
                  <tr key={b.id} className="group cursor-pointer border-b border-line last:border-0 hover:bg-bg/50" onClick={() => router.push(`/bookings/${b.id}`)}>
                    <td className="whitespace-nowrap px-5 py-3"><Link href={`/bookings/${b.id}`} className="font-semibold text-ink group-hover:text-acc">{fmtDate(b.check_in)}</Link><span className="block text-xs text-mute">{b.booking_no}</span></td>
                    <td className="px-3 py-3 text-mute">{b.property_name}<span className="block text-xs">{b.source_name}</span></td>
                    <td className="tabular px-3 py-3 text-right">{b.nights}</td>
                    <td className="tabular px-3 py-3 text-right">{b.rooms_count}</td>
                    <td className="tabular px-3 py-3 text-right font-semibold">{inr(Number(b.total_amount))}{b.account_name && <span className="block text-xs font-normal text-mute">{b.pay_at_desk ? "paid there" : "billed to office"}</span>}</td>
                    <td className="px-5 py-3"><Badge tone={STATUS_TONE[b.status]}>{b.status_name}</Badge></td>
                  </tr>
                ))}
                {!g.bookings.length && <tr><td colSpan={6} className="px-5 py-8 text-center text-mute">No bookings to show.</td></tr>}
              </tbody>
            </table>
          </div>
        </Card>

        <div className="space-y-5">
          <Note key={g.staff_note} g={g} canEdit={can("edit")} onDone={guest.reload} />
          <Card>
            <CardHeader title="Details" action={can("edit") && <Button size="sm" variant="outline" onClick={() => setDialog("edit")}><Pencil className="h-3.5 w-3.5" /> Change</Button>} />
            <CardBody className="space-y-1.5 text-sm">
              <Line k="Email" v={g.email} />
              <Line k="Address" v={g.address} />
              <Line k="Nationality" v={g.nationality_name} />
              <Line k="ID proof" v={g.id_proof_no ? `${g.id_proof_type_name} ${g.id_proof_no}`.trim() : ""} />
              {g.same_number.length > 0 && (
                <p className="pt-1 text-mute">Same mobile number: {g.same_number.map((x, i) => <span key={x.id}>{i > 0 && ", "}<Link className="font-semibold text-acc" href={`/guests/${x.id}`}>{x.full_name}</Link></span>)}</p>
              )}
            </CardBody>
          </Card>
          {can("edit") && <IdPhotos g={g} onDone={guest.reload} />}
          {g.log.length > 0 && (
            <Card>
              <CardHeader title="History" />
              <CardBody className="space-y-2.5 text-sm">
                {g.log.map((x) => (
                  <p key={x.id}><span className="font-semibold text-ink">{x.action}</span>{x.text && `: ${x.text}`}<span className="block text-xs text-mute">{x.by || "StayHub"}, {fmtDateTime(x.at)}</span></p>
                ))}
              </CardBody>
            </Card>
          )}
        </div>
      </div>

      {dialog === "edit" && <EditGuest g={g} onClose={close} onDone={done} />}
      {dialog === "block" && <BlockGuest g={g} onClose={close} onDone={done} />}
      {dialog === "unblock" && <UnblockGuest g={g} onClose={close} onDone={done} />}
    </div>
  );
}

function Note({ g, canEdit, onDone }: { g: GuestDetail; canEdit: boolean; onDone: () => void }) {
  const [text, setText] = useState(g.staff_note);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const err = await send(`/api/guests/${g.id}/`, "PATCH", { staff_note: text });
    setError(err);
    if (!err) onDone();
  }
  return (
    <Card>
      <CardHeader title="Note for staff" subtitle="The desk sees it at the next booking and at check-in." />
      <CardBody className="space-y-3">
        <Textarea aria-label="Note for staff" disabled={!canEdit} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. prefers the ground floor, vegetarian" />
        {text.trim() !== g.staff_note && <Button size="sm" onClick={save}>Save note</Button>}
        <ErrorNote error={error} />
      </CardBody>
    </Card>
  );
}

function Line({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between gap-4"><span className="text-mute">{k}</span><span className="whitespace-pre-line text-right text-ink">{v || "–"}</span></div>;
}

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <Card className="p-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-mute">{label}</p>
      <p className="tabular mt-1 text-xl font-bold text-ink">{value}</p>
      {sub && <p className="text-xs text-mute">{sub}</p>}
    </Card>
  );
}
