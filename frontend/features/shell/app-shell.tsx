"use client";

import { LogOut, Menu } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorState, Loading } from "@/components/ui/feedback";
import { controlClass } from "@/components/ui/field";
import { useToast } from "@/components/ui/toast";
import { OrganizationProvider, useOrganization } from "@/hooks/use-organization";
import { useSession, useSignOut, type Session } from "@/hooks/use-session";
import { cn } from "@/lib/cn";
import { NAVIGATION } from "./navigation";
import { SyncStatus } from "@/features/offline/sync-status";
import { unsent } from "@/lib/offline/sales";

export function AppShell({
  organizationId,
  children,
}: {
  organizationId: string;
  children: ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const session = useSession();
  useEffect(() => {
    if (session.data === null) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [router, pathname, session.data]);

  if (session.error && !session.data) {
    return <ErrorState error={session.error} retry={() => void session.refetch()} />;
  }
  if (!session.data) return <Loading />;
  return (
    <OrganizationProvider key={organizationId} id={organizationId}>
      <Frame session={session.data}>{children}</Frame>
    </OrganizationProvider>
  );
}

function Frame({ session, children }: { session: Session; children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[15rem_1fr]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:bg-surface focus:p-2"
      >
        Skip to the page
      </a>
      <aside className="hidden border-r border-line bg-surface lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col">
        <p className="px-5 py-4 text-lg font-bold tracking-tight text-brand">BusinessOS</p>
        <Navigation />
      </aside>
      <div className="flex min-w-0 flex-col">
        <TopBar session={session} openMenu={() => setMenuOpen(true)} />
        <main id="main" className="w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
      <Dialog open={menuOpen} onOpenChange={setMenuOpen} title="Menu">
        <Navigation onChoose={() => setMenuOpen(false)} />
      </Dialog>
    </div>
  );
}

function Navigation({ onChoose }: { onChoose?: () => void }) {
  const { id, can, settings } = useOrganization();
  const pathname = usePathname();
  const items = NAVIGATION.filter(
    (item) =>
      (item.anyOf.length === 0 || item.anyOf.some(can)) &&
      (!item.pharmacyOnly || settings.pharmacy_enabled),
  );
  return (
    <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 pb-4">
      <ul className="space-y-0.5">
        {items.map(({ label, path, icon: Icon }) => {
          const href = `/o/${id}/${path}`;
          const current = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <li key={path}>
              <Link
                href={href}
                onClick={onChoose}
                aria-current={current ? "page" : undefined}
                className={cn(
                  "flex items-center gap-3 rounded-control px-3 py-2.5 text-sm",
                  current ? "bg-brand-soft font-semibold text-brand-strong" : "hover:bg-black/5",
                )}
              >
                <Icon className="size-4.5" aria-hidden />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function TopBar({ session, openMenu }: { session: Session; openMenu: () => void }) {
  const router = useRouter();
  const notify = useToast();
  const signOut = useSignOut();
  const { id, settings, branch, branches, chooseBranch, can } = useOrganization();
  const [leaving, setLeaving] = useState(0);
  const leave = () => signOut().catch((error: Error) => notify(error.message, "error"));
  const askToLeave = async () => {
    const waiting = await unsent()
      .count()
      .catch(() => 0);
    if (waiting > 0) setLeaving(waiting);
    else await leave();
  };
  const pickerClass = cn(controlClass, "h-9 w-auto min-w-0 max-w-44 truncate pr-7");
  return (
    <header className="sticky top-0 z-30 flex items-center gap-2 border-b border-line bg-surface px-4 py-2.5 sm:px-6 lg:px-8">
      <Button
        variant="ghost"
        size="icon"
        className="-ml-2 lg:hidden"
        aria-label="Open menu"
        onClick={openMenu}
      >
        <Menu className="size-5" aria-hidden />
      </Button>
      {session.organizations.length > 1 ? (
        <select
          aria-label="Business"
          className={cn(pickerClass, "font-semibold")}
          value={id}
          onChange={(event) => router.push(`/o/${event.target.value}/dashboard`)}
        >
          {session.organizations.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>
      ) : (
        <p className="min-w-0 truncate font-semibold">{settings.name}</p>
      )}
      {branches.length > 1 ? (
        <select
          aria-label="Branch"
          className={pickerClass}
          value={branch.id}
          onChange={(event) => chooseBranch(event.target.value)}
        >
          {branches.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>
      ) : (
        <p className="hidden truncate text-sm text-muted sm:block">{branch.name}</p>
      )}
      <div className="ml-auto flex items-center gap-1">
        {can("sales.create") && <SyncStatus session={session} />}
        <span className="hidden max-w-40 truncate text-sm text-muted md:block">
          {session.user.full_name}
        </span>
        <Button variant="ghost" size="icon" aria-label="Sign out" onClick={() => void askToLeave()}>
          <LogOut className="size-4.5" aria-hidden />
        </Button>
      </div>
      <Dialog
        open={leaving > 0}
        onOpenChange={(open) => !open && setLeaving(0)}
        title="Some sales are not sent yet"
      >
        <p>
          {leaving === 1 ? "1 sale is" : `${leaving} sales are`} only on this device. They stay here
          after you sign out, and are sent the next time you or a manager signs in on this device.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setLeaving(0)}>
            Stay
          </Button>
          <Button onClick={() => void leave()}>Sign out anyway</Button>
        </div>
      </Dialog>
    </header>
  );
}
