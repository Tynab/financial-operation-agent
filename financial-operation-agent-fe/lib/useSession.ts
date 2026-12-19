"use client";
import { useEffect, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import { getToken, getUser, type SessionUser } from "./api";

let cachedKey: string | undefined;
let cachedUser: SessionUser | null = null;

function snapshot(): SessionUser | null {
  const token = getToken();
  const user = token ? getUser() : null;
  const key = user ? `${token}|${user.email}|${user.role}|${user.name}` : "";
  if (key !== cachedKey) {
    cachedKey = key;
    cachedUser = user;
  }
  return cachedUser;
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

/**
 * The signed-in user from local storage. `undefined` while rendering on the
 * server, `null` when nobody is signed in (the hook then goes to /login).
 */
export function useSession(): SessionUser | null | undefined {
  const router = useRouter();
  const user = useSyncExternalStore(subscribe, snapshot, () => undefined);
  useEffect(() => {
    if (user === null) router.replace("/login");
  }, [user, router]);
  return user;
}
