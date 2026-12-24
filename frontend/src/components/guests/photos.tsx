"use client";

import { Camera, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Modal } from "@/components/ui/modal";
import { pictureUrl } from "@/lib/api";
import { fmtDateTime } from "@/lib/bookings";
import type { GuestDetail } from "@/lib/guests";
import { send } from "@/lib/useApi";

export const PHOTO_TYPES = "image/jpeg,image/png,image/webp";

export function sendPhoto(guest: number, file: File): Promise<string | null> {
  const body = new FormData();
  body.append("file", file);
  return send(`/api/guests/${guest}/photos/`, "POST", body);
}

/** Photos of the guest's ID proof. Optional; only those who may change the guest see them. */
export function IdPhotos({ g, onDone }: { g: GuestDetail; onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState<GuestDetail["photos"][number] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function add(file: File) {
    setBusy(true);
    const err = await sendPhoto(g.id, file);
    setBusy(false);
    setError(err);
    if (!err) onDone();
  }
  async function remove(id: number) {
    const err = await send(`/api/guests/${g.id}/photos/${id}/`, "DELETE");
    setOpen(null);
    setError(err);
    if (!err) onDone();
  }
  return (
    <Card>
      <CardHeader title="ID photo" subtitle="Optional. For Aadhaar, use a copy with the first 8 digits hidden."
        action={g.photos.length < g.photos_most && <Button size="sm" variant="outline" disabled={busy} onClick={() => input.current?.click()}><Camera className="h-3.5 w-3.5" /> {busy ? "Saving…" : "Add"}</Button>} />
      <CardBody className="space-y-3 text-sm">
        <input ref={input} type="file" accept={PHOTO_TYPES} className="hidden" aria-label="Add an ID photo"
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) add(f); }} />
        {g.photos.length > 0 ? (
          <div className="grid grid-cols-2 gap-3">
            {g.photos.map((p, i) => (
              <button key={p.id} type="button" onClick={() => setOpen(p)} aria-label={`Open ID photo ${i + 1}`} className="overflow-hidden rounded-xl border border-line hover:border-acc">
                <Picture path={`/api/guests/${g.id}/photos/${p.id}/`} alt={`ID photo ${i + 1}`} className="h-24 w-full object-cover" />
              </button>
            ))}
          </div>
        ) : <p className="text-mute">No photo.</p>}
        <ErrorNote error={error} />
      </CardBody>
      {open && (
        <Modal wide title="ID photo" subtitle={`Added ${open.by && `by ${open.by}, `}${fmtDateTime(open.at)}`} onClose={() => setOpen(null)}
          footer={<><Button variant="outline" onClick={() => remove(open.id)}><Trash2 className="h-4 w-4" /> Remove photo</Button><Button onClick={() => setOpen(null)}>Close</Button></>}>
          <Picture path={`/api/guests/${g.id}/photos/${open.id}/`} alt={`ID photo of ${g.full_name}`} className="mx-auto max-h-[60vh]" />
        </Modal>
      )}
    </Card>
  );
}

/** The picture is behind the login, so it is fetched first and then shown. */
function Picture({ path, alt, className }: { path: string; alt: string; className: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let url: string | null = null;
    let alive = true;
    pictureUrl(path)
      .then((u) => { if (alive) setSrc((url = u)); else URL.revokeObjectURL(u); })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [path]);
  if (failed) return <span className="block p-4 text-xs text-bad">The picture could not be loaded.</span>;
  if (!src) return <span className="block h-24 animate-pulse bg-bg" />;
  // eslint-disable-next-line @next/next/no-img-element -- a private picture held in memory, not a public file
  return <img src={src} alt={alt} className={className} />;
}
