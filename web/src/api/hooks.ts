import { type QueryKey, useInfiniteQuery } from "@tanstack/react-query";
import { useCallback, useState } from "react";

import { ApiError } from "./client";

export type Page<T> = { items: T[]; next_cursor: string | null };

/** A cursor-paged list (R1.11): the pages so far, joined, and a way to load the next. */
export function usePagedList<T>(
  queryKey: QueryKey,
  fetchPage: (cursor: string | undefined) => Promise<Page<T>>,
  enabled = true,
) {
  const query = useInfiniteQuery({
    queryKey,
    queryFn: ({ pageParam }) => fetchPage(pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled,
  });
  return { ...query, items: query.data?.pages.flatMap((p) => p.items) ?? [] };
}

/**
 * A random UUID (version 4). Built from `getRandomValues`, because `crypto.randomUUID`
 * exists only on https and localhost pages, and the app may be served over plain http.
 */
export function newIdempotencyKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/**
 * Whether a request used up its key. Once the server answered (success or a refusal), the
 * next submit is a new request and needs a new key: reusing it with a corrected body would
 * be refused as `idempotency_key_reused`. Only when no answer came (status 0) is the key
 * kept, so the retry is recognised and not applied twice.
 */
export function keyIsSpent(error: unknown): boolean {
  return !(error instanceof ApiError && error.status === 0);
}

/**
 * One `Idempotency-Key` per request (R1.8): a double click, or a retry after a lost answer,
 * sends the same key, so the API makes one change. Renew it when `keyIsSpent`.
 */
export function useIdempotencyKey(): [string, () => void] {
  const [key, setKey] = useState(newIdempotencyKey);
  const renew = useCallback(() => setKey(newIdempotencyKey()), []);
  return [key, renew];
}
