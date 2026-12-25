// GET /api/token: "who is logged in, and a pass for the FinSight API".
//
// This runs on the SERVER (Next.js), never in the browser, because it uses AUTH_API_SECRET,
// which must stay secret. The browser only gets the finished pass (a JWT), not the secret.
//
//   logged out -> { "user": null }
//   logged in  -> { "user": { name, email, image }, "token": "eyJhbGciOi..." }
//
// The token is a JWT signed with HS256 (HMAC + SHA-256) and AUTH_API_SECRET. The FastAPI side checks it
// with the same secret (src/finsight/users.py). It's only valid for 5 minutes, so a stolen one is soon useless.

import { createHmac } from "node:crypto";

import { auth } from "@/auth";

const LIFETIME_SECONDS = 5 * 60;

// base64url = base64 that's safe inside a URL: "+" -> "-", "/" -> "_", no "=" padding at the end
function base64url(input: string | Buffer) {
  return Buffer.from(input).toString("base64url");
}

function signJwt(payload: object, secret: string) {
  const header = base64url(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const body = base64url(JSON.stringify(payload));
  // The signature proves the first two parts were made by someone who knows the secret.
  const signature = base64url(createHmac("sha256", secret).update(`${header}.${body}`).digest());
  return `${header}.${body}.${signature}`;
}

export async function GET() {
  const session = await auth(); // reads Auth.js's login cookie; null if nobody is logged in
  const email = session?.user?.email;
  const secret = process.env.AUTH_API_SECRET;

  if (!email || !secret) {
    return Response.json({ user: null });
  }

  const now = Math.floor(Date.now() / 1000); // JWT times are in seconds
  const token = signJwt(
    {
      sub: email, // "subject" = who this pass is for
      name: session.user?.name ?? null,
      iss: "finsight-web", // "issuer" = who made it   (the API checks both names)
      aud: "finsight-api", // "audience" = who it's for
      iat: now, // issued at
      exp: now + LIFETIME_SECONDS, // expires at
    },
    secret,
  );

  return Response.json({
    user: { name: session.user?.name ?? null, email, image: session.user?.image ?? null },
    token,
    expiresAt: (now + LIFETIME_SECONDS) * 1000, // milliseconds, for the browser's clock
  });
}
