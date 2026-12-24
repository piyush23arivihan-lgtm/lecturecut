import { NextResponse } from "next/server";
import { currentEmail } from "@/lib/auth";
import { getLecture } from "@/lib/db";
import { abortUpload, completeUpload, createUpload, signParts } from "@/lib/s3";

/** Multipart upload broker. The browser sends the bytes straight to the bucket;
 *  this route only creates, signs and completes, and only for keys that belong
 *  to a lecture the caller owns and that is still uploading. */
export async function POST(req: Request) {
  const email = await currentEmail();
  if (!email) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const b = (await req.json().catch(() => null)) as {
    action: "create" | "sign" | "complete" | "abort";
    key: string;
    uploadId?: string;
    contentType?: string;
    partNumbers?: number[];
    parts?: { PartNumber: number; ETag: string }[];
  } | null;
  if (!b?.key) return NextResponse.json({ error: "key required" }, { status: 400 });

  const m = /^lectures\/([0-9a-f-]{36})\/src\//.exec(b.key);
  const lecture = m ? await getLecture(m[1]) : null;
  if (!lecture || lecture.owner_email !== email || lecture.status !== "uploading" || !lecture.parts.includes(b.key))
    return NextResponse.json({ error: "not your upload" }, { status: 403 });

  switch (b.action) {
    case "create": {
      const ct = /^video\/[\w.+-]+$/.test(b.contentType || "") ? b.contentType! : "application/octet-stream";
      return NextResponse.json({ uploadId: await createUpload(b.key, ct) });
    }
    case "sign": {
      const nums = (b.partNumbers || []).filter((n) => Number.isInteger(n) && n >= 1 && n <= 10000).slice(0, 100);
      if (!b.uploadId || !nums.length) return NextResponse.json({ error: "uploadId and partNumbers required" }, { status: 400 });
      return NextResponse.json({ urls: await signParts(b.key, b.uploadId, nums) });
    }
    case "complete": {
      if (!b.uploadId || !b.parts?.length) return NextResponse.json({ error: "uploadId and parts required" }, { status: 400 });
      await completeUpload(b.key, b.uploadId, b.parts);
      return NextResponse.json({ ok: true });
    }
    case "abort": {
      if (b.uploadId) await abortUpload(b.key, b.uploadId);
      return NextResponse.json({ ok: true });
    }
    default:
      return NextResponse.json({ error: "unknown action" }, { status: 400 });
  }
}
