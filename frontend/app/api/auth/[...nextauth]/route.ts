// Auth.js's own pages and actions live under /api/auth/... (sign in, sign out, the Google callback).
// "[...nextauth]" means "any path after /api/auth/", and Auth.js handles all of them.

import { handlers } from "@/auth";

export const { GET, POST } = handlers;
