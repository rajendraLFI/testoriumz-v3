import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo } from "react";

import { ApiError, onUnauthorized, success } from "../api/client";
import { logoutApiAuthLogoutPost, meApiMeGet } from "../api/generated/auth/auth";
import type { MeOut } from "../api/generated/model";
import { labelFor } from "./roles";

const ME_KEY = ["/api/me"] as const;

type Auth = {
  /** `undefined` while loading, `null` when signed out. */
  user: MeOut | null | undefined;
  can: (capability: string) => boolean;
  /** The display label of a role, from the API's `role_labels`. */
  roleLabel: (role: string) => string;
  signedIn: (user: MeOut) => void;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<Auth | null>(null);

async function loadMe(): Promise<MeOut | null> {
  try {
    return success(await meApiMeGet());
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ME_KEY, queryFn: loadMe, retry: false, staleTime: Infinity });

  // A 401 from any call means the session ended: forget the user; the guards then show
  // the sign-in page.
  useEffect(() => {
    onUnauthorized(() => queryClient.setQueryData(ME_KEY, null));
    return () => onUnauthorized(null);
  }, [queryClient]);

  const signedIn = useCallback(
    (user: MeOut) => {
      // Nothing from an earlier user stays in the cache. The `me` query itself stays: the
      // provider watches it, and a removed query would no longer reach its watcher.
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
      queryClient.setQueryData(ME_KEY, user);
    },
    [queryClient],
  );

  const signOut = useCallback(async () => {
    try {
      await logoutApiAuthLogoutPost();
    } finally {
      queryClient.setQueryData(ME_KEY, null);
    }
  }, [queryClient]);

  const user = me.isError ? null : me.data;
  const value = useMemo<Auth>(() => {
    const capabilities = new Set(user?.capabilities ?? []);
    return {
      user,
      can: (c) => capabilities.has(c),
      roleLabel: (role) => labelFor(user?.role_labels, role),
      signedIn,
      signOut,
    };
  }, [user, signedIn, signOut]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}
