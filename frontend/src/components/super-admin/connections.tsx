"use client";

import { Pencil, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { MasterForm, type FormInfo } from "@/components/masters/form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { Connections, KeyState, Say } from "@/lib/super-admin";
import { useApi } from "@/lib/useApi";

const GATEWAY = "/api/masters/finance/paymentgateway/";
const MESSAGE = "/api/masters/system_settings/integrationsetting/";
type Row = Record<string, unknown> & { id: number; label: string };
type Editing = { endpoint: string; info: FormInfo; row: Row | null } | null;

/** Outside services. Keys are never typed here: they are in the .env file on the server. */
export function ConnectionCards({ say }: { say: Say }) {
  const list = useApi<Connections>("/api/super-admin/connections/");
  const [editing, setEditing] = useState<Editing>(null);
  const d = list.data;
  if (!d) return <p className={list.error ? "text-sm text-bad" : "text-sm text-mute"}>{list.error ?? "Loading…"}</p>;

  async function open(endpoint: string, id?: number) {
    try {
      const [info, row] = await Promise.all([api<FormInfo>(`${endpoint}form/`), id ? api<Row>(`${endpoint}${id}/`) : null]);
      // Which service a row is for never changes, and no message service goes live by a tick.
      const hide = ["valid_from", "valid_to", ...(endpoint === MESSAGE ? ["kind", "is_active"] : [])];
      const fields = info.fields.filter((f) => !hide.includes(f.name)).map((f) => (f.name === "key_reference" ? { ...f, label: "Name of the key", help: "e.g. SMS_API_KEY. The key itself goes into the .env file on the server, never here." } : f));
      setEditing({ endpoint, row, info: { ...info, fields } });
    } catch (e) {
      say(e instanceof Error ? e.message : String(e), true);
    }
  }
  return (
    <div className="space-y-5">
      <p className="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-700">
        No outside service is connected yet. StayHub sends no SMS or email by itself and takes no online payment. You can enter the providers here now; each one still has to be linked to StayHub once you have an agreement and a key.
      </p>
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Payment gateways" subtitle="One central gateway, or one for some guest houses. A guest house's own gateway is used first." action={<Button size="sm" variant="outline" onClick={() => open(GATEWAY)}><Plus className="h-4 w-4" /> Add</Button>} />
          <CardBody className="divide-y divide-line py-3">
            {d.gateways.map((g) => (
              <Line key={g.id} name={g.name} about={`${g.provider} · ${g.mode === "central" ? "all guest houses" : `${g.houses} guest house${g.houses === 1 ? "" : "s"}`}`} keyName={g.key} state={g.key_state} off={!g.is_active} onEdit={() => open(GATEWAY, g.id)} />
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="SMS, WhatsApp and email" subtitle="Until these are linked, staff send WhatsApp messages with a button on the Feedback page." />
          <CardBody className="divide-y divide-line py-3">
            {d.messages.map((m) => (
              <Line key={m.id} name={m.name} about={[m.provider, m.sender].filter(Boolean).join(" · ") || "Not entered yet"} keyName={m.key} state={m.key_state} onEdit={() => open(MESSAGE, m.id)} />
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Booking sites" action={<Badge tone="amber">{d.channel_manager || "Not connected"}</Badge>} />
          <CardBody className="pt-3 text-sm text-mute">
            Going live needs an agreement with a channel manager company. Pause or resume a site under <Link href="/channels" className="font-semibold text-acc">OTA channels</Link>.
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Google reviews" action={<Badge>Entered by hand</Badge>} />
          <CardBody className="pt-3 text-sm text-mute">
            Reading reviews from Google needs Google&apos;s approval and a verified profile for each guest house. Add the review links under <Link href="/feedback" className="font-semibold text-acc">Feedback</Link>.
          </CardBody>
        </Card>
      </div>
      {editing && (
        <MasterForm info={editing.info} endpoint={editing.endpoint} row={editing.row} onClose={() => setEditing(null)}
          onSaved={(label) => { setEditing(null); say(`${label} saved.`); list.reload(); }} />
      )}
    </div>
  );
}

function Line({ name, about, keyName, state, off, onEdit }: { name: string; about: string; keyName: string; state: KeyState; off?: boolean; onEdit: () => void }) {
  return (
    <div className="flex items-center gap-3 py-3 text-sm">
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-ink">{name}</p>
        <p className="text-mute">{about}</p>
      </div>
      {off ? <Badge>Off</Badge> : state === "found" ? <Badge tone="green">Key on the server</Badge> : state === "missing" ? <span title={`${keyName} is not in the .env file on the server`}><Badge tone="amber">Key missing</Badge></span> : <Badge>No key</Badge>}
      <Button size="icon" variant="ghost" aria-label={`Change ${name}`} onClick={onEdit}><Pencil className="h-4 w-4" /></Button>
    </div>
  );
}
