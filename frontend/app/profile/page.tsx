"use client"; // this page reacts to clicks, so it runs in the browser

// /profile: who you are, how much you've used FinSight, and a button to delete all your chats.

import Link from "next/link";
import { signIn } from "next-auth/react";
import { useEffect, useState } from "react";

import { deleteAllServerChats, getLogin, getProfile, type Profile, type User } from "@/lib/api";

export default function ProfilePage() {
  const [user, setUser] = useState<User | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [status, setStatus] = useState<"loading" | "logged-out" | "ready" | "error">("loading");
  const [message, setMessage] = useState("");

  // When the page opens: are we logged in? If yes, ask the API for our numbers.
  useEffect(() => {
    async function start() {
      const login = await getLogin();
      if (!login.user) {
        setStatus("logged-out");
        return;
      }
      setUser(login.user);
      try {
        setProfile(await getProfile());
        setStatus("ready");
      } catch {
        setStatus("error");
      }
    }
    start();
  }, []);

  async function deleteAll() {
    if (!window.confirm("Delete ALL your chats? This can't be undone.")) return;
    try {
      const { deleted } = await deleteAllServerChats();
      setMessage(`Deleted ${deleted} chat${deleted === 1 ? "" : "s"}.`);
      setProfile(await getProfile()); // show the new (zero) counts
    } catch {
      setMessage("Couldn't delete your chats. Please try again.");
    }
  }

  return (
    <main className="mx-auto w-full max-w-md px-4 py-12">
      <Link href="/" className="text-sm text-sky-700 hover:underline">
        ← Back to FinSight
      </Link>
      <h1 className="mt-4 text-2xl font-semibold text-zinc-900">Your profile</h1>

      {status === "loading" && <p className="mt-6 text-sm text-zinc-500">Loading...</p>}

      {status === "logged-out" && (
        <div className="mt-6">
          <p className="text-sm text-zinc-600">You&apos;re not signed in.</p>
          <button
            onClick={() => signIn("google", { redirectTo: "/profile" })}
            className="mt-3 rounded-lg bg-zinc-900 px-4 py-2 text-sm font-medium text-white hover:bg-zinc-700"
          >
            Sign in with Google
          </button>
        </div>
      )}

      {status === "error" && <p className="mt-6 text-sm text-red-700">Couldn&apos;t load your profile. Is the API running?</p>}

      {status === "ready" && profile && (
        <div className="mt-6 rounded-xl border border-zinc-200 bg-white p-5 shadow-sm">
          <dl className="space-y-3 text-sm">
            <div>
              <dt className="text-zinc-500">Name</dt>
              <dd className="text-zinc-900">{profile.name ?? user?.name ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-zinc-500">Email</dt>
              <dd className="text-zinc-900">{profile.email}</dd>
            </div>
            <div>
              <dt className="text-zinc-500">Member since</dt>
              <dd className="text-zinc-900">{profile.member_since}</dd>
            </div>
            <div className="flex gap-8">
              <div>
                <dt className="text-zinc-500">Questions asked</dt>
                <dd className="text-2xl font-semibold text-zinc-900">{profile.questions}</dd>
              </div>
              <div>
                <dt className="text-zinc-500">Chats</dt>
                <dd className="text-2xl font-semibold text-zinc-900">{profile.chats}</dd>
              </div>
            </div>
          </dl>

          <button
            onClick={deleteAll}
            disabled={profile.chats === 0}
            className="mt-6 w-full rounded-lg border border-red-200 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-40"
          >
            Delete my chats
          </button>
          {message && <p className="mt-2 text-center text-xs text-zinc-500">{message}</p>}
        </div>
      )}
    </main>
  );
}
