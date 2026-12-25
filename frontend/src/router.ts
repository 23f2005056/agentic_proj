// A small hash router: the run stays in the address, so a refresh returns to it.
import { useSyncExternalStore } from "react";

export const SECTIONS = ["tribunal", "arguments", "judgments", "audit"] as const;
export type Section = (typeof SECTIONS)[number];

export type Route =
  | { page: "home" }
  | { page: "about" }
  | { page: "missing" }
  | { page: "runs"; section: Section }
  | { page: "run"; section: Section; runId: string };

const isSection = (value: string | undefined): value is Section =>
  SECTIONS.includes(value as Section);

export function parseRoute(hash: string): Route {
  const [first, runId, section, ...rest] = hash.replace(/^#?\/?/, "").split("/");
  if (rest.length > 0) return { page: "missing" };
  if (!runId) {
    if (!first) return { page: "home" };
    if (first === "about") return { page: "about" };
    if (isSection(first)) return { page: "runs", section: first };
  } else if (first === "runs" && isSection(section ?? "tribunal")) {
    return { page: "run", runId, section: (section ?? "tribunal") as Section };
  }
  return { page: "missing" };
}

export const sectionHref = (section: Section, runId?: string) =>
  runId === undefined ? `#/${section}` : `#/runs/${runId}/${section}`;

const subscribe = (changed: () => void) => {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
};

export const useHash = () => useSyncExternalStore(subscribe, () => window.location.hash);
