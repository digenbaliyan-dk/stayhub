"use client";

import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import type { GoogleLink } from "@/lib/feedback";
import { send, useApi } from "@/lib/useApi";

/** The Google review link of each guest house, shown to guests after they answer the survey. */
export function GoogleLinks({ canEdit }: { canEdit: boolean }) {
  const list = useApi<GoogleLink[]>("/api/feedback/google/");
  const have = list.data?.filter((x) => x.google_url).length ?? 0;
  return (
    <Card>
      <CardHeader title="Google review links" subtitle="After the survey, every guest is offered this link, whatever stars they gave. To find it, open the guest house's Google Business Profile and choose Ask for reviews." />
      <CardBody>
        {list.error && <p className="mb-3 text-sm text-bad">{list.error}</p>}
        {list.data && <p className="mb-3 text-sm text-mute">{have} of {list.data.length} guest houses have a link. StayHub is not connected to Google, so new Google reviews are added by hand under Reviews.</p>}
        <div className="divide-y divide-line">
          {list.data?.map((x) => <Row key={`${x.property}${x.google_url}`} x={x} canEdit={canEdit} onDone={list.reload} />)}
        </div>
      </CardBody>
    </Card>
  );
}

function Row({ x, canEdit, onDone }: { x: GoogleLink; canEdit: boolean; onDone: () => void }) {
  const [url, setUrl] = useState(x.google_url);
  const [error, setError] = useState<string | null>(null);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const err = await send("/api/feedback/google/", "POST", { property: x.property, google_url: url });
    setError(err);
    if (!err) onDone();
  }
  return (
    <form onSubmit={save} className="py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-56 text-sm font-semibold text-ink">{x.name}</span>
        <Input className="min-w-56 flex-1" aria-label={`Google review link of ${x.name}`} disabled={!canEdit} placeholder={canEdit ? "https://g.page/r/…/review" : "No link yet"} value={url} onChange={(e) => setUrl(e.target.value)} />
        {url.trim() !== x.google_url && <Button size="sm">Save</Button>}
        {x.google_url && url === x.google_url && <a href={x.google_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm font-semibold text-acc">Open <ExternalLink className="h-3.5 w-3.5" /></a>}
      </div>
      {error && <div className="mt-2"><ErrorNote error={error} /></div>}
    </form>
  );
}
