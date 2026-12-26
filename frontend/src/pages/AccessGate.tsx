import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiFailure, createApi } from "../api";
import { Notice } from "../components";

export function AccessGate({ denied, onAccepted }: {
  denied: boolean;
  onAccepted: (code: string) => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(
    denied ? "Access was denied. Enter the access code again." : null,
  );
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (code === "" || busy) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setProblem(null);
    try {
      await createApi(code, () => {}).listRuns(1, 0, controller.signal);
      onAccepted(code);
    } catch (error) {
      if (controller.signal.aborted) return;
      const kind = error instanceof ApiFailure ? error.kind : "error";
      setProblem(
        kind === "unauthorized" ? "Access was denied. Check the code and try again."
        : kind === "limit" ? "Too many incorrect codes were entered. Wait up to 15 minutes, then try again."
        : kind === "unreachable" ? "The backend did not respond. It may be starting up. Try again shortly."
        : "The server could not check the code. Try again shortly.",
      );
      if (kind === "unauthorized") setCode("");
      setBusy(false);
    }
  };

  return (
    <>
      <h1>Enter the access code</h1>
      <form className="panel gate" onSubmit={submit}>
        <p>Results and audit records need the shared access code.</p>
        <label htmlFor="access-code">Access code</label>
        <input
          id="access-code"
          type="password"
          autoComplete="off"
          value={code}
          onChange={(event) => setCode(event.target.value)}
        />
        <button type="submit" disabled={busy || code === ""}>
          {busy ? "Checking…" : "Continue"}
        </button>
        <div role="alert">{problem && <Notice tone="bad">{problem}</Notice>}</div>
        <p className="quiet">
          The code is kept in this tab's memory only, so you enter it again after a refresh.
        </p>
      </form>
    </>
  );
}
