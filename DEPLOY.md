# Deploying FinSight

Two parts, deployed separately:

| Part | What it is | Where it runs |
|---|---|---|
| **API** | FastAPI + LangGraph (`src/finsight`), built from the `Dockerfile` | Google Cloud Run (region `asia-south1`, Mumbai) |
| **Website** | Next.js (`frontend/`) | Vercel |

The website calls the API from the browser, so the two must know about each other:

- the **website** needs the API's address: `NEXT_PUBLIC_API_URL`
- the **API** needs the website's address, to allow it (CORS): `ALLOWED_ORIGINS`

So the order is: 1) deploy the API, 2) deploy the website with the API's address, 3) tell the API the website's address.

Commands are for PowerShell, run from the `finsight` folder. Your project ID is
`project-f5d94db9-14e8-4d48-b7e` (check with `gcloud config get-value project`).

---

## 0. One-time setup

### 0.1 Billing and a budget alert

1. Billing must be **enabled** on the project (after the prepayment). Check:

   ```powershell
   gcloud billing projects describe project-f5d94db9-14e8-4d48-b7e
   ```

   It should say `billingEnabled: true`.

2. Set a budget alert so Google emails you if any spending starts: https://console.cloud.google.com/billing →
   **Budgets & alerts → Create budget**, e.g. ₹100, alerts at 50% / 90% / 100%.
   (An alert only warns you; it doesn't stop anything.)

### 0.2 Turn on the services we use

```powershell
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
```

### 0.3 Store the keys as secrets

Keys never go in the code or the deploy command. They go in **Secret Manager**:
https://console.cloud.google.com/security/secret-manager → **Create secret**, three times:

| Secret name | Secret value (paste from your `.env`) |
|---|---|
| `DATABASE_URL` | the Neon connection string |
| `GOOGLE_API_KEY` | the Gemini key |
| `GROQ_API_KEY` | the Groq key |

Leave the other options as they are → **Create secret**.

Then let Cloud Run read them. First get your project **number** (different from the ID):

```powershell
gcloud projects describe project-f5d94db9-14e8-4d48-b7e --format="value(projectNumber)"
```

Then (replace `NUMBER` with what it printed):

```powershell
gcloud projects add-iam-policy-binding project-f5d94db9-14e8-4d48-b7e --member="serviceAccount:NUMBER-compute@developer.gserviceaccount.com" --role="roles/secretmanager.secretAccessor"
```

New projects also don't let this account build the code you upload (the deploy fails with
`storage.objects.get` … `forbidden`). Give it the "Cloud Run Builder" role:

```powershell
gcloud projects add-iam-policy-binding project-f5d94db9-14e8-4d48-b7e --member="serviceAccount:NUMBER-compute@developer.gserviceaccount.com" --role="roles/run.builder"
```

And let it write build logs (otherwise a failed build shows no error message):

```powershell
gcloud projects add-iam-policy-binding project-f5d94db9-14e8-4d48-b7e --member="serviceAccount:NUMBER-compute@developer.gserviceaccount.com" --role="roles/logging.logWriter"
```

Wait 1–2 minutes before deploying (new permissions take a moment to apply).

---

## 1. Deploy the API to Cloud Run

```powershell
gcloud run deploy finsight-api --source . --region asia-south1 --allow-unauthenticated --memory 2Gi --cpu 1 --timeout 300 --min-instances 0 --max-instances 2 --set-env-vars "LLM_MODEL=gemini-3.1-flash-lite,LANGSMITH_TRACING=false" --set-secrets "DATABASE_URL=DATABASE_URL:latest,GOOGLE_API_KEY=GOOGLE_API_KEY:latest,GROQ_API_KEY=GROQ_API_KEY:latest"
```

What the options mean:

| Option | Why |
|---|---|
| `--source .` | Upload this folder; Google builds the `Dockerfile` for you (no Docker needed on your laptop) |
| `--allow-unauthenticated` | Anyone can call the API (the website runs in people's browsers) |
| `--memory 2Gi --cpu 1` | Enough for the two AI models |
| `--timeout 300` | A slow comparison question may take up to a minute; 5 minutes is the limit |
| `--min-instances 0` | **No server runs when nobody uses it**, so idle time costs nothing. The first visit after a quiet period takes a few extra seconds (a "cold start") |
| `--max-instances 2` | At most 2 servers ever, so a traffic spike can't run up a big bill |
| `--set-secrets` | Gives the app the 3 keys from Secret Manager as environment variables |

The first time, it asks:
- **"Deploying from source requires an Artifact Registry Docker repository… create?"** → `Y`

What gets uploaded is decided by `.gcloudignore`: the code, `Dockerfile`, `pyproject.toml`, `uv.lock`,
`README.md` and the 5 filing PDFs the API serves at `/filings`. **Never** `.env`, the frontend or other data.

The build takes a few minutes. At the end it prints the **Service URL**, e.g.
`https://finsight-api-xxxxxxxxxx.asia-south1.run.app`. Check it:

```powershell
curl.exe https://finsight-api-xxxxxxxxxx.asia-south1.run.app/health
```

It should print `{"status":"ok"}`.

**To update the API later**, use the short command. It uploads the new code and keeps every existing
setting (secrets, memory, instances, `ALLOWED_ORIGINS`):

```powershell
gcloud run deploy finsight-api --source . --region asia-south1
```

Don't re-run the long first-time command: `--set-env-vars` replaces **all** environment variables, so it
would remove `ALLOWED_ORIGINS` (step 3) and the website would stop working. Then clean up old images (step 4).

---

## 2. Website on Vercel

1. Make sure your latest code is pushed to GitHub (`git push`).
2. On https://vercel.com: **Add New → Project → Import** your `finsight` repository.
3. In the import screen:
   - **Root Directory**: `frontend`
   - **Framework Preset**: Next.js (detected automatically)
   - **Environment Variables**: `NEXT_PUBLIC_API_URL` = the Service URL from step 1 (no `/` at the end)
4. Click **Deploy**. Vercel shows the site's address, e.g. `https://finsight-abc.vercel.app`.

`NEXT_PUBLIC_API_URL` is built into the page when Vercel builds it. If you change it later:
**Deployments → ⋯ → Redeploy**.

---

## 3. Allow the website to call the API (CORS)

```powershell
gcloud run services update finsight-api --region asia-south1 --update-env-vars "^|^ALLOWED_ORIGINS=https://finsight-abc.vercel.app,http://localhost:3000"
```

(Use your real Vercel address. The `^|^` at the start tells gcloud that the comma inside the value is part of
the value, not a separator.)

Open the Vercel address and ask a question. If the page says it can't reach the API, open the browser
console (F12): a **CORS** error means `ALLOWED_ORIGINS` doesn't exactly match the site's address (`https://`,
no `/` at the end).

---

## 4. Delete old images

Every `gcloud run deploy --source .` builds a new image (~1 GB) and keeps the old ones in Artifact Registry
(in a repository called `cloud-run-source-deploy`). Storage above the free 0.5 GB is charged, so keep only
the newest ones.

### Option A: automatic clean-up (set once, after the first deploy)

Save this as `cleanup-policy.json` (anywhere outside the project, e.g. your Downloads folder):

```json
[
  {
    "name": "keep-newest-2",
    "action": {"type": "Keep"},
    "mostRecentVersions": {"keepCount": 2}
  },
  {
    "name": "delete-older-than-1-day",
    "action": {"type": "Delete"},
    "condition": {"tagState": "any", "olderThan": "1d"}
  }
]
```

Then (from the folder where you saved it):

```powershell
gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy --location asia-south1 --policy cleanup-policy.json --no-dry-run
```

Google then deletes everything except the 2 newest images by itself. It runs about once a day, so it isn't
instant. "Keep" always wins over "Delete", so the image Cloud Run is using is never removed.

### Option B: by hand

List the images, newest first:

```powershell
gcloud artifacts docker images list asia-south1-docker.pkg.dev/project-f5d94db9-14e8-4d48-b7e/cloud-run-source-deploy/finsight-api --sort-by="~UPDATE_TIME" --format="table(version,updateTime)"
```

**Keep the first one** (the newest, which Cloud Run is running). Delete each older one using its `sha256:…` version:

```powershell
gcloud artifacts docker images delete "asia-south1-docker.pkg.dev/project-f5d94db9-14e8-4d48-b7e/cloud-run-source-deploy/finsight-api@sha256:PASTE_VERSION_HERE" --delete-tags --quiet
```

Deleting an image can't be undone, so double-check you aren't deleting the newest one.

---

## 5. Login (Google) — setup

Login uses Auth.js on the website and a short signed pass (JWT) that the API checks.

### 5.1 Database tables (once)

```powershell
uv run python -m finsight.db migrate migrations/001_users_chats.sql
```

### 5.2 Google OAuth client (once)

In https://console.cloud.google.com (project `project-f5d94db9-14e8-4d48-b7e`):

1. **APIs & Services → OAuth consent screen** (may be called **Google Auth Platform**): app name `FinSight`,
   your email as support/developer contact, audience **External**. Under **Test users**, add your own Gmail.
2. **APIs & Services → Credentials → Create credentials → OAuth client ID** → type **Web application**:
   - **Authorized JavaScript origins:** `http://localhost:3000` (later also `https://fin-sight-one-wheat.vercel.app`)
   - **Authorized redirect URIs:** `http://localhost:3000/api/auth/callback/google`
     (later also `https://fin-sight-one-wheat.vercel.app/api/auth/callback/google`)
3. Copy the **Client ID** and **Client secret** into `frontend/.env.local`:
   `AUTH_GOOGLE_ID=...` and `AUTH_GOOGLE_SECRET=...`

`frontend/.env.local` also has `AUTH_SECRET` (Auth.js's own cookie secret) and `AUTH_API_SECRET`, and the root
`.env` has the **same** `AUTH_API_SECRET`. The website signs the pass with it; the API checks it.

### 5.3 Online (when you deploy login)

- **Cloud Run:** add `AUTH_API_SECRET` to Secret Manager (same value as in `.env`), then
  `gcloud run services update finsight-api --region asia-south1 --update-secrets "AUTH_API_SECRET=AUTH_API_SECRET:latest"`
- **Vercel → Settings → Environment Variables:** `AUTH_SECRET`, `AUTH_API_SECRET`, `AUTH_GOOGLE_ID`,
  `AUTH_GOOGLE_SECRET` (same values as `frontend/.env.local`), then redeploy.
- Add the Vercel origin and redirect URI to the Google OAuth client (5.2).

---

## 6. MCP over the internet (`/mcp`)

The API also serves FinSight's 3 MCP tools at `https://finsight-api-f5adli3wya-el.a.run.app/mcp`.
Every request must send the key: `Authorization: Bearer <MCP_API_KEY>`. Without the secret, `/mcp` answers 503.

1. **Secret Manager → + Create secret:** name `MCP_API_KEY`, value = what's after `MCP_API_KEY=` in the root `.env`.
2. Deploy, adding the secret (once; later deploys keep it):

```powershell
gcloud run deploy finsight-api --source . --region asia-south1 --update-secrets "MCP_API_KEY=MCP_API_KEY:latest"
```

**New key** (if it leaks): make a new value, add it as a new version of the secret in Secret Manager
(**+ New version**), then redeploy with the short command. Old key stops working.

---

## 7. Rate limits

Questions (`/ask/stream`, `/ask` and MCP `ask_finsight`) are limited, to protect the free Gemini/Groq quota:

| Who | Limit | Setting |
|---|---|---|
| Logged out, per internet address (**last** `X-Forwarded-For` entry, the one Google adds; earlier entries can be forged) | 10 per 10 min | `VISITOR_QUESTIONS_PER_10_MIN` |
| Logged in, per email (MCP counts as one user) | 30 per 10 min | `USER_QUESTIONS_PER_10_MIN` |
| Everyone together | 300 per 24 h | `DAILY_QUESTION_CAP` |

`GET /client-ip` shows the address the limit sees for you and the raw header (to check on the live service).

Over a limit the API answers **429** with a `Retry-After` header and a friendly message (shown on the website).

**Note: the counts are kept in memory, per instance.** Cloud Run runs up to 2 instances (`max-instances 2`),
each with its own counts, so the real limits can be up to **2x** these numbers. A restart (new deploy, or
scaling to zero) resets them. To change a limit without code:
`gcloud run services update finsight-api --region asia-south1 --update-env-vars "DAILY_QUESTION_CAP=200"`

---

## Settings reference

| Setting | Where | Example |
|---|---|---|
| `DATABASE_URL`, `GOOGLE_API_KEY`, `GROQ_API_KEY` | Secret Manager (step 0.3) | — |
| `LLM_MODEL` | Cloud Run env var (step 1) | `gemini-3.1-flash-lite` |
| `LANGSMITH_TRACING` | Cloud Run env var (step 1) | `false` |
| `ALLOWED_ORIGINS` | Cloud Run env var (step 3) | `https://finsight-abc.vercel.app,http://localhost:3000` |
| `PORT` | Set by Cloud Run itself (8080); don't set it | — |
| `NEXT_PUBLIC_API_URL` | Vercel (and `frontend/.env.local` locally) | `https://finsight-api-xxxxxxxxxx.asia-south1.run.app` |

`deploy/huggingface/README.md` was for the Hugging Face plan, which we dropped. Cloud Run doesn't use it, so it
can be removed later.
