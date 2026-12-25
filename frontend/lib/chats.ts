// Saving chats in the browser's localStorage: a small key -> text store that survives page refreshes.
// It lives only in THIS browser on THIS computer. (When we add login, chats move to the database.)

import type { Chat } from "@/lib/types";

const KEY = "finsight-chats";

export function loadChats(): Chat[] {
  try {
    const chats: Chat[] = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    // If the page was closed while a question was running, that answer will never arrive: stop the spinner.
    return chats.map((chat) => ({
      ...chat,
      turns: chat.turns.map((turn) =>
        turn.loading ? { ...turn, loading: false, error: turn.error || "This question was interrupted. Please ask again." } : turn,
      ),
    }));
  } catch {
    return []; // nothing saved yet, or the saved text is broken: start empty
  }
}

export function saveChats(chats: Chat[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(chats));
  } catch {
    // The browser's storage is full or turned off: the chats just won't be remembered.
  }
}
