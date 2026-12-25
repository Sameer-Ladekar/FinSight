"""
Logged-in users and their saved chats.

How login works (the short version):
  1. The website (Next.js + Auth.js) signs people in with Google.
  2. When it calls this API, it sends a short "pass" in the Authorization header:
         Authorization: Bearer <JWT>
     A JWT is a small piece of text with 3 parts: header.payload.signature.
     The payload says who the user is, e.g. {"sub": "sameer@example.com", "name": "Sameer", "exp": ...}.
     The signature is made with AUTH_API_SECRET, which only the website and this API know.
  3. We check the signature with the same secret (PyJWT does the maths). If someone changed even one
     letter of the payload, the signature no longer matches and we reject it. "exp" makes it expire.

Every query below has "WHERE user_id = ..." so people can only ever see or delete their OWN chats.
"""

import jwt  # PyJWT
from fastapi import Header, HTTPException
from psycopg.types.json import Jsonb

from finsight.config import Settings
from finsight.db import connect

# Who signs the pass and who it's for. The website uses the same two names (frontend/app/api/token/route.ts).
ISSUER = "finsight-web"
AUDIENCE = "finsight-api"


# ---------------------------------------------------------------------------
# Who is calling?
# ---------------------------------------------------------------------------
def read_token(token):
    # Check the JWT and return {"email", "name"}, or None if it's missing, fake or expired.
    secret = Settings().auth_api_secret
    if not token or secret is None:
        return None
    try:
        claims = jwt.decode(
            token,
            secret.get_secret_value(),
            algorithms=["HS256"],          # only accept the one method we use (never "none")
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError:          # wrong signature, expired, wrong audience...
        return None
    return {"email": claims["sub"], "name": claims.get("name")}


def optional_user(authorization: str | None = Header(default=None)):
    # For endpoints that work for everyone (like /ask/stream): returns the user, or None if logged out.
    # FastAPI fills `authorization` from the request's "Authorization" header.
    if not authorization or not authorization.startswith("Bearer "):
        return None
    return read_token(authorization.removeprefix("Bearer ").strip())


def required_user(authorization: str | None = Header(default=None)):
    # For endpoints that only make sense when logged in (like /chats): 401 if not.
    user = optional_user(authorization)
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in.")
    return user


# ---------------------------------------------------------------------------
# The database part
# ---------------------------------------------------------------------------
def user_id(conn, user):
    # Find the user's row by email, or create it the first time we see them. Returns their id.
    row = conn.execute(
        "INSERT INTO users (email, name) VALUES (%s, %s) "
        "ON CONFLICT (email) DO UPDATE SET name = COALESCE(EXCLUDED.name, users.name) "   # keep the name up to date
        "RETURNING id",
        (user["email"], user["name"]),
    ).fetchone()
    return row[0]


def short_title(question):
    return question if len(question) <= 50 else question[:50] + "..."


def create_chat(conn, owner_id, chat_id, title):
    # Make the chat if it's new. Returns False if this id already belongs to SOMEONE ELSE.
    conn.execute(
        "INSERT INTO chats (id, user_id, title) VALUES (%s, %s, %s) ON CONFLICT (id) DO NOTHING",
        (chat_id, owner_id, title),
    )
    row = conn.execute("SELECT user_id FROM chats WHERE id = %s", (chat_id,)).fetchone()
    return row[0] == owner_id


def save_message(user, chat_id, question, result=None, error=None):
    # Save one question + answer into the user's chat (making the chat if needed).
    with connect() as conn:
        owner_id = user_id(conn, user)
        if not create_chat(conn, owner_id, chat_id, short_title(question)):
            return False                                     # not their chat: save nothing
        conn.execute(
            "INSERT INTO messages (chat_id, question, result, error) VALUES (%s, %s, %s, %s)",
            (chat_id, question, Jsonb(result) if result is not None else None, error),
        )
        conn.execute("UPDATE chats SET updated_at = now() WHERE id = %s", (chat_id,))
    return True


def list_chats(user):
    # All of the user's chats, newest first, each with its messages (oldest first).
    with connect() as conn:
        owner_id = user_id(conn, user)
        chats = conn.execute(
            "SELECT id, title, updated_at FROM chats WHERE user_id = %s ORDER BY updated_at DESC",
            (owner_id,),
        ).fetchall()
        messages = conn.execute(
            "SELECT m.id, m.chat_id, m.question, m.result, m.error FROM messages m "
            "JOIN chats c ON c.id = m.chat_id WHERE c.user_id = %s ORDER BY m.id",
            (owner_id,),
        ).fetchall()

    # The same shape the website already uses for chats in the browser (see frontend/lib/types.ts).
    result = []
    for chat_id, title, updated_at in chats:
        turns = [
            {"id": str(message_id), "question": question, "result": answer, "error": error or ""}
            for message_id, message_chat_id, question, answer, error in messages
            if message_chat_id == chat_id
        ]
        result.append({"id": chat_id, "title": title, "updatedAt": int(updated_at.timestamp() * 1000), "turns": turns})
    return result


def delete_chat(user, chat_id):
    # Delete ONE of the user's chats (its messages go too, thanks to ON DELETE CASCADE).
    with connect() as conn:
        owner_id = user_id(conn, user)
        deleted = conn.execute("DELETE FROM chats WHERE id = %s AND user_id = %s", (chat_id, owner_id)).rowcount
    return deleted > 0


def delete_all_chats(user):
    # Delete ALL of the user's chats. Returns how many were deleted.
    with connect() as conn:
        owner_id = user_id(conn, user)
        return conn.execute("DELETE FROM chats WHERE user_id = %s", (owner_id,)).rowcount


def profile(user):
    # Name, email and how much they've used FinSight, for the /profile page.
    with connect() as conn:
        owner_id = user_id(conn, user)
        name, email, created_at = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = %s", (owner_id,)
        ).fetchone()
        chat_count, question_count = conn.execute(
            "SELECT COUNT(DISTINCT c.id), COUNT(m.id) FROM chats c LEFT JOIN messages m ON m.chat_id = c.id "
            "WHERE c.user_id = %s",
            (owner_id,),
        ).fetchone()
    return {"name": name, "email": email, "member_since": created_at.date().isoformat(),
            "chats": chat_count, "questions": question_count}
