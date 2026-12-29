/** Wake the Modal GPU worker. Never throws: if the call fails, the Modal
 *  sweep (every 30 min) still picks the lecture up from the queue. */
export async function wakeWorker(): Promise<void> {
  const url = process.env.MODAL_TRIGGER_URL;
  const token = process.env.WORKER_TOKEN;
  if (!url || !token) return;
  try {
    const r = await fetch(url, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ token }),
      signal: AbortSignal.timeout(10_000),
    });
    if (!r.ok) console.error(`modal trigger: HTTP ${r.status}`);
  } catch (e) {
    console.error("modal trigger failed:", e);
  }
}
