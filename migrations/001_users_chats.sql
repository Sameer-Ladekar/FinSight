-- Migration 001: tables for logged-in users and their saved chats.
-- Run it with:   uv run python -m finsight.db migrate migrations/001_users_chats.sql
-- Safe to run more than once: IF NOT EXISTS skips anything that's already there.
-- It only ADDS tables; it never drops or changes existing ones.

-- One row per person who has signed in (with Google).
CREATE TABLE IF NOT EXISTS users (
    id          SERIAL PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE,              -- from Google; how we recognise the same person next time
    name        TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per conversation (what the sidebar lists).
CREATE TABLE IF NOT EXISTS chats (
    id          TEXT PRIMARY KEY,                  -- made by the website, e.g. "k3j9x2ab"
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,   -- whose chat it is
    title       TEXT NOT NULL,                     -- the first question, shortened
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now() -- the newest chat goes on top
);
CREATE INDEX IF NOT EXISTS chats_user_id_idx ON chats (user_id);

-- One row per question asked in a chat, with the full answer FinSight sent back.
CREATE TABLE IF NOT EXISTS messages (
    id          SERIAL PRIMARY KEY,
    chat_id     TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,     -- deleting a chat deletes its messages
    question    TEXT NOT NULL,
    result      JSONB,                             -- the answer, citations and table (NULL if it failed)
    error       TEXT,                              -- the error message shown instead, if it failed
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_chat_id_idx ON messages (chat_id);
