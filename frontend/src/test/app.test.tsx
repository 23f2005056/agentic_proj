import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../App";
import type { RunDetail } from "../api";
import { auditOf, caseRecord, CODE, IDENTITIES, RUN_ID, runDetail } from "./fixtures";

interface Call { method: string; url: string; code: string | undefined }

let calls: Call[];
let detail: RunDetail;
/** Set to override the answer to every protected request. */
let override: (() => Response) | null;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const refuse = (status: number, code: string, message: string) => () =>
  json({ error: { code, message } }, status);

beforeEach(() => {
  calls = [];
  detail = runDetail();
  override = null;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const code = (init.headers as Record<string, string>)["X-Tribunal-Access-Code"];
    calls.push({ method: init.method ?? "GET", url, code });
    if (url === "/api/cases/TRB-JS-001") return json(caseRecord);
    if (override) return override();
    if (code !== CODE) return refuse(401, "UNAUTHORIZED", "A valid access code is required.")();
    if (url.startsWith("/api/runs?")) {
      const { charge_sheet: _s, retryable_agent_ids: _r, ...run } = detail.run;
      return json({
        runs: [{ ...run, agent_summary: { total: 7, completed: 7, unsuccessful: 0, attempts_total: 7 } }],
        total: 1, limit: 20, offset: 0,
      });
    }
    if (url === `/api/runs/${RUN_ID}`) return json(detail);
    if (url === `/api/runs/${RUN_ID}/audit?limit=500`) return json(auditOf(detail));
    return refuse(404, "NOT_FOUND", "The requested resource was not found.")();
  });
});

async function enterCode(code = CODE) {
  await userEvent.type(screen.getByLabelText("Access code"), code);
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
}

async function open(section: string, heading: string) {
  window.location.hash = `#/runs/${RUN_ID}/${section}`;
  const view = render(<App />);
  await enterCode();
  await screen.findByRole("heading", { level: 1, name: heading });
  await screen.findByRole("button", { name: "Refresh results" });
  return view;
}

const card = (name: string) => within(screen.getByRole("article", { name }));

// ---- the case and navigation ----

test("the case can be read without an access code", async () => {
  render(<App />);
  expect(await screen.findByText("Placeholder decision.")).toBeInTheDocument();
  expect(screen.getByText("Placeholder boundary")).toBeInTheDocument();
  expect(screen.getByText("JUSTIFIED or NOT JUSTIFIED")).toBeInTheDocument();
  for (const agent of IDENTITIES) expect(screen.getByText(agent.name)).toBeInTheDocument();
  expect(screen.queryByLabelText("Access code")).not.toBeInTheDocument();
  expect(calls.every((call) => call.code === undefined)).toBe(true);
});

test("a user can go from the home page to a run and its judgments", async () => {
  render(<App />);
  await userEvent.click(screen.getByRole("link", { name: "Enter the Tribunal" }));
  await screen.findByLabelText("Access code");
  await enterCode();
  expect(await screen.findByText(/Starting a new run is switched off/)).toBeInTheDocument();
  await userEvent.click(await screen.findByRole("link", { name: "2026-01-02 03:04:05 UTC" }));
  await screen.findByRole("heading", { level: 1, name: "Proceedings" });
  await userEvent.click(await screen.findByRole("link", { name: "Read the judgments" }));
  await screen.findByRole("heading", { level: 1, name: "Three separate judgments" });
  expect(screen.getByRole("link", { name: "Judgments" })).toHaveAttribute("aria-current", "page");
});

test("an unknown address says so", () => {
  window.location.hash = "#/nothing/here";
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
});

// ---- results ----

test("shows the complete argument of each of the four advocates", async () => {
  await open("arguments", "Advocate arguments");
  expect(screen.getAllByRole("article")).toHaveLength(4);
  for (const { agent_id: id, name } of IDENTITIES.slice(0, 4)) {
    for (const part of ["position", "point 1", "point 2", "point 3", "against", "answer", "doubt", "closing"]) {
      expect(card(name).getByText(`${id} ${part}`)).toBeInTheDocument();
    }
  }
  const defence = within(screen.getByRole("region", { name: "Defence" }));
  expect(defence.getAllByRole("article").map((a) => a.getAttribute("aria-label"))).toEqual([
    "Jon Snow", "Tyrion Lannister"]);
});

test("shows three separate judgments and never a combined verdict", async () => {
  const { container } = await open("judgments", "Three separate judgments");
  expect(screen.getAllByRole("article")).toHaveLength(3);
  expect(card("Judge A").getByText("JUSTIFIED")).toBeInTheDocument();
  expect(card("Judge B").getByText("NOT JUSTIFIED")).toBeInTheDocument();
  expect(card("Judge C").getByText("NOT JUSTIFIED")).toBeInTheDocument();
  for (const { agent_id: id, name } of IDENTITIES.slice(4)) {
    for (const part of ["principle", "reason 1", "reason 2", "objection", "answer", "doubt"]) {
      expect(card(name).getByText(`${id} ${part}`)).toBeInTheDocument();
    }
  }
  // Every verdict label on the page is inside one judge's card.
  expect(screen.getAllByText(/^(NOT )?JUSTIFIED$/)).toHaveLength(3);
  expect(container.textContent).not.toMatch(/majority|\b[0-3] (of|to|out of) [0-3]\b|overall|winner/i);
});

test("shows the status of the run and of every agent", async () => {
  detail = runDetail("JUDGES_RUNNING", { "JUD-01": ["RUNNING"], "JUD-02": ["PENDING"] });
  await open("tribunal", "Proceedings");
  expect(screen.getByText("JUDGES RUNNING")).toBeInTheDocument();
  const judges = within(screen.getByRole("region", { name: "Judges" }));
  expect(judges.getByText("RUNNING")).toBeInTheDocument();
  expect(judges.getByText("PENDING")).toBeInTheDocument();
  expect(judges.getByText("COMPLETED")).toBeInTheDocument();
});

test.each([
  ["FAILED", "PROVIDER_ERROR"], ["TIMED_OUT", "TIMEOUT"], ["INVALID_OUTPUT", "SCHEMA_VALIDATION_FAILED"],
] as const)("a judge that ended as %s has no verdict, and the others keep theirs", async (status, code) => {
  detail = runDetail("INCOMPLETE", { "JUD-02": [status] }, ["JUD-02"]);
  await open("judgments", "Three separate judgments");
  expect(screen.getByText(/It is not a complete Tribunal/).parentElement).toHaveTextContent(
    "Without a result: Judge B.");
  const failed = card("Judge B");
  expect(failed.getByText(code)).toBeInTheDocument();
  expect(failed.queryByText(/JUSTIFIED/)).not.toBeInTheDocument();
  expect(failed.queryByRole("button")).not.toBeInTheDocument();
  expect(failed.getByText(/switched off in this version/)).toBeInTheDocument();
  expect(card("Judge A").getByText("JUSTIFIED")).toBeInTheDocument();
});

test("says when both attempts are used", async () => {
  detail = runDetail("INCOMPLETE", {
    "ADV-01": ["FAILED", "TIMED_OUT"], "JUD-01": [], "JUD-02": [], "JUD-03": [] });
  await open("arguments", "Advocate arguments");
  expect(card("Jon Snow").getByText(/Both attempts are used/)).toBeInTheDocument();
  expect(card("Grey Worm").getByText("ADV-04 closing")).toBeInTheDocument();
});

test("explains a judge stage that could not start, without blaming an advocate", async () => {
  detail = runDetail("INCOMPLETE", { "JUD-01": [], "JUD-02": [], "JUD-03": [] });
  await open("tribunal", "Proceedings");
  expect(screen.getByText(/the judges could not be started/)).toBeInTheDocument();
  expect(screen.queryByText("FAILED")).not.toBeInTheDocument();
});

test.each([["INTERRUPTED", /backend restarted/], ["FAILED", /needs a new run/]] as const)(
  "explains a run that is %s", async (status, text) => {
    detail = runDetail(status, Object.fromEntries(IDENTITIES.map((a) => [a.agent_id, []])));
    await open("tribunal", "Proceedings");
    expect(screen.getByText(text)).toBeInTheDocument();
  });

test("agent text is shown as text, not as markup", async () => {
  detail = runDetail();
  (detail.agents[0]!.attempts[0]!.validated_output as any).position = "<img src=x onerror=alert(1)>";
  const { container } = await open("arguments", "Advocate arguments");
  expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  expect(container.querySelector("img")).toBeNull();
});

// ---- audit ----

test("the audit trail shows executions, retries, inputs and validation issues", async () => {
  detail = runDetail("COMPLETED", { "ADV-01": ["INVALID_OUTPUT", "COMPLETED"] });
  await open("audit", "Audit trail");
  const executions = within(await screen.findByRole("region", { name: "Executions" }));
  expect(executions.getAllByText("Attempt 1")).toHaveLength(7);
  expect(executions.getAllByText("Attempt 2 (retry)")).toHaveLength(1);
  expect(executions.getByText("sha256:input-ADV-01-attempt-2")).toBeInTheDocument();
  expect(executions.getAllByText("Placeholder evidence rules")).toHaveLength(8);
  expect(executions.getAllByText("Arguments received")).toHaveLength(3);
  const events = within(screen.getByRole("table"));
  expect(events.getByText("Validation failed")).toBeInTheDocument();
  expect(events.getByText(/Must be at most 120 words/)).toBeInTheDocument();
  expect(events.getByText("Whole run")).toBeInTheDocument();
});

// ---- access code, refresh and connection ----

test("a refused code is reported, not shown, and can be entered again", async () => {
  window.location.hash = `#/runs/${RUN_ID}/judgments`;
  const { container } = render(<App />);
  await enterCode("wrong-code");
  expect(await screen.findByText(/Access was denied/)).toBeInTheDocument();
  expect(container.innerHTML).not.toContain("wrong-code");
  await enterCode();
  expect(await screen.findByRole("article", { name: "Judge A" })).toBeInTheDocument();
});

test("a code that stops working returns to the access form", async () => {
  await open("judgments", "Three separate judgments");
  override = refuse(401, "UNAUTHORIZED", "A valid access code is required.");
  await userEvent.click(screen.getByRole("button", { name: "Refresh results" }));
  expect(await screen.findByText(/Access was denied. Enter the access code again/)).toBeInTheDocument();
  expect(screen.queryByText("JUD-01 principle")).not.toBeInTheDocument();
});

test("after a browser refresh the same run is loaded again from the backend", async () => {
  const { unmount } = await open("judgments", "Three separate judgments");
  await screen.findByText("JUD-01 principle");
  unmount(); // everything in memory is gone; only the address is left
  render(<App />);
  expect(screen.queryByText("JUD-01 principle")).not.toBeInTheDocument();
  await enterCode();
  expect(await screen.findByText("JUD-01 principle")).toBeInTheDocument();
});

test("the code is sent only as a header, and never stored or put in an address", async () => {
  await open("audit", "Audit trail");
  await screen.findByRole("region", { name: "Executions" });
  expect(localStorage).toHaveLength(0);
  expect(sessionStorage).toHaveLength(0);
  expect(document.cookie).toBe("");
  expect(window.location.href).not.toContain(CODE);
  expect(document.body.innerHTML).not.toContain(CODE);
  expect(calls.some((call) => call.url.includes(CODE))).toBe(false);
  expect(calls.every((call) => call.method === "GET")).toBe(true);
});

test("a code with other characters is sent as UTF-8 bytes", async () => {
  window.location.hash = "#/tribunal";
  render(<App />);
  await enterCode("é");
  await waitFor(() => expect(calls.at(-1)?.code).toBe("\u00c3\u00a9"));
});

test("an unknown run is reported", async () => {
  window.location.hash = "#/runs/unknown/tribunal";
  render(<App />);
  await enterCode();
  expect(await screen.findByText("Could not load this run.")).toBeInTheDocument();
});

async function openWithFakeTimers(section: string) {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  window.location.hash = `#/runs/${RUN_ID}/${section}`;
  render(<App />);
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await user.type(screen.getByLabelText("Access code"), CODE);
  await user.click(screen.getByRole("button", { name: "Continue" }));
  await screen.findByRole("button", { name: "Refresh results" });
}
const runRequests = () => calls.filter((call) => call.url === `/api/runs/${RUN_ID}`).length;
const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

test("polls while a run is working and stops when it has settled", async () => {
  detail = runDetail("JUDGES_RUNNING", { "JUD-01": ["RUNNING"] });
  await openWithFakeTimers("judgments");
  expect(card("Judge A").queryByText("JUSTIFIED")).not.toBeInTheDocument();
  detail = runDetail();
  await advance(2_500);
  expect(card("Judge A").getByText("JUSTIFIED")).toBeInTheDocument();
  const settled = runRequests();
  await advance(60_000);
  expect(runRequests()).toBe(settled);
});

test.each([
  ["a network error", () => { throw new TypeError("Failed to fetch"); }],
  ["a gateway error", () => new Response("Bad gateway", { status: 502 })],
])("%s is a connection state, keeps the results and recovers", async (_name, answer) => {
  detail = runDetail("JUDGES_RUNNING", { "JUD-01": ["RUNNING"] });
  await openWithFakeTimers("judgments");
  override = answer as () => Response;
  await advance(2_500);
  expect(screen.getByText("Connecting to the backend.")).toBeInTheDocument();
  expect(screen.queryByText("FAILED")).not.toBeInTheDocument();
  expect(card("Judge B").getByText("NOT JUSTIFIED")).toBeInTheDocument();
  override = null;
  detail = runDetail();
  await advance(5_500);
  expect(screen.queryByText("Connecting to the backend.")).not.toBeInTheDocument();
  expect(card("Judge A").getByText("JUSTIFIED")).toBeInTheDocument();
});

test("a server error is reported and not repeated", async () => {
  await openWithFakeTimers("tribunal");
  override = refuse(500, "INTERNAL_ERROR", "An unexpected error occurred.");
  await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(
    screen.getByRole("button", { name: "Refresh results" }));
  expect(await screen.findByText(/An unexpected error occurred/)).toBeInTheDocument();
  const before = runRequests();
  await advance(60_000);
  expect(runRequests()).toBe(before);
});
