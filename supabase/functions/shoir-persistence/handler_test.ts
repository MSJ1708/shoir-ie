// Runs the real request handler in index.ts against an in-memory stand-in for
// the database service. Nothing here opens a network connection, and the
// project address is a name that cannot resolve.
//
//   deno test --allow-env supabase/functions/shoir-persistence/handler_test.ts

const SERVICE_KEY = "test-service-role-key-0123456789-not-a-real-key";
const APP_SECRET = "test-application-server-secret-0123456789";
const PASSWORD = "correct-horse-battery";
const SALT = "ab".repeat(16);
const ITERATIONS = 200_000;
const TOKEN = "cd".repeat(32);
const THROTTLE = "rpc/shoir_check_login_throttle";

type Seen = {
  method: string;
  table: string;
  query: URLSearchParams;
  body: Record<string, unknown> | null;
};
type Answer = { status?: number; rows?: unknown[] };
type Rule = (seen: Seen) => Answer | undefined;

let seenRequests: Seen[] = [];
let rules: Rule[] = [];

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

function same(actual: unknown, expected: unknown, what: string) {
  assert(
    JSON.stringify(actual) === JSON.stringify(expected),
    `${what}: expected ${JSON.stringify(expected)}, got ${
      JSON.stringify(actual)
    }.`,
  );
}

function toHex(bytes: ArrayBuffer): string {
  return Array.from(new Uint8Array(bytes)).map((b) =>
    b.toString(16).padStart(2, "0")
  ).join("");
}

async function derive(password: string, saltHex: string): Promise<string> {
  const salt = new Uint8Array(saltHex.length / 2);
  for (let i = 0; i < salt.length; i++) {
    salt[i] = parseInt(saltHex.slice(i * 2, i * 2 + 2), 16);
  }
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  return toHex(
    await crypto.subtle.deriveBits(
      { name: "PBKDF2", hash: "SHA-256", salt, iterations: ITERATIONS },
      key,
      256,
    ),
  );
}

async function sha256Hex(text: string): Promise<string> {
  return toHex(
    await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)),
  );
}

function answerFor(seen: Seen): Answer {
  for (const rule of rules) {
    const answer = rule(seen);
    if (answer) return answer;
  }
  if (seen.table === THROTTLE) return { rows: [{ blocked: false }] };
  return {};
}

/** The database service as the handler sees it: a REST address answering by rule. */
async function fakeFetch(
  input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  const request = new Request(input, init);
  const url = new URL(request.url);
  const text = await request.text();
  const seen: Seen = {
    method: request.method,
    table: url.pathname.replace("/rest/v1/", ""),
    query: url.searchParams,
    body: text ? JSON.parse(text) : null,
  };
  seenRequests.push(seen);
  const answer = answerFor(seen);
  const json = { "Content-Type": "application/json" };
  if (answer.status !== undefined && answer.status >= 400) {
    return new Response(
      JSON.stringify({ code: "XX000", message: "stand-in failure" }),
      { status: answer.status, headers: json },
    );
  }
  const rows = answer.rows ?? [];
  if (seen.table.startsWith("rpc/")) {
    return new Response(JSON.stringify(rows[0] ?? null), {
      status: 200,
      headers: json,
    });
  }
  const asksForRows = request.method === "GET" ||
    (request.headers.get("prefer") || "").includes("return=representation");
  if (!asksForRows) {
    return new Response(null, {
      status: request.method === "POST" ? 201 : 204,
    });
  }
  const asksForObject = (request.headers.get("accept") || "").includes(
    "vnd.pgrst.object",
  );
  if (asksForObject && rows.length === 0) {
    return new Response(
      JSON.stringify({ code: "PGRST116", message: "no rows" }),
      { status: 406, headers: json },
    );
  }
  return new Response(JSON.stringify(asksForObject ? rows[0] : rows), {
    status: request.method === "POST" ? 201 : 200,
    headers: json,
  });
}

// The handler reads its settings when it loads and keeps one database client for
// good, so the stand-in must be in place before it is loaded.
Deno.env.set("SUPABASE_URL", "http://database.invalid");
Deno.env.set("SUPABASE_SERVICE_ROLE_KEY", SERVICE_KEY);
Deno.env.set("SHOIR_APP_SERVER_SECRET", APP_SECRET);
globalThis.fetch = fakeFetch;

let handler: (request: Request) => Response | Promise<Response> = () => {
  throw new Error("The handler was not registered.");
};
const realServe = Deno.serve;
Deno.serve = ((registered: typeof handler) => {
  handler = registered;
  return {};
}) as unknown as typeof Deno.serve;
await import("./index.ts");
Deno.serve = realServe;

const ACCOUNT_HASH = SALT + "$" + await derive(PASSWORD, SALT);

function inThirtyDays(): string {
  return new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString();
}

function account(extra: Record<string, unknown> = {}) {
  return {
    username: "Alice",
    username_lc: "alice",
    password_hash: ACCOUNT_HASH,
    role: "Customer",
    tier: "Starter Tier ($29)",
    active: true,
    email: "alice@example.test",
    subscription_expires_at: inThirtyDays(),
    ...extra,
  };
}

/** Accounts looked up by name, as the handler asks for them. */
function accountsRule(...stored: Record<string, unknown>[]): Rule {
  return (seen) => {
    if (seen.method !== "GET" || seen.table !== "shoir_accounts") return;
    const wanted = (seen.query.get("username_lc") || "").replace(/^eq\./, "");
    return { rows: stored.filter((row) => row.username_lc === wanted) };
  };
}

/** Any session token belongs to this customer. */
function sessionRule(
  usernameLc = "alice",
  scope = "workspace",
  expiresAt = inThirtyDays(),
): Rule {
  return (seen) => {
    if (seen.method !== "GET" || seen.table !== "shoir_sessions") return;
    return {
      rows: [{ username_lc: usernameLc, expires_at: expiresAt, scope }],
    };
  };
}

function scenario(name: string, setup: Rule[], run: () => Promise<void>) {
  Deno.test(name, async () => {
    seenRequests = [];
    rules = setup;
    await run();
  });
}

async function call(
  body: Record<string, unknown>,
  headers: Record<string, string> = {},
) {
  const response = await handler(
    new Request("http://function.test/", {
      method: "POST",
      headers: { "content-type": "application/json", ...headers },
      body: JSON.stringify(body),
    }),
  );
  const text = await response.text();
  return {
    status: response.status,
    headers: response.headers,
    json: text ? JSON.parse(text) : null,
  };
}

function sent(method: string, table: string): Seen[] {
  return seenRequests.filter((s) => s.method === method && s.table === table);
}

function attemptLimitsSeen(): unknown[] {
  return sent("POST", THROTTLE).filter((s) => s.body?.p_mode === "attempt")
    .map((s) => s.body?.p_max_attempts);
}

/** The hashed limit keys of one mode, in the order they were sent. */
function throttleKeys(mode: "attempt" | "clear"): string[] {
  const keys = sent("POST", THROTTLE).filter((s) => s.body?.p_mode === mode)
    .map((s) => String(s.body?.p_key_hash));
  for (const key of keys) {
    assert(/^[0-9a-f]{64}$/.test(key), "A limit key is not a SHA-256 value.");
  }
  return keys;
}

/** The limit keys that one refused sign-in counts against. */
async function keysCountedFor(
  username: string,
  headers: Record<string, string>,
): Promise<string[]> {
  seenRequests = [];
  await call(signIn("not-the-password", username), headers);
  return throttleKeys("attempt");
}

/** For each limit in turn, whether two sign-ins count against the same key. */
function sharedKeys(first: string[], second: string[]): boolean[] {
  same(first.length, second.length, "number of limits");
  return first.map((key, position) => key === second[position]);
}

async function countKeyDerivations(run: () => Promise<void>): Promise<number> {
  const subtle = crypto.subtle as unknown as Record<string, unknown>;
  const original = (crypto.subtle.deriveBits as (...a: unknown[]) => unknown)
    .bind(crypto.subtle);
  let count = 0;
  subtle.deriveBits = (...args: unknown[]) => {
    count++;
    return original(...args);
  };
  try {
    await run();
  } finally {
    delete subtle.deriveBits;
  }
  return count;
}

const signIn = (password = PASSWORD, username = "alice") => ({
  action: "login",
  username,
  password,
});
const fromOneAddress = { "cf-connecting-ip": "203.0.113.9" };
/** Headers of the application server, which names the visitor it is serving. */
const namedBy = (visitor: string) => ({
  ...fromOneAddress,
  "x-shoir-visitor": visitor,
  "x-shoir-app-secret": APP_SECRET,
});
const FIRST_VISITOR = "ab".repeat(32);
const SECOND_VISITOR = "ba".repeat(32);

// SEC-36: no cross-origin permission.

scenario(
  "SEC-36: no answer carries a cross-origin permission",
  [accountsRule(account())],
  async () => {
    const refused = await call(signIn("not-the-password"));
    const accepted = await call(signIn());
    const preflight = await handler(
      new Request("http://function.test/", {
        method: "OPTIONS",
        headers: {
          origin: "https://elsewhere.example",
          "access-control-request-method": "POST",
        },
      }),
    );
    await preflight.text();
    same(accepted.status, 200, "accepted sign-in status");
    same(refused.status, 401, "refused sign-in status");
    const answers = [
      ["refused sign-in", refused.headers],
      ["accepted sign-in", accepted.headers],
      ["preflight", preflight.headers],
    ] as const;
    for (const [name, headers] of answers) {
      assert(
        headers.get("access-control-allow-origin") === null,
        `The ${name} answer allows other web sites to read it.`,
      );
      assert(
        headers.get("access-control-allow-headers") === null,
        `The ${name} answer lists headers that other web sites may send.`,
      );
    }
    assert(
      (accepted.headers.get("content-type") || "").includes(
        "application/json",
      ),
      "The answer is no longer JSON.",
    );
  },
);

// SEC-35: the same work for a name that does not exist.

scenario(
  "SEC-35: an unknown name costs the same password work and gets the same answer",
  [accountsRule(account())],
  async () => {
    let unknown: Awaited<ReturnType<typeof call>> | undefined;
    let wrong: Awaited<ReturnType<typeof call>> | undefined;
    const unknownWork = await countKeyDerivations(async () => {
      unknown = await call(signIn("whatever-it-is", "nobody"));
    });
    const wrongWork = await countKeyDerivations(async () => {
      wrong = await call(signIn("whatever-it-is", "alice"));
    });
    same(unknownWork, 1, "password work for an unknown name");
    same(wrongWork, 1, "password work for a wrong password");
    same(unknown?.status, 401, "status for an unknown name");
    same(wrong?.status, 401, "status for a wrong password");
    same(unknown?.json, wrong?.json, "answer for an unknown name");
    same(
      unknown?.json,
      { error: "Invalid username or password." },
      "answer text",
    );
  },
);

scenario(
  "SEC-35: a switched-off account is refused with the same answer and no session",
  [accountsRule(account({ active: false }))],
  async () => {
    const result = await call(signIn());
    same(result.status, 401, "status");
    same(result.json, { error: "Invalid username or password." }, "answer");
    same(sent("POST", "shoir_sessions").length, 0, "sessions created");
  },
);

// SEC-37: ended sessions are removed at sign-in, for that customer only.

scenario(
  "SEC-37: signing in removes that customer's ended sessions and no one else's",
  [accountsRule(account(), account({ username_lc: "bob", username: "Bob" }))],
  async () => {
    const result = await call(signIn());
    same(result.status, 200, "status");
    assert(
      typeof result.json?.token === "string" && result.json.token.length === 64,
      "No session token was returned.",
    );
    const removals = sent("DELETE", "shoir_sessions");
    same(removals.length, 1, "removals");
    same(removals[0].query.get("username_lc"), "eq.alice", "customer filter");
    assert(
      (removals[0].query.get("expires_at") || "").startsWith("lt."),
      "The removal is not limited to sessions that have ended.",
    );
  },
);

scenario(
  "SEC-37: a failed clean-up does not stop the sign-in",
  [
    (seen) =>
      seen.method === "DELETE" && seen.table === "shoir_sessions"
        ? { status: 500 }
        : undefined,
    accountsRule(account()),
  ],
  async () => {
    const result = await call(signIn());
    same(result.status, 200, "status");
    assert(result.json?.ok === true, "The sign-in was refused.");
    assert(
      typeof result.json?.token === "string",
      "No session token was returned.",
    );
  },
);

scenario(
  "SEC-37: a refused sign-in removes nothing",
  [accountsRule(account())],
  async () => {
    const result = await call(signIn("not-the-password"));
    same(result.status, 401, "status");
    same(sent("DELETE", "shoir_sessions").length, 0, "removals");
  },
);

// SEC-15 and R2-16: sign-in limits, and an outage is not a wrong password.

scenario(
  "SEC-15: a busy protection service is reported as busy and nothing is checked",
  [
    (seen) => seen.table === THROTTLE ? { status: 500 } : undefined,
    accountsRule(account()),
  ],
  async () => {
    const result = await call(signIn());
    same(result.status, 503, "status");
    assert(
      String(result.json?.error).includes("temporarily unavailable"),
      "The answer does not say the service is busy.",
    );
    same(sent("GET", "shoir_accounts").length, 0, "account lookups");
    same(sent("POST", "shoir_sessions").length, 0, "sessions created");
  },
);

scenario(
  "SEC-15: a reached limit is reported as too many attempts and nothing is checked",
  [
    (seen) =>
      seen.table === THROTTLE ? { rows: [{ blocked: true }] } : undefined,
    accountsRule(account()),
  ],
  async () => {
    const result = await call(signIn());
    same(result.status, 429, "status");
    assert(
      String(result.json?.error).includes("Too many sign-in attempts"),
      "The answer does not say there were too many attempts.",
    );
    same(sent("GET", "shoir_accounts").length, 0, "account lookups");
  },
);

scenario(
  "R2-16: a caller that does not prove who it is keeps the small address limit",
  [accountsRule(account())],
  async () => {
    await call(signIn("not-the-password"), fromOneAddress);
    same(attemptLimitsSeen(), [8, 30], "limits without a named visitor");
  },
);

scenario(
  "R2-16: a visitor named with the wrong secret is not accepted",
  [accountsRule(account())],
  async () => {
    await call(signIn("not-the-password"), {
      ...fromOneAddress,
      "x-shoir-visitor": "ab".repeat(32),
      "x-shoir-app-secret": "x".repeat(40),
    });
    same(attemptLimitsSeen(), [8, 30], "limits with the wrong secret");
  },
);

scenario(
  "SEC-15: a visitor named by the application server is counted on its own",
  [accountsRule(account())],
  async () => {
    await call(signIn("not-the-password"), {
      ...fromOneAddress,
      "x-shoir-visitor": "ab".repeat(32),
      "x-shoir-app-secret": APP_SECRET,
    });
    same(attemptLimitsSeen(), [8, 60, 60, 600], "limits with a named visitor");
  },
);

scenario(
  "SEC-15: two accounts at one address have their own limits",
  [accountsRule(account(), account({ username_lc: "bob", username: "Bob" }))],
  async () => {
    const alice = await keysCountedFor("alice", fromOneAddress);
    const bob = await keysCountedFor("bob", fromOneAddress);
    // The limits are: the account, the address.
    same(sharedKeys(alice, bob), [false, true], "keys shared by two accounts");
  },
);

scenario(
  "SEC-15: named visitors and accounts are counted apart",
  [accountsRule(account(), account({ username_lc: "bob", username: "Bob" }))],
  async () => {
    const alice = await keysCountedFor("alice", namedBy(FIRST_VISITOR));
    const bob = await keysCountedFor("bob", namedBy(FIRST_VISITOR));
    const elsewhere = await keysCountedFor("alice", namedBy(SECOND_VISITOR));
    // The limits are: the account for this visitor, the account in total, the
    // visitor, the address.
    same(
      sharedKeys(alice, bob),
      [false, false, true, true],
      "keys shared by two accounts of one visitor",
    );
    same(
      sharedKeys(alice, elsewhere),
      [false, true, false, true],
      "keys shared by two visitors of one account",
    );
  },
);

scenario(
  "SEC-15: a successful sign-in clears the count of that account and no shared one",
  [accountsRule(account())],
  async () => {
    for (const headers of [fromOneAddress, namedBy(FIRST_VISITOR)]) {
      seenRequests = [];
      const refused = await call(signIn("not-the-password"), headers);
      same(refused.status, 401, "refused sign-in status");
      same(throttleKeys("clear"), [], "keys cleared by a refused sign-in");

      seenRequests = [];
      const accepted = await call(signIn(), headers);
      same(accepted.status, 200, "accepted sign-in status");
      // The first limit is the account's own; the others are shared or totals.
      const [ownKey] = throttleKeys("attempt");
      same(throttleKeys("clear"), [ownKey], "keys cleared by a sign-in");
    }
  },
);

// SEC-20: a save names the revision it read.

const saveBody = (extra: Record<string, unknown> = {}) => ({
  action: "workspace_save",
  token: TOKEN,
  username: "alice",
  state_json: { notes: "synthetic" },
  ...extra,
});
const BASE = "2026-12-01T00:00:00.000Z";
const NEWER = "2026-12-02T00:00:00.000Z";
const SAVED_TEXT = '{"notes":"synthetic"}';

/** The new revision must be the time of this save, not the one it replaces. */
function assertSavedNow(value: unknown) {
  const age = Date.now() - Date.parse(String(value));
  assert(
    age >= 0 && age < 60_000,
    `The saved revision is not the current time: ${value}.`,
  );
}

scenario(
  "SEC-20: a save of the revision the client read replaces it",
  [
    (seen) =>
      seen.method === "PATCH" && seen.table === "shoir_workspace_states"
        ? { rows: [{ updated_at: NEWER }] }
        : undefined,
    sessionRule(),
    accountsRule(account()),
  ],
  async () => {
    const result = await call(saveBody({ base_updated_at: BASE }));
    same(result.status, 200, "status");
    same(result.json, { ok: true, updated_at: NEWER }, "answer");
    const updates = sent("PATCH", "shoir_workspace_states");
    same(updates.length, 1, "updates");
    same(updates[0].query.get("username_lc"), "eq.alice", "customer filter");
    same(updates[0].query.get("updated_at"), `eq.${BASE}`, "revision filter");
    same(updates[0].body?.state_json, SAVED_TEXT, "saved workspace");
    assertSavedNow(updates[0].body?.updated_at);
    same(sent("POST", "shoir_workspace_states").length, 0, "upserts");
  },
);

scenario(
  "SEC-20: a save of an older revision is refused and writes nothing else",
  [sessionRule(), accountsRule(account())],
  async () => {
    const result = await call(saveBody({ base_updated_at: BASE }));
    same(result.status, 409, "status");
    same(result.json, { error: "WORKSPACE_CONFLICT" }, "answer");
    same(sent("POST", "shoir_workspace_states").length, 0, "upserts");
    same(sent("PATCH", "shoir_workspace_states").length, 1, "update attempts");
  },
);

scenario(
  "SEC-20: a client that names no revision keeps the earlier last-save-wins rule",
  [
    (seen) =>
      seen.method === "POST" && seen.table === "shoir_workspace_states"
        ? { rows: [{ updated_at: NEWER }] }
        : undefined,
    sessionRule(),
    accountsRule(account()),
  ],
  async () => {
    const result = await call(saveBody());
    same(result.status, 200, "status");
    same(result.json, { ok: true, updated_at: NEWER }, "answer");
    const upserts = sent("POST", "shoir_workspace_states");
    same(upserts.length, 1, "upserts");
    same(upserts[0].query.get("on_conflict"), "username_lc", "conflict column");
    same(upserts[0].body?.username_lc, "alice", "saved customer");
    same(upserts[0].body?.state_json, SAVED_TEXT, "saved workspace");
    assertSavedNow(upserts[0].body?.updated_at);
    same(sent("PATCH", "shoir_workspace_states").length, 0, "updates");
  },
);

scenario(
  "SEC-20: a revision that is not a date is refused before anything is written",
  [sessionRule(), accountsRule(account())],
  async () => {
    const result = await call(saveBody({ base_updated_at: "yesterday" }));
    same(result.status, 400, "status");
    same(result.json, { error: "base_updated_at must be a date." }, "answer");
    same(sent("PATCH", "shoir_workspace_states").length, 0, "updates");
    same(sent("POST", "shoir_workspace_states").length, 0, "upserts");
  },
);

scenario(
  "SEC-20: a session of another customer cannot save to this workspace",
  [
    sessionRule("bob"),
    accountsRule(account(), account({ username_lc: "bob" })),
  ],
  async () => {
    const result = await call(saveBody({ base_updated_at: BASE }));
    same(result.status, 401, "status");
    same(result.json, { error: "Unauthorized session." }, "answer");
    same(sent("PATCH", "shoir_workspace_states").length, 0, "updates");
    same(sent("POST", "shoir_workspace_states").length, 0, "upserts");
  },
);

scenario(
  "SEC-20: a session past its end time can neither load nor save",
  [
    sessionRule("alice", "workspace", "2026-01-01T00:00:00.000Z"),
    accountsRule(account()),
  ],
  async () => {
    const attempts = [
      { action: "workspace_load", token: TOKEN, username: "alice" },
      saveBody(),
      saveBody({ base_updated_at: BASE }),
    ];
    for (const body of attempts) {
      const result = await call(body);
      same(result.status, 401, "status");
      same(result.json, { error: "Unauthorized session." }, "answer");
    }
    same(
      seenRequests.filter((s) => s.table === "shoir_workspace_states").length,
      0,
      "workspace requests",
    );
  },
);

scenario(
  "SEC-20: a session is looked up by the SHA-256 of its token",
  [sessionRule(), accountsRule(account())],
  async () => {
    const result = await call({
      action: "workspace_load",
      token: TOKEN,
      username: "alice",
    });
    same(result.status, 200, "status");
    const lookups = sent("GET", "shoir_sessions");
    same(lookups.length, 1, "session lookups");
    same(
      lookups[0].query.get("token_hash"),
      `eq.${await sha256Hex(TOKEN)}`,
      "token filter",
    );
  },
);

// SEC-41: changing a password.

const changeBody = (extra: Record<string, unknown> = {}) => ({
  action: "change_password",
  token: TOKEN,
  username: "alice",
  password: PASSWORD,
  new_password: "a-new-long-password",
  ...extra,
});

scenario(
  "SEC-41: a wrong current password changes nothing and ends no session",
  [sessionRule(), accountsRule(account())],
  async () => {
    const result = await call(changeBody({ password: "not-the-password" }));
    same(result.status, 403, "status");
    same(
      result.json,
      { error: "The current password is not correct." },
      "answer",
    );
    same(sent("PATCH", "shoir_accounts").length, 0, "account updates");
    same(sent("DELETE", "shoir_sessions").length, 0, "session removals");
  },
);

scenario(
  "SEC-41: a new password is stored as a fresh hash and the other sessions end",
  [sessionRule(), accountsRule(account())],
  async () => {
    const result = await call(changeBody());
    same(result.status, 200, "status");
    same(result.json, { ok: true, other_sessions_ended: true }, "answer");
    const updates = sent("PATCH", "shoir_accounts");
    same(updates.length, 1, "account updates");
    same(updates[0].query.get("username_lc"), "eq.alice", "customer filter");
    const stored = String(updates[0].body?.password_hash);
    assert(
      /^[0-9a-f]{32}\$[0-9a-f]{64}$/.test(stored),
      "Unexpected hash form.",
    );
    assert(stored !== ACCOUNT_HASH, "The old hash was stored again.");
    const [salt, hash] = stored.split("$");
    same(hash, await derive("a-new-long-password", salt), "stored hash");
    const removals = sent("DELETE", "shoir_sessions");
    same(removals.length, 1, "session removals");
    same(removals[0].query.get("username_lc"), "eq.alice", "customer filter");
    same(
      removals[0].query.get("token_hash"),
      `neq.${await sha256Hex(TOKEN)}`,
      "the current session is kept",
    );
  },
);

scenario(
  "SEC-41: a new password that is too short is refused before anything is written",
  [sessionRule(), accountsRule(account())],
  async () => {
    const result = await call(changeBody({ new_password: "short" }));
    same(result.status, 400, "status");
    same(
      result.json,
      { error: "Password must be between 8 and 128 characters." },
      "answer",
    );
    same(sent("PATCH", "shoir_accounts").length, 0, "account updates");
    same(sent("DELETE", "shoir_sessions").length, 0, "session removals");
  },
);

scenario(
  "SEC-41: a password change is limited and changes nothing when the limit is reached",
  [
    (seen) =>
      seen.table === THROTTLE ? { rows: [{ blocked: true }] } : undefined,
    sessionRule(),
    accountsRule(account()),
  ],
  async () => {
    // The current password is right, so only the limit can refuse this.
    const result = await call(changeBody());
    same(result.status, 429, "status");
    same(
      result.json,
      { error: "Too many attempts. Please wait and try again." },
      "answer",
    );
    same(attemptLimitsSeen(), [8], "limits");
    same(sent("PATCH", "shoir_accounts").length, 0, "account updates");
    same(sent("DELETE", "shoir_sessions").length, 0, "session removals");
  },
);

// SEC-23: registration and renewal are validated and limited.

const REGISTER_NOTICES = {
  terms_accepted: true,
  terms_version: "2026-10-21-beta-v1",
  privacy_policy_version: "2026-10-21-v1",
  refund_policy_version: "2026-10-23-v2",
  cookie_policy_version: "2026-10-21-v1",
};
const registerBody = (extra: Record<string, unknown> = {}) => ({
  action: "register_request",
  username: "newcustomer",
  password: "a-long-enough-password",
  email: "new@example.test",
  tier: "Starter Tier ($29)",
  payment_method: "STC Pay (QR)",
  transaction_id: "TX-0001",
  ...REGISTER_NOTICES,
  ...extra,
});
const renewBody = (extra: Record<string, unknown> = {}) => ({
  action: "renew_request",
  token: TOKEN,
  username: "alice",
  transaction_id: "TX-0002",
  tier: "Starter Tier ($29)",
  payment_method: "STC Pay (QR)",
  ...extra,
});

scenario(
  "SEC-23: the Research Pack alone cannot be registered as a plan",
  [],
  async () => {
    const result = await call(
      registerBody({ tier: "Research Pack ($30 add-on)" }),
    );
    same(result.status, 400, "status");
    same(result.json, { error: "Select a valid subscription tier." }, "answer");
    same(
      sent("POST", "rpc/shoir_create_registration_request").length,
      0,
      "requests",
    );
  },
);

scenario(
  "SEC-23: a base plan with the Research Pack is not offered at registration",
  [],
  async () => {
    const result = await call(
      registerBody({
        tier: "Starter Tier ($29) + Research Pack ($30 add-on)",
      }),
    );
    same(result.status, 400, "status");
    same(result.json, { error: "Select a valid subscription tier." }, "answer");
    same(
      sent("POST", "rpc/shoir_create_registration_request").length,
      0,
      "requests",
    );
  },
);

scenario(
  "SEC-23: a registration is limited and stores nothing when the limit is reached",
  [(seen) =>
    seen.table === THROTTLE ? { rows: [{ blocked: true }] } : undefined],
  async () => {
    const result = await call(registerBody(), fromOneAddress);
    same(result.status, 429, "status");
    assert(
      String(result.json?.error).includes("Too many registration requests"),
      "The answer does not say there were too many requests.",
    );
    same(
      sent("POST", "rpc/shoir_create_registration_request").length,
      0,
      "requests",
    );
  },
);

for (
  const [label, extra, text] of [
    [
      "a plan that is not on sale",
      { tier: "Platinum Tier ($999)" },
      "Select a base plan",
    ],
    [
      "the Research Pack on its own",
      { tier: "Research Pack ($30 add-on)" },
      "Select a base plan",
    ],
    [
      "a payment method that is not offered",
      { payment_method: "Cash" },
      "payment method or payment reference is not valid",
    ],
    [
      "a payment reference that is too long",
      { transaction_id: "x".repeat(129) },
      "payment method or payment reference is not valid",
    ],
  ] as const
) {
  scenario(
    `SEC-23: a renewal with ${label} is refused and stores nothing`,
    [sessionRule("alice", "renewal"), accountsRule(account())],
    async () => {
      const result = await call(renewBody(extra));
      same(result.status, 400, "status");
      assert(
        String(result.json?.error).includes(text),
        `Unexpected answer: ${JSON.stringify(result.json)}`,
      );
      same(sent("POST", "shoir_subscription_requests").length, 0, "requests");
    },
  );
}

scenario(
  "SEC-23: a renewal is limited and stores nothing when the limit is reached",
  [
    (seen) =>
      seen.table === THROTTLE ? { rows: [{ blocked: true }] } : undefined,
    sessionRule("alice", "renewal"),
    accountsRule(account()),
  ],
  async () => {
    const result = await call(renewBody());
    same(result.status, 429, "status");
    assert(
      String(result.json?.error).includes("Too many renewal requests"),
      "The answer does not say there were too many requests.",
    );
    same(sent("POST", "shoir_subscription_requests").length, 0, "requests");
  },
);

scenario(
  "SEC-23: a base plan with the Research Pack is accepted for renewal",
  [
    (seen) =>
      seen.method === "POST" && seen.table === "shoir_subscription_requests"
        ? { rows: [{ id: 7 }] }
        : undefined,
    sessionRule("alice", "renewal"),
    accountsRule(account()),
  ],
  async () => {
    const plan = "Mid-Tier Pro ($79) + Research Pack ($30 add-on)";
    const result = await call(renewBody({ tier: plan }));
    same(result.status, 200, "status");
    same(
      result.json,
      { ok: true, request_id: 7, proof_uploaded: false },
      "answer",
    );
    const stored = sent("POST", "shoir_subscription_requests");
    same(stored.length, 1, "requests");
    same(stored[0].body?.tier, plan, "stored plan");
    same(stored[0].body?.username_lc, "alice", "stored customer");
  },
);
