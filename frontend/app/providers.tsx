"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ToastProvider } from "@/components/ui/toast";
import { ApiError, isTemporary, setCsrfToken } from "@/lib/api";
import { SESSION_KEY } from "@/hooks/use-session";

function createClient(): QueryClient {
  const onError = (error: unknown) => {
    // The session ended elsewhere: go back to the sign-in screen.
    if (error instanceof ApiError && error.status === 401 && error.code === "not_authenticated") {
      setCsrfToken(null);
      client.setQueryData(SESSION_KEY, null);
    }
  };
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
    defaultOptions: {
      queries: {
        // Always try: the answer may be stored on this device.
        networkMode: "always",
        staleTime: 15_000,
        retry: (count, error) => count < 2 && isTemporary(error),
        retryDelay: (attempt) => Math.min(8000, 500 * 2 ** attempt) * (0.5 + Math.random() / 2),
      },
      mutations: { retry: false, networkMode: "always" },
    },
  });
  return client;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(createClient);
  return (
    <QueryClientProvider client={client}>
      <ToastProvider>{children}</ToastProvider>
    </QueryClientProvider>
  );
}
