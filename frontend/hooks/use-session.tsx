"use client";

import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { ApiError, callAccount, setCsrfToken } from "@/lib/api";

export const SESSION_KEY = ["session"] as const;

export async function loadSession() {
  try {
    const me = await callAccount("get", "/auth/me");
    setCsrfToken(me.csrf_token);
    return me;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      setCsrfToken(null);
      return null;
    }
    throw error;
  }
}

export type Session = NonNullable<Awaited<ReturnType<typeof loadSession>>>;

/** `data` is null when nobody is signed in, and undefined while loading. */
export function useSession() {
  return useQuery({ queryKey: SESSION_KEY, queryFn: loadSession, staleTime: 5 * 60_000 });
}

/** Forgets everything loaded for the previous person, but keeps the session itself watched. */
function forgetData(client: QueryClient) {
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== SESSION_KEY[0] });
}

export function useSignedIn() {
  const client = useQueryClient();
  return useCallback(
    (me: Session) => {
      forgetData(client);
      setCsrfToken(me.csrf_token);
      client.setQueryData(SESSION_KEY, me);
    },
    [client],
  );
}

export function useSignOut() {
  const client = useQueryClient();
  return useCallback(async () => {
    await callAccount("post", "/auth/logout");
    forgetData(client);
    setCsrfToken(null);
    client.setQueryData(SESSION_KEY, null);
  }, [client]);
}
