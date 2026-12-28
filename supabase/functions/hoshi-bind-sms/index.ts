// HoshiRadio 3.6.5.2 · Single-account trial. All secrets stay in Edge Function Secrets.
// Routes authenticate separately. The SMS hook requires a Standard Webhooks signature.
import { Webhook } from "npm:standardwebhooks@1.1.1";

const encoder = new TextEncoder();
const endpoint = "https://dypnsapi.aliyuncs.com/";
const validSeconds = 300;
const retrySeconds = 60;
const limitBytes = 65536;

type Hook = {
  user?: {
    id?: string;
    email?: string;
    is_anonymous?: boolean;
    email_confirmed_at?: string | null;
    phone?: string | null;
    phone_confirmed_at?: string | null;
    new_phone?: string;
  };
  sms?: { phone?: string; otp?: string; sms_type?: string };
};

function failure(status: number, message: string) {
  return Response.json({ error: { http_code: status, message } }, { status, headers: noCache });
}

function mainland(value: unknown) {
  return typeof value === "string" ? /^\+?86(1[3-9]\d{9})$/.exec(value)?.[1] : undefined;
}

function hex(buffer: ArrayBuffer) {
  return Array.from(new Uint8Array(buffer), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function sha256(input: string) {
  return hex(await crypto.subtle.digest("SHA-256", encoder.encode(input)));
}

// 按阿里云 OpenAPI V3 规范签名，固定 POST /，所有业务参数均放入表单正文。
export async function authorization(
  headers: Record<string, string>,
  id: string,
  secret: string,
  query = "",
) {
  const names = Object.keys(headers).sort();
  const signed = names.join(";");
  const lines = names.map((name) => name + ":" + headers[name].trim() + "\n").join("");
  const canonical = ["POST", "/", query, lines, signed, headers["x-acs-content-sha256"]].join("\n");
  const algorithm = "ACS3-HMAC-SHA256";
  const data = algorithm + "\n" + await sha256(canonical);
  const key = await crypto.subtle.importKey(
    "raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"],
  );
  const signature = hex(await crypto.subtle.sign("HMAC", key, encoder.encode(data)));
  return algorithm + " Credential=" + id + ",SignedHeaders=" + signed + ",Signature=" + signature;
}

async function deliver(template: string, phone: string, otp: string, id: string, secret: string) {
  // 由 Supabase 生成和校验原始验证码。不要让服务商重新生成验证码。
  const body = new URLSearchParams({
    CountryCode: "86",
    PhoneNumber: phone,
    SignName: Deno.env.get("HOSHI_SMS_SIGN") || "恒创联众",
    TemplateCode: template,
    TemplateParam: JSON.stringify({ code: otp, min: String(validSeconds / 60) }),
    CodeLength: "6",
    ValidTime: String(validSeconds),
    Interval: String(retrySeconds),
    ReturnVerifyCode: "false",
    AutoRetry: "0",
  }).toString();
  const headers = {
    "content-type": "application/x-www-form-urlencoded",
    "x-acs-action": "SendSmsVerifyCode",
    "x-acs-version": "2017-05-25",
    "x-acs-date": new Date().toISOString().slice(0, 19) + "Z",
    "x-acs-signature-nonce": crypto.randomUUID().replaceAll("-", ""),
    "x-acs-content-sha256": await sha256(body),
  };
  const auth = await authorization({ ...headers, host: new URL(endpoint).host }, id, secret);
  const response = await fetch(endpoint, {
    method: "POST",
    headers: { ...headers, authorization: auth, accept: "application/json" },
    body,
    redirect: "error",
    signal: AbortSignal.timeout(2750),
  });
  if (!response.ok) {
    await response.body?.cancel();
    return false;
  }
  const result = await response.json();
  return result?.Code === "OK" && result?.Success === true;
}


const noCache = { "cache-control": "no-store" };
const reply = (data: unknown) => Response.json(data, { headers: noCache });
const blocked = () => failure(403, "Request not eligible");
const limited = () => failure(429, "Try again later");
const config = (key: string) => Deno.env.get(key)?.trim() || "";

// The SQL guard serializes concurrent workers. Never fall back to a per-instance counter.
async function reserve(operation: string, target?: string): Promise<boolean> {
  const service = config("SUPABASE_SERVICE_ROLE_KEY");
  const res = await fetch(config("SUPABASE_URL") + "/rest/v1/rpc/hoshi_sms_check", {
    method: "POST", redirect: "error", signal: AbortSignal.timeout(1250),
    headers: { apikey: service, authorization: "Bearer " + service, "content-type": "application/json" },
    body: JSON.stringify({ operation, target: target ?? null }),
  });
  if (!res.ok) {
    await res.body?.cancel();
    throw new Error("Guard unavailable");
  }
  return await res.json() === true;
}

async function targetMac(uid: string, oldPhone: string, newPhone: string) {
  const key = await crypto.subtle.importKey("raw", encoder.encode(config("SUPABASE_SERVICE_ROLE_KEY")),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const data = encoder.encode(["hoshi-rebind-v1", uid, oldPhone, newPhone].join("|"));
  return hex(await crypto.subtle.sign("HMAC", key, data));
}

async function readBody(req: Request, limit: number) {
  if (!req.body || Number(req.headers.get("content-length")) > limit) throw new Error("Invalid size");
  let count = 0;
  const stream = req.body.pipeThrough(new TransformStream<Uint8Array, Uint8Array>({
    transform(chunk, controller) {
      count += chunk.byteLength;
      if (count > limit) throw new Error("Size exceeded");
      controller.enqueue(chunk);
    },
  }));
  return await new Response(stream).text();
}

// Re-authenticate the original email here so a client flag alone cannot authorize a change.
async function rebindEmail(req: Request, allowed: string) {
  const authorization = req.headers.get("authorization") ?? "";
  if (!/^Bearer [A-Za-z0-9_.~-]{1,16384}$/i.test(authorization)) return failure(401, "Login required");
  let form;
  try {
    form = JSON.parse(await readBody(req, 1024));
  } catch {
    return failure(400, "Invalid request");
  }
  const next = mainland(form?.phone);
  if (!next || typeof form.code !== "string" || !/^\d{6,10}$/.test(form.code)) {
    return failure(400, "Invalid request");
  }
  const url = config("SUPABASE_URL") + "/auth/v1/";
  const apikey = config("SUPABASE_ANON_KEY");
  const res = await fetch(url + "user", {
    headers: { apikey, authorization }, redirect: "error", signal: AbortSignal.timeout(3000),
  });
  if (!res.ok) return failure(res.status === 401 ? 401 : 503, "Cannot confirm session");
  const user = await res.json();
  const current = mainland(user?.phone);
  if (user?.id !== allowed || !user.email_confirmed_at || !user.phone_confirmed_at ||
      !current || !user.email || user.is_anonymous || current === next) return blocked();
  if (!(await reserve("attempt"))) return limited();
  const proof = await fetch(url + "verify", {
    method: "POST", redirect: "error", signal: AbortSignal.timeout(4000),
    headers: { apikey, "content-type": "application/json" },
    body: JSON.stringify({ type: "email", email: user.email, token: form.code }),
  });
  if (proof.status === 429) return limited();
  if (!proof.ok) return failure(proof.status >= 500 ? 503 : 400, "Verification failed");
  const session = await proof.json();
  const confirmed = session?.user;
  if (!session?.access_token || !session.refresh_token || confirmed?.id !== allowed ||
      confirmed.email !== user.email || !confirmed.email_confirmed_at || !confirmed.phone_confirmed_at ||
      mainland(confirmed.phone) !== current || confirmed.is_anonymous) return blocked();
  if (!await reserve("grant", await targetMac(allowed, current, next))) return blocked();
  return reply(session);
}

async function smsHook(req: Request, signingKey: string, allowed: string) {
  const ts = req.headers.get("webhook-timestamp") ?? "";
  if (!req.headers.get("webhook-id") || !req.headers.get("webhook-signature") ||
    !/^\d{10}$/.test(ts) || Math.abs(Date.now() / 1000 - Number(ts)) > 25) {
    return failure(401, "Invalid webhook");
  }
  if (Number(req.headers.get("content-length")) > limitBytes) return failure(413, "Payload too large");
  let event: Hook;
  try {
    // 只信任 Supabase Auth 对原始正文的签名，忽略请求中的其他身份声明。
    const raw = await readBody(req, limitBytes);
    event = new Webhook(signingKey.replace(/^v1,/, "")).verify(raw, {
      "webhook-id": req.headers.get("webhook-id")!,
      "webhook-timestamp": ts,
      "webhook-signature": req.headers.get("webhook-signature")!,
    }) as Hook;
  } catch {
    return failure(401, "Invalid webhook");
  }
  const { user, sms } = event ?? {};
  if (!user || user.id !== allowed || !user.email_confirmed_at || user.is_anonymous ||
      typeof sms?.otp !== "string" || !/^\d{6}$/.test(sms.otp) || sms.sms_type) return blocked();
  const current = mainland(user.phone);
  const next = mainland(user.new_phone);
  const recipient = mainland(sms.phone);
  if (sms.phone !== undefined && !recipient) return blocked();

  // A pending change can coexist with a login. Never send a login OTP to the pending number.
  let action: "bind" | "login" | "rebind";
  let phone: string;
  let target: string | undefined;
  if (!user.phone && !user.phone_confirmed_at && next && (!recipient || next === recipient)) {
    action = "bind";
    phone = next;
  } else if (current && user.phone_confirmed_at && (recipient === current || (!recipient && !user.new_phone))) {
    action = "login";
    phone = current;
  } else if (current && user.phone_confirmed_at && next && next !== current && recipient === next) {
    action = "rebind";
    phone = next;
    target = await targetMac(allowed, current, next);
  } else {
    return blocked();
  }
  if (!await reserve(action, target)) return limited();
  const template = { bind: "100004", login: "100001", rebind: "100002" }[action];
  if (await deliver(template, phone, sms.otp, config("ALIYUN_ACCESS_KEY_ID"), config("ALIYUN_ACCESS_KEY_SECRET"))) {
    return reply({});
  }
  return failure(502, "SMS delivery not confirmed");
}

export async function receive(req: Request) {
  const path = new URL(req.url).pathname.replace(/\/+$/, "");
  const probe = path.endsWith("/capabilities") && req.method === "GET";
  if (req.method !== "POST" && !probe) return failure(405, "POST required");
  const signingKey = config("SEND_SMS_HOOK_SECRET");
  const allowed = config("HOSHI_SMS_TEST_UID");
  if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(allowed) ||
      !/^(?:v1,)?whsec_[A-Za-z0-9+/]{32,}={0,2}$/.test(signingKey) ||
      !["ALIYUN_ACCESS_KEY_ID", "ALIYUN_ACCESS_KEY_SECRET", "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_ANON_KEY"].every(config)) {
    return failure(503, "Service not configured");
  }
  try {
    if (probe) {
      const ready = await reserve("probe");
      return reply({ phone_login: ready, phone_rebind: ready });
    }
    if (path.endsWith("/rebind-email")) return await rebindEmail(req, allowed);
    return await smsHook(req, signingKey, allowed);
  } catch {
    // Do not log payloads, upstream responses, tokens, or OTPs. Never auto-retry.
    return failure(503, "Service unavailable");
  }
}

Deno.serve(receive);
