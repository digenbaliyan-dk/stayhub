"use client";

import { Copy, MessageCircle, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Stars } from "@/components/feedback/stars";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { fmtDate, fmtDateTime } from "@/lib/bookings";
import { type Review, wa } from "@/lib/feedback";
import { send } from "@/lib/useApi";
import { cn } from "@/lib/utils";

/** One review with its reply. The reply is written here, then sent to the guest or posted on the site by hand. */
export function ReviewCard({ r, canReply, showPlace = true, onDone }: { r: Review; canReply: boolean; showPlace?: boolean; onDone: () => void }) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);
  const [copied, setCopied] = useState(false);
  const own = r.source === "SURVEY";

  async function act(what: string, body: unknown = {}) {
    const err = await send(`/api/feedback/${r.id}/${what}/`, "POST", body);
    setError(err);
    if (!err) onDone();
    return !err;
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(r.reply);
      setCopied(true);
    } catch {
      setError("The browser did not allow copying. Select the reply and copy it by hand.");
    }
  }

  return (
    <article className={cn("rounded-xl border p-4", r.needs_reply ? "border-red-200 bg-red-50/40" : "border-line")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Stars n={r.rating} />
        <b className="text-sm text-ink">{r.guest_name}</b>
        <Badge tone={own ? "blue" : "neutral"}>{r.source_name}</Badge>
        {r.needs_reply && <Badge tone="red">Needs a reply</Badge>}
        <span className="text-[13px] text-mute">
          {showPlace && `${r.property_name} · `}{fmtDate(r.date)}
          {r.booking && r.booking_no && <> · <Link className="font-semibold text-acc" href={`/bookings/${r.booking}`}>{r.booking_no}</Link></>}
        </span>
        {canReply && r.typed_in && <button onClick={() => setRemoving(true)} aria-label={`Take out the review of ${r.guest_name}`} className="ml-auto rounded-lg p-1.5 text-mute hover:bg-bg hover:text-bad"><Trash2 className="h-4 w-4" /></button>}
      </div>
      {r.comment ? <p className="mt-2 whitespace-pre-line text-sm text-ink">{r.comment}</p> : <p className="mt-2 text-sm text-mute">No comment written.</p>}
      {r.areas.length > 0 && <p className="mt-1 text-[13px] text-mute">{r.areas.map((a) => `${a.name} ${a.rating}`).join(" · ")}</p>}

      {r.reply && text === null && (
        <div className="mt-3 rounded-xl bg-bg px-3 py-2.5 text-sm">
          <p className="whitespace-pre-line text-ink">{r.reply}</p>
          <p className="mt-1 text-xs text-mute">Reply by {r.replied_by || "staff"}, {fmtDateTime(r.replied_at)}. {r.delivered_at ? `${own ? "Sent" : "Posted"} ${fmtDateTime(r.delivered_at)}.` : own ? "Not sent to the guest yet." : `Not posted on ${r.source_name} yet.`}</p>
          {canReply && (
            <div className="mt-2 flex flex-wrap gap-2">
              {!r.delivered_at && own && r.whatsapp && <Button size="sm" onClick={() => { window.open(wa(r.whatsapp, r.reply), "_blank", "noopener"); act("delivered"); }}><MessageCircle className="h-3.5 w-3.5" /> Send on WhatsApp</Button>}
              {!r.delivered_at && <Button size="sm" variant="outline" onClick={copy}><Copy className="h-3.5 w-3.5" /> {copied ? "Copied" : "Copy reply"}</Button>}
              {!r.delivered_at && !(own && r.whatsapp) && <Button size="sm" variant="outline" onClick={() => act("delivered")}>{own || r.source === "BOOK" ? "Mark as sent" : "Mark as posted"}</Button>}
              <Button size="sm" variant="ghost" onClick={() => setText(r.reply)}><Pencil className="h-3.5 w-3.5" /> Change</Button>
            </div>
          )}
        </div>
      )}
      {canReply && !r.reply && text === null && <Button size="sm" variant="outline" className="mt-3" onClick={() => setText("")}>Write a reply</Button>}
      {text !== null && (
        <div className="mt-3 space-y-2">
          <Textarea autoFocus aria-label={`Reply to ${r.guest_name}`} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Thank the guest, and say what has been done about it" />
          <div className="flex gap-2">
            <Button size="sm" disabled={text.trim().length < 5} onClick={async () => { if (await act("reply", { reply: text })) { setText(null); setCopied(false); } }}>Save reply</Button>
            <Button size="sm" variant="ghost" onClick={() => { setText(null); setError(null); }}>Close</Button>
          </div>
        </div>
      )}
      {error && !removing && <div className="mt-2"><ErrorNote error={error} /></div>}
      {removing && <Remove r={r} error={error} onClose={() => { setRemoving(false); setError(null); }} onRemove={(note) => act("remove", { note })} />}
    </article>
  );
}

function Remove({ r, error, onClose, onRemove }: { r: Review; error: string | null; onClose: () => void; onRemove: (note: string) => void }) {
  const [note, setNote] = useState("");
  return (
    <Modal title={`Take out the review of ${r.guest_name}`} subtitle="Only for a review typed in by mistake. It stays on record but is not counted." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={!note.trim()} onClick={() => onRemove(note)}>Take out</Button></>}>
      <Field label="Why"><Input maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. typed in twice" /></Field>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
