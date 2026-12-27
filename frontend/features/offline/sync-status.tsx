"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CloudCheck, CloudOff, CloudUpload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Badge, Notice } from "@/components/ui/feedback";
import { useLive } from "@/hooks/use-live";
import { useOffline } from "@/hooks/use-offline";
import { useOrganization } from "@/hooks/use-organization";
import { loadSession, type Session } from "@/hooks/use-session";
import { isOffline, lastContact } from "@/lib/connection";
import { formatDateTime } from "@/lib/dates";
import { formatMoney } from "@/lib/money";
import { database, type QueuedSale } from "@/lib/offline/database";
import { readySince } from "@/lib/offline/items";
import { sendSales, tryAgain } from "@/lib/offline/sales";

const CHECK_MS = 15_000;

/** Shows whether everything was sent, and sends what is waiting. */
export function SyncStatus({ session }: { session: Session }) {
  const { id, branch, can, settings } = useOrganization();
  const ready = useLive(useCallback(() => readySince(id, branch.id), [id, branch.id]));
  const offline = useOffline();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const sales = useLive(
    useCallback(
      () => database.sales.where("organizationId").equals(id).reverse().sortBy("createdAt"),
      [id],
    ),
  );
  const waiting = sales?.filter((sale) => sale.status === "waiting").length ?? 0;
  const problems = sales?.filter((sale) => sale.status === "problem").length ?? 0;
  const userId = session.user.id;
  const others = can("sales.override");

  const send = useCallback(async () => {
    // Also the way to find out that the connection is back, with a fresh safety token.
    await loadSession().catch(() => undefined);
    if (isOffline()) return;
    if ((await sendSales(id, userId, others)) > 0) {
      await client.invalidateQueries({ queryKey: ["organization", id] });
    }
  }, [client, id, others, userId]);

  const needed = offline || waiting > 0;
  useEffect(() => {
    if (!needed) return;
    const run = () => void send().catch(() => undefined);
    run();
    const timer = setInterval(run, CHECK_MS);
    window.addEventListener("online", run);
    return () => {
      clearInterval(timer);
      window.removeEventListener("online", run);
    };
  }, [needed, send]);

  const sendNow = async () => {
    setBusy(true);
    try {
      await tryAgain(id);
      await send();
    } finally {
      setBusy(false);
    }
  };
  const [Icon, label] = offline
    ? [CloudOff, waiting ? `Offline · ${waiting} to send` : "Offline"]
    : problems
      ? [CloudUpload, `${problems} not accepted`]
      : waiting
        ? [CloudUpload, `${waiting} to send`]
        : [CloudCheck, ""];
  return (
    <>
      <Button
        variant="ghost"
        size="sm"
        aria-label={`Connection: ${label || "everything is sent"}`}
        onClick={() => setOpen(true)}
      >
        <Icon className="size-4.5" aria-hidden />
        {label && <Badge tone={problems ? "danger" : "warning"}>{label}</Badge>}
      </Button>
      <span role="status" className="sr-only">
        {offline ? "No connection" : ""}
      </span>
      <Dialog open={open} onOpenChange={setOpen} title="Sales made without a connection" size="lg">
        <div className="space-y-4">
          <Notice tone={offline ? "warning" : "good"}>
            {offline
              ? `No connection. ${sinceText(settings.timezone)}Sales are saved on this device and sent when it is back.`
              : waiting
                ? "Connected. Waiting sales are being sent."
                : "Connected. Everything is sent."}
          </Notice>
          <p className="text-sm text-muted">
            {ready
              ? `This device can sell at ${branch.name} without a connection. Its list of items is from ${formatDateTime(new Date(ready).toISOString(), settings.timezone)}.`
              : "To sell from this device without a connection, first open the till on it while connected."}
          </p>
          <DataTable
            label="Sales made without a connection"
            rows={sales}
            rowKey={(sale) => sale.key}
            empty="None on this device"
            columns={[
              {
                header: "Receipt",
                cell: (sale) => (
                  <>
                    <p>{sale.body.number}</p>
                    {sale.savedAs && <p className="text-muted">Saved as {sale.savedAs}</p>}
                    {sale.status !== "sent" && sale.message && (
                      <p className="text-danger">{sale.message}</p>
                    )}
                    {sale.userId !== userId && <p className="text-muted">By {sale.userName}</p>}
                  </>
                ),
              },
              {
                header: "When",
                secondary: true,
                cell: (sale) =>
                  formatDateTime(new Date(sale.createdAt).toISOString(), settings.timezone),
              },
              {
                header: "Total",
                align: "right",
                cell: (sale) => formatMoney(sale.receipt.total, settings.currency),
              },
              { header: "Status", cell: (sale) => STATUS[sale.status] },
            ]}
          />
          {waiting + problems > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="max-w-sm text-sm text-muted">
                Do not clear this browser&apos;s data until they are sent. A sale made by someone
                else is sent when they or a manager signs in here.
              </p>
              <Button busy={busy} onClick={() => void sendNow()}>
                Send now
              </Button>
            </div>
          )}
        </div>
      </Dialog>
    </>
  );
}

const STATUS: Record<QueuedSale["status"], React.ReactNode> = {
  waiting: <Badge tone="warning">Waiting</Badge>,
  problem: <Badge tone="danger">Not accepted</Badge>,
  sent: <Badge tone="good">Sent</Badge>,
};

function sinceText(timeZone: string): string {
  const last = lastContact();
  return last ? `Last connected ${formatDateTime(last.toISOString(), timeZone)}. ` : "";
}
