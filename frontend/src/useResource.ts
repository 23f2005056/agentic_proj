import { useEffect, useState } from "react";
import { ApiFailure, type Load } from "./api";

const POLL_MS = 2_000;
const BACK_OFF_MS = [5_000, 10_000, 20_000, 30_000];

export interface Resource<T> {
  data: T | null;
  /** The request was answered with an error. Not set while the backend is unreachable. */
  failure: ApiFailure | null;
  /** The backend is not answering; the request is being repeated with back-off. */
  connecting: boolean;
}

/**
 * Load data, and load it again whenever ``load`` changes. Loaded data stays on screen
 * meanwhile. ``shouldPoll`` says whether to ask again; it must be a stable function.
 */
export function useResource<T>(load: Load<T>, shouldPoll?: (data: T) => boolean): Resource<T> {
  const [state, setState] = useState<Resource<T>>({
    data: null, failure: null, connecting: false,
  });

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let missed = 0;

    const attempt = async () => {
      try {
        const data = await load(controller.signal);
        if (controller.signal.aborted) return;
        missed = 0;
        setState({ data, failure: null, connecting: false });
        if (shouldPoll?.(data)) timer = setTimeout(attempt, POLL_MS);
      } catch (error) {
        if (controller.signal.aborted) return;
        const failure =
          error instanceof ApiFailure
            ? error
            : new ApiFailure("error", "Something went wrong in this page.");
        if (failure.kind === "unreachable") {
          setState((now) => ({ ...now, failure: null, connecting: true }));
          timer = setTimeout(attempt, BACK_OFF_MS[Math.min(missed++, BACK_OFF_MS.length - 1)]);
        } else {
          setState((now) => ({ ...now, failure, connecting: false }));
        }
      }
    };
    void attempt();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [load, shouldPoll]);

  return state;
}
