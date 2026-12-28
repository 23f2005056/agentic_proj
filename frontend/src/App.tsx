import { useEffect, useMemo, useRef, useState } from "react";
import { createApi, loadCase, loadHealth } from "./api";
import { AccessGate } from "./pages/AccessGate";
import { About, Home } from "./pages/Home";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { parseRoute, SECTIONS, sectionHref, useHash, type Section, type Version } from "./router";
import { useResource } from "./useResource";

export const SECTION_TITLES: Record<Section, string> = {
  tribunal: "Tribunal",
  arguments: "Arguments",
  judgments: "Judgments",
  audit: "Audit trail",
};

export function App() {
  const hash = useHash();
  const route = parseRoute(hash);
  const main = useRef<HTMLElement>(null);
  const firstRender = useRef(true);

  // The access code lives here only: never in storage, the address or the build.
  const [code, setCode] = useState<string | null>(null);
  const [denied, setDenied] = useState(false);
  const api = useMemo(
    () =>
      code === null
        ? null
        : createApi(code, () => {
            setCode(null);
            setDenied(true);
          }),
    [code],
  );
  const caseRecord = useResource(loadCase);
  // Off unless the backend says otherwise.
  const canExecute = useResource(loadHealth).data?.local_execution === true;

  const section = "section" in route ? route.section : undefined;
  // The menu keeps to the version that was looked at last.
  const [lastVersion, setLastVersion] = useState<Version>(1);
  const version = route.page === "runs" ? route.version : lastVersion;
  useEffect(() => setLastVersion(version), [version]);
  const runId = route.page === "run" ? route.runId : undefined;
  const title =
    section !== undefined ? SECTION_TITLES[section]
    : route.page === "about" ? "About"
    : route.page === "missing" ? "Page not found"
    : "Home";

  useEffect(() => {
    document.title = `${title} | The Tribunal`;
    // After navigation, start at the top and tell assistive technology.
    if (firstRender.current) firstRender.current = false;
    else {
      window.scrollTo(0, 0);
      main.current?.focus({ preventScroll: true });
    }
  }, [hash, title]);

  const link = (href: string, label: string, current: boolean) => (
    <a key={label} href={href} aria-current={current ? "page" : undefined}>
      {label}
    </a>
  );

  let page;
  if (route.page === "home") page = <Home caseRecord={caseRecord} />;
  else if (route.page === "about") page = <About />;
  else if (route.page === "missing") {
    page = (
      <>
        <h1>Page not found</h1>
        <p>
          This address does not match any page. <a href="#/">Go to the home page</a>
        </p>
      </>
    );
  } else if (api === null) {
    page = (
      <AccessGate
        denied={denied}
        onAccepted={(accepted) => {
          setDenied(false);
          setCode(accepted);
        }}
      />
    );
  } else if (route.page === "runs") {
    page = (
      <RunsPage
        key={route.version} version={route.version}
        api={api} section={route.section} caseRecord={caseRecord} canExecute={canExecute}
      />
    );
  } else {
    page = (
      <RunPage
        key={route.runId}
        api={api} runId={route.runId} section={route.section} canExecute={canExecute}
      />
    );
  }

  return (
    <>
      <a
        className="skip"
        href="#main"
        onClick={(event) => {
          event.preventDefault(); // the address holds the current page
          main.current?.focus();
        }}
      >
        Skip to content
      </a>
      <header className="masthead">
        <a className="wordmark" href="#/">The Tribunal</a>
        <nav aria-label="Main">
          {link("#/", "Home", route.page === "home")}
          {SECTIONS.map((item) =>
            link(sectionHref(item, runId, version), SECTION_TITLES[item], item === section),
          )}
          {link("#/about", "About", route.page === "about")}
        </nav>
      </header>
      <aside className="disclaimer" aria-label="About these results">
        <p>
          <strong>Everything the agents say is AI-generated</strong> and has not been
          independently fact-checked. It can contain mistakes. The three judges' verdicts are
          independent of each other and are never combined into one result.
        </p>
      </aside>
      <main id="main" ref={main} tabIndex={-1}>
        {page}
      </main>
      <footer>
        The agents argue and the judges answer separately. The final judgment is yours.
      </footer>
    </>
  );
}
