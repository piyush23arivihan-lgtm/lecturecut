import { GoogleAuth } from "google-auth-library";

/**
 * Start GPU workers. Each worker processes lectures until the queue is empty,
 * then exits, so billing stops. Never throws: if starting fails, the cron sweep
 * (/api/cron/sweep) retries later.
 *
 * Google Cloud Run job (chosen): GCP_SA_KEY (service-account JSON, base64),
 *   GCP_REGION (default asia-southeast1), GCP_JOB (default lecturecut-worker),
 *   GPU_MAX_PARALLEL (default 3 = Cloud Run's starting L4 quota).
 * Modal (alternative): MODAL_TRIGGER_URL.
 */
export async function wakeWorker(wanted = 1): Promise<number> {
  try {
    if (process.env.GCP_SA_KEY) return await startCloudRun(wanted);
    if (process.env.MODAL_TRIGGER_URL) return await startModal(wanted);
  } catch (e) {
    console.error("wake worker failed:", e);
  }
  return 0;
}

type Execution = { name: string; completionTime?: string };

let auth: GoogleAuth | null = null;
function credentials() {
  const raw = process.env.GCP_SA_KEY!.trim();
  const json = raw.startsWith("{") ? raw : Buffer.from(raw, "base64").toString("utf8");
  return JSON.parse(json) as { project_id: string; client_email: string; private_key: string };
}

async function startCloudRun(wanted: number): Promise<number> {
  const creds = credentials();
  auth ??= new GoogleAuth({ credentials: creds, scopes: ["https://www.googleapis.com/auth/cloud-platform"] });
  const client = await auth.getClient();
  const region = process.env.GCP_REGION || "asia-southeast1";
  const job = process.env.GCP_JOB || "lecturecut-worker";
  const max = Math.max(1, Number(process.env.GPU_MAX_PARALLEL) || 3);
  const base = `https://run.googleapis.com/v2/projects/${creds.project_id}/locations/${region}/jobs/${job}`;

  // Executions without a completion time are still starting or running.
  const list = await client.request<{ executions?: Execution[] }>({ url: `${base}/executions?pageSize=50`, timeout: 10_000 });
  const running = (list.data.executions || []).filter((e) => !e.completionTime).length;
  const start = Math.min(wanted, max - running);
  for (let i = 0; i < start; i++) {
    await client.request({ url: `${base}:run`, method: "POST", data: {}, timeout: 10_000 });
  }
  return Math.max(0, start);
}

async function startModal(wanted: number): Promise<number> {
  const token = process.env.WORKER_TOKEN;
  if (!token) return 0;
  let started = 0;
  for (let i = 0; i < wanted; i++) {
    const r = await fetch(process.env.MODAL_TRIGGER_URL!, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ token }),
      signal: AbortSignal.timeout(10_000),
    });
    if (!r.ok) console.error(`modal trigger: HTTP ${r.status}`);
    else started++;
  }
  return started;
}
