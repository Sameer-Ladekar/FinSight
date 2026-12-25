// Login with Google, using Auth.js (the "next-auth" package, version 5).
//
// Auth.js reads its settings from frontend/.env.local (on Vercel: Environment Variables):
//   AUTH_SECRET         - a random secret Auth.js uses to lock its login cookie
//   AUTH_GOOGLE_ID      - from Google Cloud Console -> APIs & Services -> Credentials (OAuth client)
//   AUTH_GOOGLE_SECRET  - from the same place
// The names matter: Auth.js finds them by itself, so we don't pass them in here.

import NextAuth from "next-auth";
import Google from "next-auth/providers/google";

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: [Google],
});
