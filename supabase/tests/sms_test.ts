// Offline only. Never pass real environment variables or grant network access.
import { Webhook } from "npm:standardwebhooks@1.1.1";

const uid = crypto.randomUUID();
const fakeSecret = "whsec_" + btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32))));
const env: Record<string, string> = {
  SEND_SMS_HOOK_SECRET: "v1," + fakeSecret, HOSHI_SMS_TEST_UID: uid,
  ALIYUN_ACCESS_KEY_ID: "dummy", ALIYUN_ACCESS_KEY_SECRET: crypto.randomUUID(),
  SUPABASE_URL: "https://example.invalid", SUPABASE_ANON_KEY: "demo",
  SUPABASE_SERVICE_ROLE_KEY: crypto.randomUUID(),
};
Deno.env.get = (key) => env[key];
Deno.serve = (() => ({})) as unknown as typeof Deno.serve;
const { receive } = await import("../functions/hoshi-bind-sms/index.ts");
const oldPhone = "8613" + "0".repeat(9);
const newPhone = "8615" + "0".repeat(9);
const user = {
  id: uid, email: "trial@example.invalid", email_confirmed_at: new Date().toISOString(),
  phone: oldPhone, phone_confirmed_at: new Date().toISOString(),
};
const otp = "012345";
const base = "https://example.invalid/functions/v1/hoshi-bind-sms";
function signed(account: unknown, dest: string, age = 0) {
  const id = crypto.randomUUID();
  const stamp = new Date(Date.now() - age * 1000);
  const body = JSON.stringify({ user: account, sms: { phone: dest, otp } });
  return new Request(base, { method: "POST", body, headers: {
    "webhook-id": id, "webhook-timestamp": String(Math.floor(stamp.getTime() / 1000)),
    "webhook-signature": new Webhook(fakeSecret).sign(id, stamp, body),
  } });
}
function proof(code = otp) {
  return new Request(base + "/rebind-email", { method: "POST",
    headers: { authorization: "Bearer dummy" }, body: JSON.stringify({ code, phone: "+" + newPhone }) });
}
function check(condition: boolean) {
  if (!condition) throw new Error("Check failed");
}
const deliveries: URLSearchParams[] = [];
let grant = "", outage = false, reject = false, swapped = false, limited = false;
globalThis.fetch = async (url, init) => {
  const path = new URL(String(url));
  if (path.hostname === "dypnsapi.aliyuncs.com") {
    const body = new URLSearchParams(String(init?.body));
    check(init?.redirect === "error" && new Headers(init.headers).has("authorization"));
    check(JSON.parse(body.get("TemplateParam")!).code === otp);
    deliveries.push(body);
    return Response.json({ Code: "OK", Success: !reject });
  }
  check(path.hostname === "example.invalid");
  if (path.pathname === "/auth/v1/user") return Response.json(user);
  if (path.pathname === "/auth/v1/verify") {
    const data = JSON.parse(String(init?.body));
    check(data.email === user.email && data.type === "email");
    if (data.token !== otp) return new Response(null, { status: 422 });
    return Response.json({ access_token: "fake", refresh_token: "fake-refresh", expires_in: 3600,
      user: swapped ? { ...user, id: crypto.randomUUID() } : user });
  }
  check(path.pathname === "/rest/v1/rpc/hoshi_sms_check");
  if (outage) return new Response(null, { status: 503 });
  const { operation, target } = JSON.parse(String(init?.body));
  if (operation === "grant") grant = target;
  return Response.json(!limited && (operation !== "rebind" || (grant && grant === target)));
};

Deno.test("metadata check, signatures, identity, delivery routing and rebind gate", async () => {
  async function status(req: Request, expected: number) {
    const res = await receive(req);
    if (res.status !== expected) throw new Error("Unexpected status " + res.status + " expected " + expected);
    const body = await res.text();
    if (res.status !== 200) check(![otp, uid, newPhone, user.email, fakeSecret].some(s => body.includes(s)));
    return body;
  }
  const account = { ...user, new_phone: newPhone };
  const first = { ...account, phone: null, phone_confirmed_at: null };
  const caps = JSON.parse(await status(new Request(base + "/capabilities"), 200));
  check(caps.phone_login && caps.phone_rebind);
  await status(new Request(base), 405);
  await status(new Request(base, { method: "POST" }), 401);
  const altered = signed(user, oldPhone);
  altered.headers.set("webhook-id", crypto.randomUUID());
  await status(altered, 401);
  await status(signed(user, oldPhone, 90), 401);
  await status(signed({ ...user, id: crypto.randomUUID() }, oldPhone), 403);
  await status(signed({ ...user, email_confirmed_at: null }, oldPhone), 403);
  await status(signed({ ...user, phone_confirmed_at: null }, oldPhone), 403);
  await status(signed(first, oldPhone), 403);
  await status(signed(account, newPhone), 429);
  check(!deliveries.length);
  await status(signed(first, newPhone), 200);
  await status(signed(user, oldPhone), 200);
  await status(signed(account, oldPhone), 200);
  await status(proof("123456"), 400);
  swapped = true;
  await status(proof(), 403);
  swapped = false;
  check(!grant);
  await status(proof(), 200);
  check(/^[0-9a-f]{64}$/.test(grant));
  await status(signed({ ...account, new_phone: "8618" + "0".repeat(9) }, "8618" + "0".repeat(9)), 429);
  await status(signed(account, newPhone), 200);
  check(deliveries.map(d => d.get("TemplateCode")).join(",") === "100004,100001,100001,100002");
  check(deliveries[2].get("PhoneNumber") === oldPhone.slice(2));
  check(deliveries[3].get("PhoneNumber") === newPhone.slice(2));
  limited = true;
  await status(signed(user, oldPhone), 429);
  limited = false; outage = true;
  await status(signed(user, oldPhone), 503);
  check(deliveries.length === 4);
  outage = false; reject = true;
  await status(signed(user, oldPhone), 502);
  check(deliveries.length === 5);
  delete env.HOSHI_SMS_TEST_UID;
  await status(signed(user, oldPhone), 503);
});
