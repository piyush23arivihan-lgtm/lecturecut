import { getVercelOidcToken } from "@vercel/oidc";
import { ExternalAccountClient } from "google-auth-library";

/**
 * Start GPU workers. Each Cloud Run execution processes one lecture, then exits,
 * so billing stops; one execution is started per waiting lecture. Never throws:
 * if starting fails, the cron sweep (/api/cron/sweep) retries later.
 *
 * Google Cloud Run job (chosen). No stored key: Vercel's short-lived OIDC token is
 * exchanged with Google Workload Identity Federation for the lecturecut-web
 * service account (web/README.md section 5). Env:
 *   GCP_PROJECT_ID, GCP_PROJECT_NUMBER, GCP_SERVICE_ACCOUNT_EMAIL,
 *   GCP_WORKLOAD_IDENTITY_POOL_ID, GCP_WORKLOAD_IDENTITY_POOL_PROVIDER_ID,
 *   GCP_REGION (default asia-southeast1), GCP_JOB (default lecturecut-worker),
 *   GPU_MAX_PARALLEL (default 3 = Cloud Run's starting L4 quota).
 * Modal (alternative): MODAL_TRIGGER_URL.
 */
/** Last wake-up problem in this function instance, shown by the (secret-protected) cron route. */
export const wakeStatus = { lastError: "" };

export async function wakeWorker(wanted = 1, slack = 0): Promise<number> {
  wakeStatus.lastError = "";
  try {
    if (process.env.GCP_SERVICE_ACCOUNT_EMAIL) return await startCloudRun(wanted, slack);
    if (process.env.MODAL_TRIGGER_URL) return await startModal(wanted);
    wakeStatus.lastError = "no GPU worker configured (GCP_SERVICE_ACCOUNT_EMAIL is empty)";
  } catch (e) {
    console.error("wake worker failed:", e);
    wakeStatus.lastError = describe(e);
  }
  return 0;
}

type Execution = { name: string; completionTime?: string };

function googleClient() {
  const e = process.env;
  const client = ExternalAccountClient.fromJSON({
    type: "external_account",
    audience: `//iam.googleapis.com/projects/${e.GCP_PROJECT_NUMBER}/locations/global/workloadIdentityPools/${e.GCP_WORKLOAD_IDENTITY_POOL_ID}/providers/${e.GCP_WORKLOAD_IDENTITY_POOL_PROVIDER_ID}`,
    subject_token_type: "urn:ietf:params:oauth:token-type:jwt",
    token_url: "https://sts.googleapis.com/v1/token",
    service_account_impersonation_url: `https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/${e.GCP_SERVICE_ACCOUNT_EMAIL}:generateAccessToken`,
    // Read per request (the token comes from the request header); never cached.
    subject_token_supplier: { getSubjectToken: () => getVercelOidcToken() },
  });
  if (!client) throw new Error("could not build the Google external-account client");
  client.scopes = ["https://www.googleapis.com/auth/cloud-platform"];
  return client;
}

async function startCloudRun(wanted: number, slack: number): Promise<number> {
  const client = googleClient();
  const region = process.env.GCP_REGION || "asia-southeast1";
  const job = process.env.GCP_JOB || "lecturecut-worker";
  const max = Math.max(1, Number(process.env.GPU_MAX_PARALLEL) || 3);
  const base = `https://run.googleapis.com/v2/projects/${process.env.GCP_PROJECT_ID}/locations/${region}/jobs/${job}`;

  // Executions without a completion time are still starting or running.
  const list = await client.request<{ executions?: Execution[] }>({ url: `${base}/executions?pageSize=50`, timeout: 10_000 });
  const running = (list.data.executions || []).filter((x) => !x.completionTime).length;
  const start = Math.min(wanted, max - Math.max(0, running - slack));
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

/** Short, secret-free description: Google's error body (no tokens), else the message. */
function describe(e: unknown): string {
  const err = e as { response?: { status?: number; data?: unknown }; message?: string };
  const body = err.response?.data;
  const text = body ? `HTTP ${err.response?.status}: ${typeof body === "string" ? body : JSON.stringify(body)}` : String(err.message || e);
  return text.slice(0, 600);
}
