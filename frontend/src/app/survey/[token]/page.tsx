"use client";

import { CheckCircle2, ExternalLink } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";

import { StarInput } from "@/components/feedback/stars";
import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/bookings";
import type { Survey } from "@/lib/feedback";
import { useApi } from "@/lib/useApi";

const WORDS = ["", "Very bad", "Bad", "Average", "Good", "Excellent"];

/** The page a guest opens from the message, mostly on a phone. No login: the link itself is the key. */
export default function SurveyPage() {
  const { token } = useParams<{ token: string }>();
  const path = `/api/survey/${encodeURIComponent(token)}/`;
  const loaded = useApi<Survey>(path);
  const [sent, setSent] = useState<Survey | null>(null);
  const [rating, setRating] = useState(0);
  const [areas, setAreas] = useState<Record<string, number>>({});
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const s = sent ?? loaded.data;

  async function submit() {
    setBusy(true);
    try {
      setSent(await api<Survey>(path, { method: "POST", body: JSON.stringify({ rating, ...areas, comment }) }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setBusy(false);
  }

  return (
    <main className="mx-auto min-h-screen max-w-lg px-4 py-8">
      <div className="rounded-2xl border border-line bg-card p-6 sm:p-8">
        {!s && <p className="text-center text-sm text-mute">{!loaded.error ? "Loading…" : loaded.error.startsWith("Cannot reach") ? "The page could not be loaded. Please try again in a moment." : "This link does not work. Please open it again from the message you got."}</p>}
        {s && (
          <>
            <p className="text-sm font-semibold text-acc">{s.place}</p>
            <p className="text-[13px] text-mute">{fmtDate(s.check_in)} to {fmtDate(s.check_out)}</p>
          </>
        )}
        {s?.done && (
          <div className="pt-8 text-center" role="status">
            <CheckCircle2 className="mx-auto h-12 w-12 text-ok" />
            <h1 className="mt-3 text-xl font-bold text-ink">Thank you, {s.guest}</h1>
            <p className="mt-1 text-sm text-mute">Your answer has reached the guest house.</p>
            {s.google_url && (
              <a href={s.google_url} target="_blank" rel="noopener noreferrer" className="mt-6 inline-flex h-11 items-center gap-2 rounded-xl border border-line px-5 text-sm font-semibold text-ink hover:bg-bg">
                Write a review on Google too <ExternalLink className="h-4 w-4" />
              </a>
            )}
          </div>
        )}
        {s && !s.done && s.over && <p className="pt-8 text-center text-sm text-mute">This link is too old to answer. Thank you for staying with us.</p>}
        {s && !s.done && !s.over && (
          <div className="space-y-6 pt-5">
            <div className="text-center">
              <h1 className="text-xl font-bold text-ink">{s.guest}, how was your stay?</h1>
              <div className="mt-3"><StarInput big label="Your stay" value={rating} onChange={setRating} /></div>
              <p className="h-5 text-sm text-mute">{WORDS[rating]}</p>
            </div>
            {rating > 0 && (
              <>
                <div>
                  <p className="mb-1 text-[13px] text-mute">If you like, rate these too</p>
                  {s.areas.map((a) => (
                    <div key={a.key} className="flex items-center justify-between py-1">
                      <span className="text-sm text-ink">{a.name}</span>
                      <StarInput label={a.name} value={areas[a.key] ?? 0} onChange={(n) => setAreas({ ...areas, [a.key]: n })} />
                    </div>
                  ))}
                </div>
                <label className="block">
                  <span className="mb-1.5 block text-sm text-ink">{rating <= 3 ? "What went wrong? The manager reads this." : "What did you like, and what could be better?"}</span>
                  {/* 16px letters: phones zoom in on smaller ones */}
                  <Textarea className="min-h-28 text-base" maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} />
                </label>
                <ErrorNote error={error} />
                <Button size="lg" className="w-full" disabled={busy} onClick={submit}>{busy ? "Sending…" : "Send"}</Button>
              </>
            )}
          </div>
        )}
      </div>
    </main>
  );
}
