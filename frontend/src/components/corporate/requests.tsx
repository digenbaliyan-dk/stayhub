"use client";

import { Check, FileText, MailPlus, Pencil, Search, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { type Note, Notice } from "@/components/tabs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { type Page, api, openPdf } from "@/lib/api";
import { STATUS_TONE, fmtDate } from "@/lib/bookings";
import type { Request } from "@/lib/corporate";
import { useApi } from "@/lib/useApi";

const TONE = { NEW: "amber", ALLOTTED: "green", REFUSED: "red", WITHDRAWN: "neutral" } as const;

/** Letters in which departments and companies ask for rooms, and the answers to them. */
export function Requests({ canEnter, onChange }: { canEnter: boolean; onChange: () => void }) {
  const [view, setView] = useState("waiting");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [closing, setClosing] = useState<{ r: Request; what: "refuse" | "withdraw" } | null>(null);
  const [note, setNote] = useState<Note>(null);
  const p = new URLSearchParams({ view, page: String(page), page_size: "25" });
  if (search) p.set("search", search);
  const list = useApi<Page<Request>>(`/api/corporate/requisitions/?${p}`);
  const rows = list.data?.results ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 25));
  const pdf = async (path: string) => {
    const err = await openPdf(path);
    if (err) setNote({ text: err, bad: true });
  };
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Select value={view} onChange={(e) => { setView(e.target.value); setPage(1); }} aria-label="Which letters">
          <option value="waiting">Waiting for an answer</option>
          <option value="answered">Answered</option>
          <option value="all">All letters</option>
        </Select>
        <form className="relative" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q); }}>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
          <Input className="w-64 pl-9" placeholder="Letter no., department or name" value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
        {canEnter && <Link className="ml-auto" href="/corporate/new?mode=request"><Button><MailPlus className="h-4 w-4" /> Enter a letter</Button></Link>}
      </div>
      <Notice note={note} onClose={() => setNote(null)} />
      {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
      <div className="space-y-3">
        {rows.map((r) => (
          <Card key={r.id} className="p-5">
            <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
              <div className="min-w-0 flex-1 basis-80">
                <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">{r.account_name} <Badge tone={r.waiting ? "amber" : TONE[r.status]}>{r.waiting ? "Waiting for allotment" : r.status_name}</Badge>{r.late && <Badge tone="red">Arrival day has passed</Badge>}</p>
                <p className="mt-0.5 text-xs text-mute">{r.req_no} · letter {r.letter_no} of {fmtDate(r.letter_date)} · received {fmtDate(r.received_on)}</p>
                <p className="mt-2 text-sm text-ink">{r.rooms.map((x) => `${x.quantity} × ${x.name}`).join(", ")} at <b>{r.property_name}</b>, {fmtDate(r.check_in)} to {fmtDate(r.check_out)}</p>
                <p className="text-sm text-mute">{r.leader_name}{r.leader_designation && `, ${r.leader_designation}`}{r.adults > 1 && ` and ${r.adults - 1} other${r.adults > 2 ? "s" : ""}`}{r.purpose && ` · ${r.purpose}`}</p>
                {r.note && <p className="mt-1 text-sm text-mute">Note: {r.note}</p>}
                {r.booking_no && (
                  <p className="mt-2 text-sm">
                    Booking {r.booking ? <Link className="font-semibold text-acc hover:underline" href={`/bookings/${r.booking}`}>{r.booking_no}</Link> : <b>{r.booking_no}</b>} at {r.booking_property_name}{" "}
                    {r.booking_status && <Badge tone={STATUS_TONE[r.booking_status]}>{r.booking_status_name}</Badge>}
                  </p>
                )}
                {r.reply_note && <p className="mt-2 text-sm text-mute">Reason: {r.reply_note}</p>}
                {!r.waiting && r.decided_by_name && <p className="mt-1 text-xs text-mute">Answered by {r.decided_by_name}, {fmtDate(r.decided_at)}</p>}
              </div>
              <div className="flex flex-wrap gap-2">
                {r.actions.includes("allot") && <Link href={`/corporate/new?request=${r.id}`}><Button size="sm"><Check className="h-4 w-4" /> Allot rooms</Button></Link>}
                {r.actions.includes("refuse") && <Button size="sm" variant="outline" onClick={() => setClosing({ r, what: "refuse" })}><X className="h-4 w-4" /> Refuse</Button>}
                {r.actions.includes("edit") && <Link href={`/corporate/new?request=${r.id}&edit=1`}><Button size="sm" variant="outline"><Pencil className="h-3.5 w-3.5" /> Change</Button></Link>}
                {r.actions.includes("withdraw") && <Button size="sm" variant="ghost" onClick={() => setClosing({ r, what: "withdraw" })}>Withdrawn</Button>}
                {r.has_letter && <Button size="sm" variant="outline" onClick={() => pdf(`/api/bookings/${r.booking}/letter/`)}><FileText className="h-4 w-4" /> Allotment letter</Button>}
                {r.status === "REFUSED" && <Button size="sm" variant="outline" onClick={() => pdf(`/api/corporate/requisitions/${r.id}/regret/`)}><FileText className="h-4 w-4" /> Regret letter</Button>}
              </div>
            </div>
          </Card>
        ))}
        {!rows.length && !list.loading && <Card className="p-10 text-center text-sm text-mute">{view === "waiting" ? "No letter is waiting for an answer." : "No letters found."}</Card>}
      </div>
      {pages > 1 && (
        <div className="mt-4 flex items-center justify-between text-sm text-mute">
          <span>Page {page} of {pages}</span>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        </div>
      )}
      {closing && <CloseDialog {...closing} onClose={() => setClosing(null)} onDone={(text) => { setClosing(null); setNote({ text, bad: false }); list.reload(); onChange(); }} />}
    </>
  );
}

function CloseDialog({ r, what, onClose, onDone }: { r: Request; what: "refuse" | "withdraw"; onClose: () => void; onDone: (text: string) => void }) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const refuse = what === "refuse";
  async function save() {
    try {
      await api(`/api/corporate/requisitions/${r.id}/${what}/`, { method: "POST", body: JSON.stringify({ note: text }) });
      onDone(refuse ? `${r.req_no} refused. The regret letter is under Answered.` : `${r.req_no} marked as withdrawn.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <Modal title={refuse ? "Refuse this request" : "Withdrawn by the department"} subtitle={`${r.account_name}, letter ${r.letter_no}`} onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!text.trim()} onClick={save}>{refuse ? "Refuse request" : "Mark as withdrawn"}</Button></>}>
      <Field label="Reason" hint={refuse ? "Printed in the regret letter." : "For example: visit cancelled by phone."}><Textarea maxLength={250} value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
