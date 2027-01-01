import {
  attemptLimits,
  isPlanOnSale,
  MAX_REQUEST_BODY_BYTES,
  MAX_WORKSPACE_STATE_BYTES,
  namedVisitor,
  normalizeWorkspaceStateJson,
  parseBaseRevision,
  publicErrorFor,
  PublicRequestError,
  readBoundedJsonObject,
} from "./security.ts";

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

async function expectPublicError(
  action: () => unknown | Promise<unknown>,
  expectedStatus: number,
  expectedText: string,
): Promise<void> {
  try {
    await action();
  } catch (error) {
    assert(error instanceof PublicRequestError, "Expected PublicRequestError.");
    assert(
      error.status === expectedStatus,
      `Expected status ${expectedStatus}, got ${error.status}.`,
    );
    assert(
      error.message.includes(expectedText),
      `Expected message to include "${expectedText}".`,
    );
    return;
  }
  throw new Error("Expected the action to reject.");
}

Deno.test("bounded JSON parser accepts a normal object", async () => {
  const request = new Request("https://example.invalid", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ action: "workspace_load", username: "test-user" }),
  });
  const parsed = await readBoundedJsonObject(request);
  assert(parsed.action === "workspace_load", "Action was not parsed.");
  assert(parsed.username === "test-user", "Username was not parsed.");
});

Deno.test("bounded JSON parser rejects invalid JSON and non-object JSON", async () => {
  const invalid = new Request("https://example.invalid", {
    method: "POST",
    body: "{not-json",
  });
  await expectPublicError(
    () => readBoundedJsonObject(invalid),
    400,
    "valid UTF-8 JSON",
  );

  const array = new Request("https://example.invalid", {
    method: "POST",
    body: "[]",
  });
  await expectPublicError(
    () => readBoundedJsonObject(array),
    400,
    "JSON object",
  );
});

Deno.test("bounded JSON parser enforces the actual streamed byte limit", async () => {
  const payload = JSON.stringify({ data: "x".repeat(128) });
  const request = new Request("https://example.invalid", {
    method: "POST",
    body: payload,
  });
  await expectPublicError(
    () => readBoundedJsonObject(request, 32),
    413,
    "size limit",
  );
  assert(
    MAX_REQUEST_BODY_BYTES > payload.length,
    "Default limit should allow this small fixture.",
  );
});

Deno.test("workspace JSON accepts objects and keeps a missing state recoverable", () => {
  const source = '{"project":"synthetic","revision":2}';
  assert(
    normalizeWorkspaceStateJson(source) === source,
    "Serialized object should be preserved.",
  );
  assert(
    normalizeWorkspaceStateJson(undefined) === "{}",
    "Missing state should normalize to an empty object.",
  );
  assert(
    normalizeWorkspaceStateJson({ project: "synthetic" }) ===
      '{"project":"synthetic"}',
    "Object input should serialize.",
  );
});

Deno.test("workspace JSON rejects malformed, non-object, and oversized state before replacement", async () => {
  await expectPublicError(
    () => normalizeWorkspaceStateJson("{broken"),
    400,
    "valid JSON",
  );
  await expectPublicError(
    () => normalizeWorkspaceStateJson("[1,2]"),
    400,
    "JSON object",
  );
  await expectPublicError(
    () => normalizeWorkspaceStateJson('{"value":"123456"}', 8),
    413,
    "size limit",
  );
  assert(
    MAX_WORKSPACE_STATE_BYTES > 8,
    "Default workspace limit should exceed the small test limit.",
  );
});

Deno.test("public error mapping does not expose internal infrastructure details", () => {
  const internal = publicErrorFor(
    new Error("postgres host=secret.internal password=do-not-leak"),
  );
  assert(
    internal.status === 500,
    "Unknown internal failures should remain server errors.",
  );
  assert(
    !internal.message.includes("secret.internal"),
    "Internal host leaked in response.",
  );
  assert(
    !internal.message.includes("do-not-leak"),
    "Internal secret leaked in response.",
  );

  const unauthorized = publicErrorFor(new Error("Unauthorized session."));
  assert(
    unauthorized.status === 401,
    "Unauthorized sessions should be 401.",
  );
  assert(
    unauthorized.message === "Unauthorized session.",
    "Expected stable public auth message.",
  );

  const invalidProof = publicErrorFor(
    new Error("Payment proof exceeds the 512 KiB limit."),
  );
  assert(
    invalidProof.status === 400,
    "Invalid proof should be a client error.",
  );
});

Deno.test("workspace revision is optional but must be a date", async () => {
  assert(parseBaseRevision(undefined) === null, "Older clients send none.");
  assert(parseBaseRevision(null) === null, "A first save has none.");
  const revision = "2026-01-02T03:04:05.678901+00:00";
  assert(parseBaseRevision(revision) === revision, "Kept to the microsecond.");
  for (const bad of ["", "latest", 5, {}, "2026-01-01" + " ".repeat(80)]) {
    await expectPublicError(
      () => parseBaseRevision(bad),
      400,
      "must be a date",
    );
  }
});

Deno.test("only plans on sale can be requested", () => {
  for (
    const plan of [
      "Starter Tier ($29)",
      "Enterprise Plus Tier ($399)",
      "Mid-Tier Pro ($79) + Research Pack ($30 add-on)",
    ]
  ) {
    assert(isPlanOnSale(plan), `${plan} is on sale.`);
  }
  for (
    const label of [
      "Research Pack ($30 add-on)",
      "Enterprise",
      "Enterprise Tier ($1)",
      "Enterprise Plus Tier ($399) + Enterprise Plus Tier ($399)",
      "Starter Tier ($29) + Research Pack ($30 add-on) + Enterprise Tier ($199)",
      "",
      null,
      ["Starter Tier ($29)"],
    ]
  ) {
    assert(!isPlanOnSale(label), `${JSON.stringify(label)} is not a plan.`);
  }
});

const VISITOR_A = "a".repeat(64);
const VISITOR_B = "b".repeat(64);

/** Attempts that pass before the first limit is reached, all from one source. */
function allowedAttempts(username: string, visitor: string | null) {
  const limits = attemptLimits("login", username, "203.0.113.1", visitor);
  return Math.min(...limits.map((limit) => limit.maxAttempts));
}

Deno.test("one visitor cannot lock an account for its owner", () => {
  assert(allowedAttempts("owner", VISITOR_A) === 8, "Guesses are limited.");
  const spent = new Map(
    attemptLimits("login", "owner", "203.0.113.1", VISITOR_A)
      .map((limit) => [limit.key, 8]),
  );
  for (
    const limit of attemptLimits("login", "owner", "203.0.113.1", VISITOR_B)
  ) {
    assert(
      (spent.get(limit.key) || 0) < limit.maxAttempts,
      `The owner is stopped by ${limit.key}.`,
    );
  }
});

Deno.test("customers behind one application server do not use up a shared limit", () => {
  const shared = attemptLimits("login", "customer", "203.0.113.1", VISITOR_A)
    .filter((limit) => limit.key.startsWith("ip:"));
  assert(
    shared.length === 1 && shared[0].maxAttempts >= 600,
    "The limit per server is only a bound on load.",
  );
  // A caller that proves no visitor can be anyone on the network, so it keeps the small limit.
  const direct = attemptLimits("login", "customer", "203.0.113.1", null)
    .filter((limit) => limit.key.startsWith("ip:"));
  assert(
    direct.length === 1 && direct[0].maxAttempts === 30,
    "A direct caller keeps the small limit.",
  );
  assert(allowedAttempts("customer", null) === 8, "The account limit stays.");
});

Deno.test("a visitor is accepted only from the application server", async () => {
  const secret = "s".repeat(40);
  const headers = (given: string, visitor = VISITOR_A) =>
    new Headers({ "x-shoir-app-secret": given, "x-shoir-visitor": visitor });
  assert(
    await namedVisitor(headers(secret), secret) === VISITOR_A,
    "Accepted.",
  );
  assert(
    await namedVisitor(headers("wrong"), secret) === null,
    "Wrong secret.",
  );
  assert(await namedVisitor(new Headers(), secret) === null, "No secret.");
  assert(await namedVisitor(headers(""), "") === null, "No secret is set.");
  assert(await namedVisitor(headers("short"), "short") === null, "Too short.");
  assert(
    await namedVisitor(headers(secret, "10.0.0.1"), secret) === null,
    "The name must be a digest, not an address.",
  );
});

Deno.test("registration and renewal requests are limited", () => {
  const direct = attemptLimits("register", "new", "198.51.100.7", null);
  assert(direct.length === 1 && direct[0].maxAttempts <= 60, "By address.");
  const named = attemptLimits("register", "new", "203.0.113.1", VISITOR_A);
  assert(named.some((limit) => limit.maxAttempts <= 10), "By visitor.");
  const renew = attemptLimits("renew", "customer", "", null);
  assert(
    renew.length === 1 && renew[0].key.includes("customer") &&
      renew[0].maxAttempts <= 10,
    "By account.",
  );
});
