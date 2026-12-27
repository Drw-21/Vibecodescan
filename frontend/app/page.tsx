"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { ErrorState, Loading } from "@/components/ui/feedback";
import { useSession } from "@/hooks/use-session";

/** Sends people to the right place: sign in, set up a business, or open the business. */
export default function Home() {
  const router = useRouter();
  const session = useSession();
  useEffect(() => {
    if (session.data === undefined) return;
    if (session.data === null) router.replace("/login");
    else {
      const first = session.data.organizations[0];
      router.replace(first ? `/o/${first.id}/dashboard` : "/organizations/new");
    }
  }, [router, session.data]);
  if (session.error) {
    return <ErrorState error={session.error} retry={() => void session.refetch()} />;
  }
  return <Loading />;
}
