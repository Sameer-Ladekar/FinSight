// The left sidebar: a "New chat" button, the list of past chats (newest first), and who is logged in.

import Link from "next/link";

import type { User } from "@/lib/api";
import type { Chat } from "@/lib/types";

type Props = {
  chats: Chat[];
  activeId: string | null;      // the chat that's open right now
  onNew: () => void;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  user: User | null;            // null = logged out
  onSignIn: () => void;
  onSignOut: () => void;
};

export default function Sidebar({ chats, activeId, onNew, onOpen, onDelete, user, onSignIn, onSignOut }: Props) {
  const sorted = [...chats].sort((a, b) => b.updatedAt - a.updatedAt);

  return (
    <div className="flex h-full flex-col">
      <div className="p-3">
        <button
          onClick={onNew}
          className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm font-medium text-zinc-800 hover:bg-zinc-100"
        >
          + New chat
        </button>
      </div>

      <p className="px-4 pb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">Recent</p>

      {/* The list scrolls on its own if there are many chats */}
      <ul className="flex-1 overflow-y-auto px-2 pb-3">
        {sorted.length === 0 && <li className="px-2 py-1 text-sm text-zinc-400">No chats yet</li>}
        {sorted.map((chat) => (
          // "group" lets the delete button appear only when the mouse is over this row
          <li key={chat.id} className="group flex items-center">
            <button
              onClick={() => onOpen(chat.id)}
              title={chat.title}
              className={`min-w-0 flex-1 truncate rounded-md px-2 py-1.5 text-left text-sm ${
                chat.id === activeId ? "bg-zinc-200 font-medium text-zinc-900" : "text-zinc-700 hover:bg-zinc-100"
              }`}
            >
              {chat.title}
            </button>
            <button
              onClick={() => onDelete(chat.id)}
              aria-label={`Delete chat: ${chat.title}`}
              // Phones have no mouse to hover with, so the × is always visible there (md: = computers only)
              className="ml-1 rounded px-1.5 text-zinc-400 hover:text-red-600 focus:opacity-100 md:opacity-0 md:group-hover:opacity-100"
            >
              ×
            </button>
          </li>
        ))}
      </ul>

      {/* Bottom: who is logged in, or a sign-in button */}
      <div className="border-t border-zinc-200 px-3 py-3">
        {user ? (
          <div className="flex items-center gap-2">
            <Link href="/profile" className="min-w-0 flex-1 truncate rounded-md px-1 py-1 text-sm text-zinc-800 hover:bg-zinc-100">
              {user.name ?? user.email}
              <span className="block text-[11px] text-zinc-400">Chats saved to your account</span>
            </Link>
            <button onClick={onSignOut} className="shrink-0 rounded px-2 py-1 text-xs text-zinc-500 hover:bg-zinc-100">
              Sign out
            </button>
          </div>
        ) : (
          <>
            <button
              onClick={onSignIn}
              className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm font-medium text-zinc-800 hover:bg-zinc-100"
            >
              Sign in with Google
            </button>
            <p className="mt-2 text-center text-[11px] text-zinc-400">Chats are saved in this browser only.</p>
          </>
        )}
      </div>
    </div>
  );
}
