"use client";

import { Copy, MessageCircle } from "lucide-react";
import { useState } from "react";

import { Stars } from "@/components/feedback/stars";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { fmtDateTime } from "@/lib/bookings";
import { type BookingFeedback, askGuest } from "@/lib/feedback";
import { useApi } from "@/lib/useApi";

/** On the page of a finished booking: what the guest said, or the buttons to ask. */
export function BookingFeedbackCard({ booking }: { booking: number }) {
  const f = useApi<BookingFeedback>(`/api/feedback/booking/${booking}/`);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const d = f.data;
  if (!d || (!d.review && !d.can_ask && !d.asked_at)) return null;
  async function ask(how: "whatsapp" | "copy") {
    const err = await askGuest(booking, how);
    setError(err);
    setCopied(how === "copy" && !err);
    f.reload();
  }
  return (
    <Card>
      <CardHeader title="Feedback" />
      <CardBody className="space-y-2 text-sm">
        {d.review ? (
          <>
            <Stars n={d.review.rating} />
            {d.review.comment && <p className="whitespace-pre-line text-ink">{d.review.comment}</p>}
            {d.review.needs_reply && <p className="text-bad">Needs a reply from the manager.</p>}
            {d.review.reply && <p className="whitespace-pre-line rounded-xl bg-bg px-3 py-2 text-ink">{d.review.reply}</p>}
          </>
        ) : <p className="text-mute">{d.asked_at ? `Asked ${fmtDateTime(d.asked_at)}, no answer yet.` : "The guest has not been asked yet."}</p>}
        {d.can_ask && (
          <div className="flex flex-wrap gap-2 pt-1">
            <Button size="sm" variant={d.asked_at ? "outline" : "primary"} onClick={() => ask("whatsapp")}><MessageCircle className="h-3.5 w-3.5" /> {d.asked_at ? "Ask again" : "Ask on WhatsApp"}</Button>
            <Button size="sm" variant="outline" onClick={() => ask("copy")}><Copy className="h-3.5 w-3.5" /> {copied ? "Copied" : "Copy message"}</Button>
          </div>
        )}
        <ErrorNote error={error} />
      </CardBody>
    </Card>
  );
}
