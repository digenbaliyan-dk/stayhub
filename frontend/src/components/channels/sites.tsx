"use client";

import { RefreshCw } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { fmtDateTime } from "@/lib/bookings";
import { type ChannelOverview, pct, pushToSites, type Say } from "@/lib/rates";
import { send } from "@/lib/useApi";
import { inr } from "@/lib/utils";

/** The booking sites: is each selling, what did it bring, and is anything waiting to be sent. */
export function Sites({ d, say, reload }: { d: ChannelOverview; say: Say; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const [left, setLeft] = useState<number | null>(null);

  async function sync(all: boolean) {
    setBusy(true);
    const waiting = await pushToSites(all, setLeft);
    setBusy(false);
    setLeft(null);
    say(waiting === null ? "The booking sites could not be updated." : waiting ? `${waiting} guest houses are still waiting. See Messages.` : "Rooms and prices on every site are up to date.", waiting !== 0);
    reload();
  }
  async function toggle(id: number, name: string, selling: boolean) {
    setBusy(true);
    const err = await send("/api/channels/site/", "POST", { channel: id, selling });
    if (!err) await pushToSites(false, setLeft);
    setBusy(false);
    setLeft(null);
    say(err ?? (selling ? `${name} is selling again.` : `${name} is paused: it shows every room as sold out.`), !!err);
    reload();
  }

  return (
    <div className="space-y-5">
      <Card className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 text-sm">
        <p className="text-mute">
          {!d.provider ? "Nothing is sent because no channel manager is connected."
            : left ? <>Updating… <b className="text-ink">{left}</b> guest houses left</>
              : d.waiting ? <><b className="text-ink">{d.waiting}</b> guest house{d.waiting > 1 ? "s have" : " has"} changes the sites do not know yet.</> : "Every change of rooms and prices has been passed on."}
        </p>
        {d.provider && d.may_edit && (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => sync(!d.waiting)}><RefreshCw className={busy ? "h-4 w-4 animate-spin" : "h-4 w-4"} /> {d.waiting ? "Send now" : "Check all guest houses"}</Button>
        )}
      </Card>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {d.sites.map((s) => (
          <Card key={s.id} className="p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 font-semibold text-ink"><span className="h-3 w-3 rounded-full" style={{ background: s.colour }} />{s.name}</h2>
              <Badge tone={!s.selling ? "amber" : s.houses ? "green" : "neutral"}>{!s.selling ? "Paused" : s.houses ? "Selling" : "Not mapped"}</Badge>
            </div>
            <dl className="mt-3 space-y-1.5 text-sm">
              <Line k="Guest houses mapped" v={`${s.houses} of ${d.properties}`} />
              <Line k="Last change sent" v={fmtDateTime(s.last_sent)} />
              <Line k="Bookings, last 30 days" v={String(s.bookings)} />
              <Line k="Booking value" v={inr(Number(s.value))} />
              <Line k={`Commission (${Number(s.commission_percent)}%)`} v={inr(Number(s.commission))} />
              <Line k="Price over StayHub's rate" v={pct(s.markup_percent)} />
            </dl>
            {s.problems > 0 && <p className="mt-3 text-sm font-semibold text-bad">{s.problems} message{s.problems > 1 ? "s need" : " needs"} attention</p>}
            {d.may_edit && <Button className="mt-4" size="sm" variant="outline" disabled={busy} onClick={() => toggle(s.id, s.name, !s.selling)}>{s.selling ? "Pause this site" : "Sell again"}</Button>}
          </Card>
        ))}
      </div>
      <p className="text-xs text-mute">Booking value is before GST. The commission percent is set under Masters (Booking sources), and the extra percent under Rates & inventory.</p>
    </div>
  );
}

function Line({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between gap-3"><dt className="text-mute">{k}</dt><dd className="tabular text-right font-medium text-ink">{v}</dd></div>;
}
