import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Archive from "./Archive";
import Library from "./Library";

type Route = "library" | "archive";

function routeFromHash(): Route {
  const hash = window.location.hash.replace(/^#\/?/, "");
  return hash === "archive" ? "archive" : "library";
}

function App() {
  const [route, setRoute] = useState<Route>(() => routeFromHash());

  useEffect(() => {
    const syncRoute = () => {
      setRoute(routeFromHash());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", syncRoute);
    return () => window.removeEventListener("hashchange", syncRoute);
  }, []);

  return (
    <>
      <nav className="app-nav" aria-label="主导航">
        <a className="app-brand" href="#library">
          <span className="app-brand-mark" aria-hidden="true">
            ◈
          </span>
          1999RAG <small>V2</small>
        </a>
        <div className="app-nav-links">
          <a
            href="#library"
            className={route === "library" ? "active" : ""}
            aria-current={route === "library" ? "page" : undefined}
          >
            资料库
          </a>
          <a
            href="#archive"
            className={route === "archive" ? "active" : ""}
            aria-current={route === "archive" ? "page" : undefined}
          >
            原文查证
          </a>
        </div>
      </nav>
      {route === "archive" ? <Archive /> : <Library />}
    </>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
