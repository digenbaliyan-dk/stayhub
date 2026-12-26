"use client";

import { Plus } from "lucide-react";
import { useState } from "react";

import { Overview } from "@/components/feedback/overview";
import { ReviewCard } from "@/components/feedback/review-card";
import { StarInput } from "@/components/feedback/stars";
import { PeriodBar } from "@/components/reports/period";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNote, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { Page } from "@/lib/api";
import { toISO } from "@/lib/bookings";
import type { FeedbackOptions, FeedbackSummary, Review } from "@/lib/feedback";
import { type Period, presets, search } from "@/lib/reports";
import { send, useApi } from "@/lib/useApi";

const SIZE = 20;

export function Reviews({ o, need }: { o: FeedbackOptions; need: boolean }) {
  const [period, setPeriod] = useState<Period>(() => {
    const p = presets().find((x) => x.key === "30")!;
    return { from: p.from, to: p.to, place: "" };
  });
  const [show, setShow] = useState(need ? "need" : "");
  const [source, setSource] = useState("");
  const [typed, setTyped] = useState("");
  const [text, setText] = useState("");
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const sum = useApi<FeedbackSummary>(`/api/feedback/summary/?${search(period)}`);
  const list = useApi<Page<Review>>(`/api/feedback/?${search(period)}&${new URLSearchParams({ show, source, search: text, page: String(page), page_size: String(SIZE) })}`);
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / SIZE));
  const canReply = o.actions.includes("reply");
  const reload = () => {
    sum.reload();
    list.reload();
    if (list.data?.results.length === 1 && page > 1) setPage(page - 1); // the last one here may leave this list
  };
  const first = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };

  return (
    <>
      <PeriodBar value={period} onChange={first(setPeriod)} places={o}>
        {canReply && <Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add a review</Button>}
      </PeriodBar>
      {sum.error && <p className="mb-4 text-sm text-bad">{sum.error}</p>}
      {sum.data && <Overview s={sum.data} onNeed={() => first(setShow)("need")} onPlace={(id) => first(setPeriod)({ ...period, place: `p${id}` })} />}
      <Card className="p-4 sm:p-5">
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <Select aria-label="Which reviews" value={show} onChange={(e) => first(setShow)(e.target.value)}>
            <option value="">All reviews</option>
            <option value="need">Need a reply</option>
            <option value="low">1 or 2 stars</option>
            <option value="replied">Replied</option>
          </Select>
          <Select aria-label="Source" value={source} onChange={(e) => first(setSource)(e.target.value)}>
            <option value="">All sources</option>
            {o.sources.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}
          </Select>
          <form onSubmit={(e) => { e.preventDefault(); first(setText)(typed); }}><Input className="w-56" aria-label="Search reviews" placeholder="Guest or words, then Enter" value={typed} onChange={(e) => setTyped(e.target.value)} /></form>
          {list.data && <span className="ml-auto text-sm text-mute">{list.data.count} review{list.data.count === 1 ? "" : "s"}</span>}
        </div>
        {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
        <div className="space-y-3">
          {list.data?.results.map((r) => <ReviewCard key={r.id} r={r} canReply={canReply} showPlace={o.properties.length > 1} onDone={reload} />)}
          {list.data && !list.data.results.length && <p className="py-8 text-center text-sm text-mute">{show === "need" ? "Every low rating has a reply." : "No reviews match."}</p>}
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
      </Card>
      {adding && <AddReview o={o} onClose={() => setAdding(false)} onDone={() => { setAdding(false); reload(); }} />}
    </>
  );
}

function AddReview({ o, onClose, onDone }: { o: FeedbackOptions; onClose: () => void; onDone: () => void }) {
  const today = toISO(new Date());
  const [f, setF] = useState({ property: o.properties.length === 1 ? String(o.properties[0].id) : "", source: "GOOGLE", guest_name: "", date: today, rating: 0, comment: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  async function save() {
    setBusy(true);
    const err = await send("/api/feedback/", "POST", { ...f, property: Number(f.property) });
    setBusy(false);
    if (err) setError(err);
    else onDone();
  }
  return (
    <Modal title="Add a review" subtitle="Copy one from Google, a booking site or the comment book, so that all are in one place." onClose={onClose}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button disabled={busy || !f.property || !f.guest_name.trim() || !f.rating} onClick={save}>Save review</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        {o.properties.length > 1 && (
          <Field label="Guest house" className="sm:col-span-2">
            <Select className="w-full" value={f.property} onChange={set("property")}>
              <option value="">Choose</option>
              {o.properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
        )}
        <Field label="From">
          <Select className="w-full" value={f.source} onChange={set("source")}>
            {o.sources.filter((x) => x.key !== "SURVEY").map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}
          </Select>
        </Field>
        <Field label="Written on"><Input type="date" max={today} value={f.date} onChange={set("date")} /></Field>
        <Field label="Guest name" className="sm:col-span-2"><Input maxLength={150} value={f.guest_name} onChange={set("guest_name")} /></Field>
        <div className="sm:col-span-2">
          <p className="mb-1 text-[13px] font-semibold text-ink">Stars</p>
          <StarInput label="Stars" value={f.rating} onChange={(rating) => setF({ ...f, rating })} />
          <p className="text-xs text-mute">If the site scores out of 10, take half of it.</p>
        </div>
        <Field label="What the guest wrote" className="sm:col-span-2"><Textarea maxLength={4000} value={f.comment} onChange={set("comment")} /></Field>
      </div>
      <div className="mt-4"><ErrorNote error={error} /></div>
    </Modal>
  );
}
