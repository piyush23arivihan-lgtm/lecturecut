# lecturecut web: deploying on Vercel

Vercel hosts the website only. The editing pipeline (ffmpeg, Whisper, PANNs, YOLO)
needs a GPU and runs for many minutes per lecture, so it cannot run inside a Vercel
function: there is no GPU, functions time out, and request bodies are capped at
4.5 MB. The work is split into four parts:

```
 browser ──(multipart, direct)──► R2 / S3 bucket ◄──── GPU worker (python -m lecturecut worker)
    │                                                        │
    └──► Next.js on Vercel ◄── polls: claim / progress / done┘
             │
             └──► Neon Postgres (lecture rows, status, results)
```

* Uploads go straight from the browser to the bucket in 64 MB chunks. Vercel only
  signs the chunk URLs.
* The worker polls the site for jobs. It needs outbound internet only: no public IP
  and no open ports, so an office PC with an NVIDIA card is enough.
* A job whose worker goes silent for 15 minutes is handed out again, up to 3
  attempts.
* **Nothing is cut automatically.** A lecture is processed in two steps:
  1. *Analyse* (GPU): finds cut suggestions (sips, coughs, pauses, retakes...),
     transcribes, makes a preview. The lecture then shows **Needs review**.
  2. Someone listens to each suggestion and picks **Cut it** or **Keep it**
     (undecided = kept). **Make the edited video** queues
  3. *Render* (GPU): cuts exactly the approved spans and writes the edited video,
     its subtitles and transcript. Decisions can be changed and the video made again.

## 1. Bucket (Cloudflare R2 recommended)

R2 has no egress fees, which matters because the editors download multi-GB files.

1. Cloudflare dashboard → R2 → **Create bucket**, e.g. `lecturecut`.
2. R2 → **Manage API tokens** → create a token with *Object Read & Write* on that
   bucket. Note the Access Key ID, the Secret Access Key, and the S3 endpoint
   `https://<account-id>.r2.cloudflarestorage.com`.
3. Bucket → Settings → **CORS policy**. Without `ExposeHeaders: ETag` the browser
   upload fails.

   ```json
   [
     {
       "AllowedOrigins": ["https://your-app.vercel.app", "http://localhost:3000"],
       "AllowedMethods": ["PUT", "GET", "HEAD"],
       "AllowedHeaders": ["*"],
       "ExposeHeaders": ["ETag"],
       "MaxAgeSeconds": 3600
     }
   ]
   ```
4. Optional: add a lifecycle rule to delete `lectures/*/src/` after 30 days, so the
   raw uploads do not pile up. Outputs live under `lectures/*/out/`.

AWS S3 works the same way. Set `S3_REGION` to the bucket's region and leave
`S3_ENDPOINT` empty.

## 2. Database (Neon)

Use Vercel project → Storage → **Neon** (it sets `DATABASE_URL` for you), or create a
project at neon.tech. Then create the table once:

```bash
cd web
npm install
npm run db:schema
```

The scripts read `DATABASE_URL` (and the S3 values) from `web/.env.local`.

## 3. Sign-in accounts

People sign in with an email and a password stored in the `users` table. Passwords
are hashed with scrypt, and an account locks for 15 minutes after 5 wrong attempts.
Run these from `web/`; they read `DATABASE_URL` from `.env.local`:

Admins manage the team in the app under **Team** (`/admin/users`): add people,
make or remove admins, reset passwords, disable accounts. Make the first admin
from the command line once:

```bash
npm run user -- admin you@company.com               # existing account becomes an admin
npm run user -- add teacher@company.com Full Name   # prints a one-time password
npm run user -- reset teacher@company.com           # new password, also unlocks
npm run user -- disable teacher@company.com         # takes effect at once
npm run user -- list
```

Users can change their password from the account menu (the round initial at the
top right). Everyone who signs in can see every lecture, because the tool is shared
within the team.

### Optional: Google sign-in (later)

Google Cloud Console → APIs & Services → Credentials → **Create OAuth client ID** →
Web application.

* Authorised redirect URI: `https://your-app.vercel.app/api/auth/callback/google`
  (and `http://localhost:3000/api/auth/callback/google` for local dev).

Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `ALLOWED_EMAIL_DOMAINS`. The
"Continue with Google" button then appears on the login page. Password accounts
keep working.

## 4. Vercel project

1. Push this repo to GitHub, then Vercel → **Add New Project** → import it.
2. **Root Directory: `web`**. The framework is detected as Next.js.
3. Environment variables: everything in [.env.example](.env.example). Generate the
   two secrets with:
   * `openssl rand -base64 32` → `NEXTAUTH_SECRET`
   * `openssl rand -hex 32` → `WORKER_TOKEN`
4. Deploy. Then put the real domain into the Google OAuth client and the bucket CORS.

Without GitHub: `npm i -g vercel`, then `cd web`, `vercel link`, `vercel env add …`,
then `vercel --prod`.

## 5. GPU worker on Google Cloud Run (the chosen setup)

`Dockerfile` in the repo root builds the worker image (CUDA libraries, FFmpeg 9.1,
Whisper large-v3, PANNs and YOLO baked in). It runs as a Cloud Run **job** on an
NVIDIA L4 in `asia-southeast1` (Singapore). Each execution processes **one** lecture
and exits, so billing stops and every run stays inside Cloud Run's 1-hour GA limit
for GPU jobs (longer GPU jobs are still beta). The web app (`lib/wake.ts`) starts an
execution when a lecture is started and again whenever one finishes while others
wait; a Vercel Cron (`/api/cron/sweep`) restarts anything missed. The cron needs
Vercel Pro (Hobby allows only daily crons), so it is off during the trial; to turn it
on, add to `web/vercel.json`:
`"crons": [{ "path": "/api/cron/sweep", "schedule": "*/30 * * * *" }]`. At
most `GPU_MAX_PARALLEL` (default 3, Cloud Run's starting L4 quota) run at once.

Install the Google Cloud CLI, then from the repo root (PowerShell; values with
commas must stay quoted):

```powershell
gcloud auth login
$P = "<project-id>"; $R = "asia-southeast1"
gcloud config set project $P
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com iam.googleapis.com logging.googleapis.com
gcloud artifacts repositories create lecturecut --repository-format=docker --location=$R

# Build account (new projects give the default one no permissions)
gcloud iam service-accounts create lecturecut-build
foreach ($role in "roles/logging.logWriter","roles/artifactregistry.writer","roles/storage.objectViewer") {
  gcloud projects add-iam-policy-binding $P --member "serviceAccount:lecturecut-build@$P.iam.gserviceaccount.com" --role $role --condition=None }

# Build the image in the cloud (~15 min the first time; later builds reuse layers)
gcloud builds submit --config cloudbuild.yaml --region $R

# Worker settings from web/.env.local (writes the gitignored .env.cloudrun.yaml)
python tools/cloudrun_env.py https://<your-app>.vercel.app

$IMG = "$R-docker.pkg.dev/$P/lecturecut/worker:latest"
$GPU = @("--gpu","1","--gpu-type","nvidia-l4","--no-gpu-zonal-redundancy","--cpu","4","--memory","16Gi","--tasks","1","--max-retries","0","--task-timeout","1h")
$VOL = @("--add-volume","name=work,type=ephemeral-disk,size=10Gi","--add-volume-mount","volume=work,mount-path=/work")
gcloud run jobs deploy lecturecut-worker --image $IMG --region $R @GPU @VOL --env-vars-file .env.cloudrun.yaml

# One-off GPU check (GPU, NVENC, Whisper/PANNs on CUDA); output is in the logs
gcloud run jobs deploy lecturecut-check --image $IMG --region $R @GPU @VOL --command python "--args=-m,lecturecut.cloud,check"
gcloud run jobs execute lecturecut-check --region $R --wait
gcloud logging read "resource.type=cloud_run_job AND resource.labels.job_name=lecturecut-check" --limit 40 --format "value(textPayload)"

# Account the web app uses to start executions. No key file: organisation
# policy blocks keys, and Vercel OIDC + Workload Identity Federation is safer.
gcloud iam service-accounts create lecturecut-web
foreach ($role in "roles/run.invoker","roles/run.viewer") {
  gcloud projects add-iam-policy-binding $P --member "serviceAccount:lecturecut-web@$P.iam.gserviceaccount.com" --role $role --condition=None }
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com
$TEAM = "<vercel-team-slug>"; $N = gcloud projects describe $P --format "value(projectNumber)"
gcloud iam workload-identity-pools create vercel --location global
gcloud iam workload-identity-pools providers create-oidc vercel --location global --workload-identity-pool vercel `
  --issuer-uri "https://oidc.vercel.com/$TEAM" --allowed-audiences "https://vercel.com/$TEAM" `
  --attribute-mapping "google.subject=assertion.sub" `
  --attribute-condition "assertion.sub == 'owner:$TEAM:project:lecturecut:environment:production'"
gcloud iam service-accounts add-iam-policy-binding "lecturecut-web@$P.iam.gserviceaccount.com" --role roles/iam.workloadIdentityUser `
  --member "principalSet://iam.googleapis.com/projects/$N/locations/global/workloadIdentityPools/vercel/*"
```

Vercel: Settings → Security → **Secure backend access with OIDC federation** on,
issuer mode **Team**. Env: `GCP_PROJECT_ID`, `GCP_PROJECT_NUMBER`,
`GCP_SERVICE_ACCOUNT_EMAIL`, `GCP_WORKLOAD_IDENTITY_POOL_ID=vercel`,
`GCP_WORKLOAD_IDENTITY_POOL_PROVIDER_ID=vercel`, `GCP_REGION`,
`GCP_JOB=lecturecut-worker`, `GPU_MAX_PARALLEL=3`, `CRON_SECRET` (from
`.env.local`), then redeploy. Only Production deployments of the `lecturecut`
project can start workers (the provider's attribute condition).

Scratch disk: Cloud Run gives each instance 10 GiB of ephemeral disk by default. A
2-hour lecture needs more: request the quota "Max ephemeral disk per instance"
(`run.googleapis.com/max_per_instance_ephemeral_disk`) at 100 GiB in the region, then
redeploy the worker with `size=100Gi`.

After a code change: `gcloud builds submit ...` again, then
`gcloud run jobs update lecturecut-worker --image $IMG --region $R`.

## 5b. GPU worker on Modal (alternative)

`modal_app.py` in the repo root runs the worker on an NVIDIA L4, only while
there is work. Models are baked into the image at build time.

```bash
pip install modal
modal setup                              # browser login, once
```

Modal dashboard → **Secrets** → create a secret named `lecturecut` with
`LECTURECUT_APP_URL` (the Vercel URL), `LECTURECUT_WORKER_TOKEN` (same as
`WORKER_TOKEN`), `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT`, `S3_ACCESS_KEY_ID`,
`S3_SECRET_ACCESS_KEY`. Set a spend limit under Settings → Usage.

From the repo root:

```bash
modal run modal_app.py::check_gpu        # first build: 10-15 min. Shows if NVENC works
modal deploy modal_app.py                # prints the trigger URL
```

Put the URL ending in `-trigger.modal.run` into Vercel as `MODAL_TRIGGER_URL`
and redeploy. Every finished upload then wakes the worker; a sweep every 30
minutes catches anything missed. At most 5 lectures run at once
(`MAX_PARALLEL` in `modal_app.py`).

## 5c. GPU worker on your own machine (alternative)

On the GPU machine, with the lecturecut Python environment from the main README:

```powershell
pip install -r requirements.txt          # adds boto3 + requests
$env:LECTURECUT_APP_URL      = "https://your-app.vercel.app"
$env:LECTURECUT_WORKER_TOKEN = "<same as WORKER_TOKEN>"
$env:S3_BUCKET               = "lecturecut"
$env:S3_REGION               = "auto"
$env:S3_ENDPOINT             = "https://<account-id>.r2.cloudflarestorage.com"
$env:S3_ACCESS_KEY_ID        = "..."
$env:S3_SECRET_ACCESS_KEY    = "..."
$env:LECTURECUT_WORK_DIR     = "D:\lecturecut_jobs"   # needs ~3x the raw size free
python -m lecturecut worker -c config.yaml
```

* The worker picks up one lecture at a time. To process lectures in parallel, run
  more workers, on more machines or on more GPUs.
* `config.yaml` on the worker sets the defaults. Settings chosen in the upload form
  (pause length, dB, budget, model, retakes, fillers) override them per lecture.
* `--once` processes whatever is queued and exits. This is useful in a scheduled
  task.
* Keep the worker running as a service: NSSM or Task Scheduler on Windows, systemd
  on Linux.

## Local development

```bash
cd web
cp .env.example .env.local   # fill it in
npm install
npm run dev                  # http://localhost:3000
```

Point a local worker at `LECTURECUT_APP_URL=http://localhost:3000`.

## What each part stores

| Where | What |
|---|---|
| Bucket `lectures/<id>/src/` | raw parts as uploaded |
| Bucket `lectures/<id>/out/` | edited mp4, 720p browser preview, plan.json, report, EDL, CSV, SRT |
| Postgres `lectures` | name, owner, status, progress, summary, output keys |
| Worker disk | only while a job runs (deleted after upload unless `LECTURECUT_KEEP_WORK=1`) |
