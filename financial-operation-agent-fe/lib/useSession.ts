"use client";
import { useEffect, useSyncExternalStore } from "react";
import { usePathname, useRouter } from "next/navigation";
import { SESSION_EVENT, apiFetch, getToken, getUser, saveSession, type SessionUser } from "./api";

let cachedKey: string | undefined;
let cachedUser: SessionUser | null = null;
let refreshedThisPageLoad = false;

function snapshot(): SessionUser | null {
  const token = getToken();
  const user = token ? getUser() : null;
  const key = user ? `${token}|${JSON.stringify(user)}` : "";
  if (key !== cachedKey) {
    cachedKey = key;
    cachedUser = user;
  }
  return cachedUser;
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(SESSION_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(SESSION_EVENT, onChange);
  };
}

/**
 * The signed-in user. `undefined` while rendering on the server, `null` when nobody is
 * signed in (the hook then goes to /login). The role is re-read from the API once per
 * page load, so a role change by an admin shows up without signing out.
 */
export function useSession(): SessionUser | null | undefined {
  const router = useRouter();
  const pathname = usePathname();
  const user = useSyncExternalStore(subscribe, snapshot, () => undefined);

  useEffect(() => {
    if (user === null) router.replace("/login");
    if (user?.must_change_password && pathname !== "/account") router.replace("/account");
  }, [user, router, pathname]);

  useEffect(() => {
    if (!user || refreshedThisPageLoad) return;
    refreshedThisPageLoad = true;
    apiFetch<SessionUser>("/auth/me")
      .then((fresh) => saveSession(null, fresh))
      .catch(() => {
        refreshedThisPageLoad = false;
      });
  }, [user]);

  return user;
}
