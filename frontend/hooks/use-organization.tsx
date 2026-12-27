"use client";

import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { ErrorState, Loading, Notice } from "@/components/ui/feedback";
import {
  call,
  callOrg,
  type CallOptions,
  type OrgBody,
  type OrgPath,
  type OrgQuery,
  type OrgResult,
} from "@/lib/api";
import { kept } from "@/lib/offline/kept";

type Settings = OrgResult<"get", "/settings">;
type Branch = OrgResult<"get", "/branches">[number];
type Access = OrgResult<"get", "/me">;

interface Organization {
  id: string;
  settings: Settings;
  access: Access;
  branches: Branch[];
  /** The branch chosen in the top bar. */
  branch: Branch;
  chooseBranch: (id: string) => void;
  can: (permission: string) => boolean;
}

const OrganizationContext = createContext<Organization | null>(null);

function readStored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function OrganizationProvider({ id, children }: { id: string; children: ReactNode }) {
  const settings = useQuery({
    queryKey: ["organization", id, "/settings"],
    queryFn: () => kept(`${id}/settings`, () => callOrg("get", id, "/settings")),
  });
  const access = useQuery({
    queryKey: ["organization", id, "/me"],
    queryFn: () => kept(`${id}/me`, () => callOrg("get", id, "/me")),
  });
  const branches = useQuery({
    queryKey: ["organization", id, "/branches"],
    queryFn: () => kept(`${id}/branches`, () => callOrg("get", id, "/branches")),
  });
  const storageKey = `businessos.branch.${id}`;
  const [chosen, setChosen] = useState<string | null>(null);

  const value = useMemo<Organization | null>(() => {
    if (!settings.data || !access.data || !branches.data) return null;
    const open = branches.data.filter((branch) => branch.is_active);
    const wanted = chosen ?? readStored(storageKey);
    const branch = open.find((item) => item.id === wanted) ?? open[0];
    if (!branch) return null;
    const permissions = new Set(access.data.permissions);
    return {
      id,
      settings: settings.data,
      access: access.data,
      branches: open,
      branch,
      can: (permission) => permissions.has(permission),
      chooseBranch: (branchId) => {
        setChosen(branchId);
        try {
          localStorage.setItem(storageKey, branchId);
        } catch {
          // The choice still applies until the page is closed.
        }
      },
    };
  }, [id, settings.data, access.data, branches.data, chosen, storageKey]);

  const failed = [settings, access, branches].find((query) => query.error && !query.data);
  if (failed) return <ErrorState error={failed.error} retry={() => void failed.refetch()} />;
  if (!value && branches.data) {
    return (
      <Notice tone="warning" title="No open branch">
        You are not assigned to an open branch. Ask the owner to give you access.
      </Notice>
    );
  }
  if (!value) return <Loading label="Opening your business" />;
  return <OrganizationContext.Provider value={value}>{children}</OrganizationContext.Provider>;
}

export function useOrganization(): Organization {
  const organization = useContext(OrganizationContext);
  if (!organization) throw new Error("useOrganization needs an OrganizationProvider");
  return organization;
}

/** What the till has to know to open without a connection, besides the items. */
const NEEDED_OFFLINE = new Set<string>([
  "/devices",
  "/devices/{device_id}/shift",
  "/pharmacy/restrictions",
]);

type GetOptions<Path extends string> = Pick<CallOptions, "path"> & { query?: OrgQuery<Path> };

/** Loads something that belongs to the current organization. */
export function useOrgGet<Path extends OrgPath<"get">>(
  path: Path,
  options: GetOptions<Path> = {},
  settings: Pick<
    UseQueryOptions<OrgResult<"get", Path>>,
    "enabled" | "staleTime" | "refetchInterval" | "placeholderData"
  > = {},
) {
  const { id } = useOrganization();
  return useQuery<OrgResult<"get", Path>>({
    queryKey: ["organization", id, path, options],
    queryFn: ({ signal }) => {
      const load = () =>
        callOrg("get", id, path, { path: options.path, query: options.query ?? {}, signal });
      return NEEDED_OFFLINE.has(path)
        ? kept(`${id}${path}${JSON.stringify(options.path ?? {})}`, load)
        : load();
    },
    ...settings,
  });
}

type PagePath = {
  [Path in OrgPath<"get">]: OrgResult<"get", Path> extends { items: unknown[] } ? Path : never;
}[OrgPath<"get">];
type ItemOf<Path extends OrgPath<"get">> =
  OrgResult<"get", Path> extends { items: (infer Item)[] } ? Item : never;

/** Loads a long list one page at a time. */
export function useOrgList<Path extends PagePath>(path: Path, options: GetOptions<Path> = {}) {
  const { id } = useOrganization();
  const query = useInfiniteQuery({
    queryKey: ["organization", id, path, "pages", options],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      call<{ items: ItemOf<Path>[]; next_cursor?: string | null }>(
        "get",
        `/api/v1/organizations/{organization_id}${path}`,
        {
          path: { ...options.path, organization_id: id },
          query: { ...(options.query as object | undefined), cursor: pageParam },
          signal,
        },
      ),
    getNextPageParam: (page) => page.next_cursor ?? null,
  });
  return {
    rows: query.data?.pages.flatMap((page) => page.items),
    error: query.error,
    retry: () => void query.refetch(),
    loadMore: {
      hasMore: query.hasNextPage,
      busy: query.isFetchingNextPage,
      load: () => void query.fetchNextPage(),
    },
  };
}

type WriteMethod = "post" | "put" | "patch" | "delete";
export type WriteInput<M extends WriteMethod, Path extends OrgPath<M>> = Pick<
  CallOptions,
  "path" | "key" | "timeout"
> & { body?: OrgBody<M, Path> };

/** Changes something, then refreshes what is on screen. */
export function useOrgWrite<M extends WriteMethod, Path extends OrgPath<M>>(method: M, path: Path) {
  const { id } = useOrganization();
  const client = useQueryClient();
  return useMutation<OrgResult<M, Path>, Error, WriteInput<M, Path>>({
    mutationFn: (input) => callOrg(method, id, path, input),
    onSuccess: () => client.invalidateQueries({ queryKey: ["organization", id] }),
  });
}
