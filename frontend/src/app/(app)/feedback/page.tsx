"use client";

import { useState } from "react";

import { AskGuests } from "@/components/feedback/ask";
import { GoogleLinks } from "@/components/feedback/google";
import { Reviews } from "@/components/feedback/reviews";
import { PageTitle } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import type { FeedbackOptions } from "@/lib/feedback";
import { useApi } from "@/lib/useApi";

/** What guests say, the replies, and asking guests after check-out. */
export default function FeedbackPage() {
  const o = useApi<FeedbackOptions>("/api/feedback/options/");
  const [tab, setTab] = useState("reviews");
  // The dashboard links here with ?show=need. Read once: the page is only drawn in the browser, after sign-in.
  const [need] = useState(() => new URLSearchParams(window.location.search).get("show") === "need");
  if (!o.data) return <p className={o.error ? "text-sm text-bad" : "text-sm text-mute"}>{o.error ?? "Loading…"}</p>;
  const tabs = [{ key: "reviews", label: "Reviews" }, ...(o.data.actions.includes("ask") ? [{ key: "ask", label: "Ask guests" }] : []), { key: "google", label: "Google links" }];
  return (
    <div>
      <PageTitle title="Feedback" subtitle="What guests said, from our own survey, Google, the booking sites and the comment book." />
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "reviews" && <Reviews o={o.data} need={need} />}
      {tab === "ask" && <AskGuests o={o.data} />}
      {tab === "google" && <GoogleLinks canEdit={o.data.actions.includes("reply")} />}
    </div>
  );
}
