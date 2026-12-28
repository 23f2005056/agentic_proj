// A small hash router: the run stays in the address, so a refresh returns to it.
import { useSyncExternalStore } from "react";

export const SECTIONS = ["tribunal", "arguments", "judgments", "audit"] as const;
/** 1: one LLM plays all seven agents. 2: seven different LLMs. */
export type Version = 1 | 2;

export type Section = (typeof SECTIONS)[number];

export type Route =
  | { page: "home" }
  | { page: "about" }
  | { page: "missing" }
  | { page: "runs"; section: Section; version: Version }
  | { page: "run"; section: Section; runId: string };

const isSection = (value: string | undefined): value is Section =>
  SECTIONS.includes(value as Section);

export function parseRoute(hash: string): Route {
  const parts = hash.replace(/^#?\/?/, "").split("/");
  const prefix = /^v([12])$/.exec(parts[0] ?? "");
  if (prefix) {
    // Only the lists of runs have a version in the address; a run knows its own.
    const section = parts[1];
    return parts.length === 2 && isSection(section)
      ? { page: "runs", section, version: Number(prefix[1]) as Version }
      : { page: "missing" };
  }
  const [first, runId, section, ...rest] = parts;
  if (rest.length > 0) return { page: "missing" };
  if (!runId) {
    if (!first) return { page: "home" };
    if (first === "about") return { page: "about" };
    if (isSection(first)) return { page: "runs", section: first, version: 1 };
  } else if (first === "runs" && isSection(section ?? "tribunal")) {
    return { page: "run", runId, section: (section ?? "tribunal") as Section };
  }
  return { page: "missing" };
}

export const sectionHref = (section: Section, runId?: string, version: Version = 1) =>
  runId === undefined ? `#/v${version}/${section}` : `#/runs/${runId}/${section}`;

const subscribe = (changed: () => void) => {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
};

export const useHash = () => useSyncExternalStore(subscribe, () => window.location.hash);
