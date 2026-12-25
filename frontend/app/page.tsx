"use client"; // this page reacts to typing and clicks, so it runs in the browser

import { signIn, signOut } from "next-auth/react";
import { useEffect, useRef, useState } from "react";

import Sidebar from "@/components/Sidebar";
import TurnView from "@/components/Turn";
import { authHeaders, deleteServerChat, getLogin, loadServerChats, type User } from "@/lib/api";
import { loadChats, saveChats } from "@/lib/chats";
import { API, newId, type Chat, type Result, type Turn } from "@/lib/types";

const EXAMPLES = [
  "What was TCS revenue in Q2 FY27?",
  "Did TCS revenue grow from Q1 to Q2 FY27?",
  "Which company had the highest revenue in Q2 FY27?",
];

export default function Home() {
  const [chats, setChats] = useState<Chat[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null); // null = a new, empty chat
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);              // a question is running right now
  const [loaded, setLoaded] = useState(false);          // have we read the saved chats yet?
  const [user, setUser] = useState<User | null>(null);  // who is logged in (null = nobody)
  const [sidebarOpen, setSidebarOpen] = useState(false); // phones only: is the sidebar showing?
  const bottomRef = useRef<HTMLDivElement>(null);

  // 1. When the page opens: are we logged in?
  //    - yes: load the chats from the database (through the API)
  //    - no:  load the chats saved in this browser (localStorage only exists in the browser, so this must
  //           wait until the page is running there)
  useEffect(() => {
    async function start() {
      const login = await getLogin();
      if (login.user) {
        setUser(login.user);
        try {
          setChats(await loadServerChats());
        } catch {
          setChats([]); // the API is down: start empty rather than showing someone else's browser chats
        }
      } else {
        setChats(loadChats());
      }
      setLoaded(true);
    }
    start();
  }, []);

  // 2. Logged out: whenever the chats change, save them in the browser again.
  //    (Logged in, the API saves each question itself, so there's nothing to do here.)
  useEffect(() => {
    if (loaded && !user) saveChats(chats);
  }, [chats, loaded, user]);

  const activeChat = chats.find((chat) => chat.id === activeId) ?? null;

  // 3. Scroll down to the newest message whenever the open chat changes.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeChat]);

  // Change one turn of one chat. `change` gets the old turn and returns the new one.
  function updateTurn(chatId: string, turnId: string, change: (turn: Turn) => Turn) {
    setChats((old) =>
      old.map((chat) =>
        chat.id !== chatId
          ? chat
          : { ...chat, updatedAt: Date.now(), turns: chat.turns.map((t) => (t.id === turnId ? change(t) : t)) },
      ),
    );
  }

  // Called once for every event the API sends. `data` is the parsed JSON; its shape depends on the event.
  function handleEvent(chatId: string, turnId: string, event: string, data: { node: string; message: string } & Result) {
    if (event === "step") {
      updateTurn(chatId, turnId, (turn) => {
        // A step of a NEW kind means everything before it has finished.
        // (Several "researcher" steps run at the same time, so they stay open together.)
        const last = turn.steps[turn.steps.length - 1];
        const steps = last && last.node !== data.node ? turn.steps.map((s) => ({ ...s, done: true })) : turn.steps;
        return { ...turn, steps: [...steps, { node: data.node, message: data.message, done: false }] };
      });
    } else if (event === "answer") {
      updateTurn(chatId, turnId, (turn) => ({ ...turn, steps: turn.steps.map((s) => ({ ...s, done: true })), result: data }));
    } else if (event === "error") {
      updateTurn(chatId, turnId, (turn) => ({ ...turn, error: data.message }));
    }
  }

  async function ask(text: string) {
    const q = text.trim();
    if (!q || busy) return;

    // Use the open chat, or start a new one titled with the question.
    const chatId = activeId ?? newId();
    const turnId = newId();
    const turn: Turn = { id: turnId, question: q, steps: [], result: null, error: "", loading: true };
    setChats((old) =>
      activeId
        ? old.map((chat) => (chat.id === chatId ? { ...chat, updatedAt: Date.now(), turns: [...chat.turns, turn] } : chat))
        : [...old, { id: chatId, title: q.length > 50 ? q.slice(0, 50) + "..." : q, updatedAt: Date.now(), turns: [turn] }],
    );
    setActiveId(chatId);
    setQuestion("");
    setBusy(true);

    const fail = (message: string) => updateTurn(chatId, turnId, (t) => ({ ...t, error: message }));

    // Without the API address we can't ask anything: say so clearly instead of failing mysteriously.
    if (!API) {
      fail("The API address isn't set. Add NEXT_PUBLIC_API_URL (see DEPLOY.md) and rebuild the site.");
      updateTurn(chatId, turnId, (t) => ({ ...t, loading: false }));
      setBusy(false);
      return;
    }

    try {
      // EventSource can only do GET, and our endpoint needs a POST with the question,
      // so we use fetch() and read the response bit by bit as it arrives.
      const response = await fetch(`${API}/ask/stream`, {
        method: "POST",
        // Logged in: send the pass and the chat id, so the API saves this question in that chat.
        headers: { "Content-Type": "application/json", ...(await authHeaders()) },
        body: JSON.stringify(user ? { question: q, chat_id: chatId } : { question: q }),
      });

      // 422 = FastAPI rejected the request, e.g. the question is too short (min 5) or too long (max 300)
      if (response.status === 422) {
        const body = await response.json();
        fail("Please check your question: " + (body.detail?.[0]?.msg ?? "it isn't valid."));
        return;
      }
      // 429 = too many questions in a short time (the API's rate limit). Its message says how long to wait.
      if (response.status === 429) {
        const body = await response.json();
        fail(body.detail ?? "Too many questions. Please wait a minute and try again.");
        return;
      }
      if (!response.ok || !response.body) {
        fail(`Something went wrong (error ${response.status}). Please try again.`);
        return;
      }

      // Read the stream. Each event is a block of lines ending with a blank line:
      //   event: step
      //   data: {"node": "retrieve", "message": "Searching the filings..."}
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // Cut off every COMPLETE block; keep any half-received block in the buffer for next time.
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";

        for (const block of blocks) {
          let event = "message";
          let data = "";
          for (const line of block.split("\n")) {
            if (line.startsWith("event:")) event = line.slice(6).trim();
            if (line.startsWith("data:")) data += line.slice(5).trim();
          }
          if (data) handleEvent(chatId, turnId, event, JSON.parse(data));
        }
      }
    } catch {
      fail(`Can't reach the FinSight API at ${API}. Is it running?`);
    } finally {
      updateTurn(chatId, turnId, (t) => ({ ...t, loading: false }));
      setBusy(false);
    }
  }

  function newChat() {
    setActiveId(null);
    setSidebarOpen(false);
  }

  function openChat(id: string) {
    setActiveId(id);
    setSidebarOpen(false);
  }

  function deleteChat(id: string) {
    const chat = chats.find((c) => c.id === id);
    if (!window.confirm(`Delete the chat "${chat?.title}"? This can't be undone.`)) return;
    setChats((old) => old.filter((c) => c.id !== id));
    // Logged in: delete it from the database too. (A chat that was never saved isn't there: that's fine.)
    if (user) deleteServerChat(id).catch(() => {});
    if (id === activeId) setActiveId(null);
  }

  const sidebar = (
    <Sidebar
      chats={chats}
      activeId={activeId}
      onNew={newChat}
      onOpen={openChat}
      onDelete={deleteChat}
      user={user}
      onSignIn={() => signIn("google")} // goes to Google's sign-in page, then comes back here
      onSignOut={() => signOut()}
    />
  );

  return (
    <div className="flex h-dvh w-full">
      {/* Sidebar on computers: always visible on the left */}
      <aside className="hidden w-64 shrink-0 border-r border-zinc-200 bg-zinc-50 md:block">{sidebar}</aside>

      {/* Sidebar on phones: slides over the page when the ☰ button is pressed */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-20 md:hidden">
          <div className="absolute inset-0 bg-black/30" onClick={() => setSidebarOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-zinc-50 shadow-xl">{sidebar}</aside>
        </div>
      )}

      {/* The chat itself */}
      <main className="flex min-w-0 flex-1 flex-col">
        {/* Top bar on phones: the menu button */}
        <div className="flex items-center gap-2 border-b border-zinc-200 px-3 py-2 md:hidden">
          <button onClick={() => setSidebarOpen(true)} aria-label="Open chat history" className="rounded px-2 py-1 text-lg">
            ☰
          </button>
          <span className="font-semibold text-zinc-900">FinSight</span>
        </div>

        {/* Messages (this part scrolls) */}
        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-2xl space-y-8 px-4 py-8">
            {activeChat ? (
              activeChat.turns.map((turn) => <TurnView key={turn.id} turn={turn} />)
            ) : (
              // A new chat: the welcome screen
              <div className="pt-10 sm:pt-20">
                <h1 className="text-3xl font-semibold tracking-tight text-zinc-900">FinSight</h1>
                <p className="mt-2 text-sm text-zinc-600">
                  Cited answers from official filings of TCS, Infosys, Wipro, HCLTech and Tech Mahindra. Research only,
                  not investment advice.
                </p>
                <div className="mt-6 flex flex-wrap gap-2">
                  {EXAMPLES.map((example) => (
                    <button
                      key={example}
                      onClick={() => ask(example)}
                      disabled={busy}
                      className="rounded-full border border-zinc-200 bg-white px-3 py-1 text-xs text-zinc-700 hover:bg-zinc-100 disabled:opacity-50"
                    >
                      {example}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Question box at the bottom. A <form> means pressing Enter also asks. */}
        <div className="border-t border-zinc-200 bg-white">
          <form
            className="mx-auto flex w-full max-w-2xl gap-2 px-4 py-3"
            onSubmit={(e) => {
              e.preventDefault(); // stop the browser from reloading the page
              ask(question);
            }}
          >
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about revenue, profit, margins..."
              className="min-w-0 flex-1 rounded-lg border border-zinc-300 bg-white px-3 py-2 text-zinc-900 outline-none focus:border-zinc-500"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-zinc-900 px-4 py-2 font-medium text-white hover:bg-zinc-700 disabled:opacity-50"
            >
              {busy ? "Asking..." : "Ask"}
            </button>
          </form>
          <p className="pb-2 text-center text-[11px] text-zinc-400">
            Each question is answered on its own from the filings. Research only, not investment advice.
          </p>
        </div>
      </main>
    </div>
  );
}
