"use client";

import { ArrowLeft, Download, FileText, Landmark, Pencil } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { SettleDialog } from "@/components/accounting/settle-dialog";
import { AccountForm } from "@/components/corporate/account-form";
import { CreditBar } from "@/components/corporate/accounts";
import { OfficialBookings } from "@/components/corporate/official-bookings";
import { PageTitle } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { download, openPdf } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/bookings";
import type { AccountDetail, Statement, Summary } from "@/lib/corporate";
import { useApi } from "@/lib/useApi";
import { cn, inr, inr2 } from "@/lib/utils";

export default function AccountPage() {
  const { id } = useParams<{ id: string }>();
  const { me } = useAuth();
  const acc = useApi<AccountDetail>(`/api/corporate/accounts/${id}/`);
  const sum = useApi<Summary>("/api/corporate/accounts/summary/");
  const [range, setRange] = useState({ from: "", to: "" });
  const p = new URLSearchParams();
  if (range.from) p.set("date_from", range.from);
  if (range.to) p.set("date_to", range.to);
  const st = useApi<Statement>(`/api/corporate/accounts/${id}/statement/?${p}`);
  const [dialog, setDialog] = useState<null | "edit" | "bills">(null);
  const [error, setError] = useState<string | null>(null);
  const a = acc.data;
  if (!a) return <p className={cn("text-sm", acc.error ? "text-bad" : "text-mute")}>{acc.error ?? "Loading…"}</p>;
  const canSettle = !!me && (me.is_super_admin || me.menu.some((m) => m.code === "ACCOUNTS" && m.access === "FULL"));
  const file = (kind: string) => `/api/corporate/accounts/${id}/statement/?${new URLSearchParams([...p, ["file", kind]])}`;
  const done = () => { setDialog(null); acc.reload(); st.reload(); };

  return (
    <div>
      <Link href="/corporate?tab=accounts" className="mb-3 inline-flex items-center gap-1 text-sm font-semibold text-mute hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Accounts
      </Link>
      <PageTitle title={a.name} subtitle={[a.type_name, a.code, a.gstin ? `GSTIN ${a.gstin}` : "no GSTIN", `pays in ${a.payment_terms_days} days`].join(" · ")}>
        <div className="flex flex-wrap items-center gap-2">
          {!a.is_active && <Badge>Not in use</Badge>}
          {a.over_limit && <Badge tone="red">Over credit limit</Badge>}
          {a.can_edit && sum.data && <Button variant="outline" onClick={() => setDialog("edit")}><Pencil className="h-4 w-4" /> Change</Button>}
          {Number(a.due) > 0 && <Button onClick={() => setDialog("bills")}><Landmark className="h-4 w-4" /> {canSettle ? "Bills & payment" : "Unpaid bills"}</Button>}
        </div>
      </PageTitle>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Credit" subtitle="Unpaid bills and booked stays at every guest house" />
          <CardBody className="space-y-4 text-sm">
            <CreditBar a={a} />
            <dl className="space-y-1.5">
              <Line k="Unpaid bills" v={inr2(a.due)} />
              <Line k="Of that, overdue" v={inr2(a.overdue)} bad={Number(a.overdue) > 0} />
              <Line k="Booked, not billed yet" v={inr2(a.unbilled)} />
            </dl>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Age of unpaid bills" />
          <CardBody>
            <dl className="space-y-1.5 text-sm">{(["0-30", "31-60", "61-90", "90+"] as const).map((k) => <Line key={k} k={`${k} days`} v={inr2(a.ageing[k])} />)}</dl>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Contacts and terms" />
          <CardBody className="space-y-2 text-sm">
            {a.contacts.map((c, i) => (
              <p key={i}><span className="font-semibold text-ink">{c.name}</span>{c.designation && `, ${c.designation}`}<span className="block text-mute">{[c.mobile, c.email].filter(Boolean).join(" · ")}</span></p>
            ))}
            {!a.contacts.length && <p className="text-mute">No contact yet.</p>}
            {a.billing_address && <p className="whitespace-pre-line text-mute">{a.billing_address}</p>}
            {Number(a.discount_percent) > 0 && <p>Agreed discount: <b>{Number(a.discount_percent)}%</b> on the public rate</p>}
            {a.govt_grade_name && <p>Govt grade: <b>{a.govt_grade_name}</b></p>}
          </CardBody>
        </Card>
      </div>

      <Card className="mt-5 overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-5 py-4">
          <h2 className="mr-auto font-semibold text-ink">Statement of account</h2>
          <Input type="date" className="w-40" aria-label="From" value={range.from || st.data?.date_from || ""} onChange={(e) => setRange({ ...range, from: e.target.value })} />
          <Input type="date" className="w-40" aria-label="To" value={range.to || st.data?.date_to || ""} onChange={(e) => setRange({ ...range, to: e.target.value })} />
          <Button variant="outline" onClick={async () => setError(await openPdf(file("pdf")))}><FileText className="h-4 w-4" /> PDF</Button>
          <Button variant="outline" onClick={async () => setError(await download(file("xlsx")))}><Download className="h-4 w-4" /> Excel</Button>
        </div>
        {(error || st.error) && <div className="p-4"><ErrorNote error={error ?? st.error} /></div>}
        <div className="max-h-[28rem] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-card">
              <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-mute">
                {st.data?.columns.map((c) => <th key={c.name} className={cn("px-4 py-3 font-semibold", c.kind === "money" && "text-right")}>{c.name}</th>)}
              </tr>
            </thead>
            <tbody>
              {st.data?.rows.map((r, i) => (
                <tr key={i} className="border-b border-line last:border-0">
                  {r.map((v, n) => {
                    const kind = st.data!.columns[n].kind;
                    return <td key={n} className={cn("px-4 py-2.5", kind === "money" ? "tabular text-right" : kind === "date" && "whitespace-nowrap")}>{v === null || v === "" ? "" : kind === "money" ? inr2(v) : kind === "date" ? fmtDate(String(v)) : v}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {st.data && (
          <p className="border-t border-line bg-bg/60 px-5 py-3 text-right text-sm text-mute">
            Billed {inr(Number(st.data.billed))} · received {inr(Number(st.data.received))} · <b className="text-ink">owes {inr2(st.data.closing)} on {fmtDate(st.data.date_to)}</b>
          </p>
        )}
      </Card>

      {sum.data?.can_see_bookings && (
        <div className="mt-7">
          <h2 className="mb-3 text-lg font-semibold text-ink">Bookings</h2>
          <OfficialBookings canBook={sum.data.can_book && a.is_active} account={a.id} />
        </div>
      )}
      {dialog === "edit" && sum.data && <AccountForm a={a} s={sum.data} onClose={() => setDialog(null)} onDone={done} />}
      {dialog === "bills" && <SettleDialog a={{ account: a.id, account_name: a.name, due: a.due }} canSettle={canSettle} onClose={() => setDialog(null)} onDone={done} />}
    </div>
  );
}

function Line({ k, v, bad }: { k: string; v: string; bad?: boolean }) {
  return <div className="flex justify-between gap-3"><dt className="text-mute">{k}</dt><dd className={cn("tabular font-medium", bad ? "text-bad" : "text-ink")}>{v}</dd></div>;
}
