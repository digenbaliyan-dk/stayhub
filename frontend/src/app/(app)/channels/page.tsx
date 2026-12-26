"use client";

import { FlaskConical, Unplug } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import { RoomMapping } from "@/components/channels/mapping";
import { Messages } from "@/components/channels/messages";
import { Sites } from "@/components/channels/sites";
import { TestBooking } from "@/components/channels/test";
import { PageTitle } from "@/components/shell";
import { type Note, Notice, Tabs } from "@/components/tabs";
import type { ChannelOverview, Say } from "@/lib/rates";
import { useApi } from "@/lib/useApi";

export default function ChannelsPage() {
  return (
    <Suspense fallback={<p className="text-sm text-mute">Loading…</p>}>
      <Channels />
    </Suspense>
  );
}

function Channels() {
  const router = useRouter();
  const params = useSearchParams();
  const all = useApi<ChannelOverview>("/api/channels/overview/");
  const [note, setNote] = useState<Note>(null);
  const say: Say = useCallback((text, bad = false) => setNote(text ? { text, bad } : null), []);
  const d = all.data;
  const test = d?.provider?.code === "TEST";
  const tabs = [
    { key: "sites", label: "Booking sites" }, { key: "mapping", label: "Room mapping" }, { key: "messages", label: "Messages", count: d?.problems },
    ...(test && d?.may_edit ? [{ key: "test", label: "Test booking" }] : []),
  ];
  const tab = tabs.find((t) => t.key === params.get("tab"))?.key ?? "sites";

  return (
    <div>
      <PageTitle title="OTA channels" subtitle="MakeMyTrip, Booking.com and other sites: rooms and prices go out, bookings come in." />
      {d && test && <Mode icon={<FlaskConical className="h-5 w-5 shrink-0" />} text="Test mode: nothing is sent to MakeMyTrip or any other real site, and no real booking can arrive. It becomes live when a channel manager is connected." />}
      {d && !d.provider && <Mode icon={<Unplug className="h-5 w-5 shrink-0" />} text="No channel manager is connected yet. You can already enter the room codes; nothing is sent until it is connected." />}
      <Tabs tabs={tabs} value={tab} onChange={(k) => { setNote(null); router.push(`/channels?tab=${k}`); }} />
      <Notice note={note} onClose={() => setNote(null)} />
      {all.error && <p className="text-sm text-bad">{all.error}</p>}
      {!d && !all.error && <p className="text-sm text-mute">Loading…</p>}
      {d && (
        <>
          {tab === "sites" && <Sites d={d} say={say} reload={all.reload} />}
          {tab === "mapping" && <RoomMapping d={d} say={say} />}
          {tab === "messages" && <Messages mayEdit={d.may_edit} problems={d.problems} say={say} reload={all.reload} />}
          {tab === "test" && <TestBooking d={d} say={say} reload={all.reload} />}
        </>
      )}
    </div>
  );
}

function Mode({ icon, text }: { icon: React.ReactNode; text: string }) {
  return <div className="mb-4 flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-700">{icon}<p>{text}</p></div>;
}
