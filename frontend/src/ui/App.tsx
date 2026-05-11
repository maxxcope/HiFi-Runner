import React, { useEffect, useMemo, useState } from "react";
import { defaultConfig } from "../domain/defaults";
import type { Project, ProjectCatalog, RunConfig } from "../domain/types";
import { readProject, readProjectCatalog } from "../domain/api";
import { CreateRunPane } from "./panes/CreateRunPane";
import { RunsPane } from "./panes/RunsPane";
import { ProjectsPage } from "./pages/ProjectsPage";
import { ProjectDataSourcesPage } from "./pages/ProjectDataSourcesPage";
import { ProjectDashboardPage } from "./pages/ProjectDashboardPage";
import { ProjectShell } from "./components/ProjectShell";
import { ProjectSettingsPage } from "./pages/ProjectSettingsPage";
import { RunResultPage } from "./pages/RunResultPage";
type Route = {
    name: "projects";
} | {
    name: "project_dashboard";
    slug: string;
} | {
    name: "project_sources";
    slug: string;
} | {
    name: "project_run";
    slug: string;
} | {
    name: "project_runs";
    slug: string;
} | {
    name: "project_run_view";
    slug: string;
    search: string;
} | {
    name: "project_settings";
    slug: string;
} | {
    name: "manual_run";
} | {
    name: "runs";
};

// Parse the current URL into the route shape used by the app shell.
function parseRoute(pathOrFull: string): Route {
    const [pathname, search = ""] = pathOrFull.split("?");
    const parts = pathname.split("/").filter(Boolean);
    if (parts.length === 0 || parts[0] === "projects")
        return { name: "projects" };
    if (parts[0] === "runs")
        return { name: "runs" };
    if (parts[0] === "run")
        return { name: "manual_run" };
    if (parts[0] === "project" && parts[1]) {
        const slug = parts[1];
        if (parts.length === 2)
            return { name: "project_dashboard", slug };
        if (parts[2] === "sources")
            return { name: "project_sources", slug };
        if (parts[2] === "run" && parts.length === 3)
            return { name: "project_run", slug };
        if (parts[2] === "runs" && parts[3] === "view")
            return { name: "project_run_view", slug, search };
        if (parts[2] === "runs")
            return { name: "project_runs", slug };
        if (parts[2] === "settings")
            return { name: "project_settings", slug };
    }
    return { name: "projects" };
}

// Render the application shell and route-specific page content.
export function App() {
    const [path, setPath] = useState<string>(() => window.location.pathname + (window.location.search || ""));
    const [cfg, setCfg] = useState<RunConfig>(() => defaultConfig());
    const [runNonce] = useState<number>(0);
    const [selectedSlug, setSelectedSlug] = useState<string | null>(() => localStorage.getItem("hifirunner:selected_project") || null);
    const [project, setProject] = useState<Project | null>(null);
    const [catalog, setCatalog] = useState<ProjectCatalog | null>(null);
    const [projectErr, setProjectErr] = useState<string | null>(null);
    const [projectBusy, setProjectBusy] = useState<boolean>(false);
    useEffect(() => {
        const onPop = () => setPath(window.location.pathname + (window.location.search || ""));
        window.addEventListener("popstate", onPop);
        return () => window.removeEventListener("popstate", onPop);
    }, []);
    // Push browser history and sync local route state.
    function navigate(nextPath: string) {
        const current = window.location.pathname + (window.location.search || "");
        if (nextPath === current)
            return;
        window.history.pushState({}, "", nextPath);
        setPath(nextPath);
    }
    const route = useMemo(() => parseRoute(path), [path]);
    useEffect(() => {
        const slug = route.name === "project_dashboard" ||
            route.name === "project_sources" ||
            route.name === "project_run" ||
            route.name === "project_runs" ||
            route.name === "project_run_view" ||
            route.name === "project_settings"
            ? route.slug
            : null;
        if (slug) {
            setSelectedSlug(slug);
            localStorage.setItem("hifirunner:selected_project", slug);
        }
    }, [route]);
    useEffect(() => {
        if (route.name === "project_run" || route.name === "manual_run") {
            setCfg(defaultConfig());
        }
    }, [route.name, selectedSlug]);
    useEffect(() => {
        if (route.name !== "project_dashboard" &&
            route.name !== "project_sources" &&
            route.name !== "project_run" &&
            route.name !== "project_runs" &&
            route.name !== "project_run_view" &&
            route.name !== "project_settings") {
            setProject(null);
            setCatalog(null);
            setProjectErr(null);
            return;
        }
        let cancelled = false;
        setProjectBusy(true);
        setProjectErr(null);
        readProject(route.slug)
            .then(async (res) => {
            if (cancelled)
                return;
            setProject(res.project);
            if (route.name === "project_run" && res.catalog_exists) {
                const cat = await readProjectCatalog(route.slug);
                if (!cancelled)
                    setCatalog(cat.catalog);
            }
            else {
                setCatalog(null);
            }
        })
            .catch((e) => {
            if (!cancelled)
                setProjectErr(String(e));
        })
            .finally(() => {
            if (!cancelled)
                setProjectBusy(false);
        });
        return () => {
            cancelled = true;
        };
    }, [route]);
    const subtitle = useMemo(() => "A Reproducible PacBio HiFi WGS Pipeline and GUI for Cross-Pedigree and Cross-Tissue Variant Comparison", []);
    const inProjectContext = route.name === "project_dashboard" ||
        route.name === "project_sources" ||
        route.name === "project_run" ||
        route.name === "project_runs" ||
        route.name === "project_run_view" ||
        route.name === "project_settings";
    const projectSlug = route.name === "project_dashboard" ||
        route.name === "project_sources" ||
        route.name === "project_run" ||
        route.name === "project_runs" ||
        route.name === "project_run_view" ||
        route.name === "project_settings"
        ? route.slug
        : null;
    const runViewSearch = route.name === "project_run_view" ? route.search : "";
    const runViewRunName = useMemo(() => {
        if (route.name !== "project_run_view")
            return undefined;
        const p = new URLSearchParams(runViewSearch);
        const rid = p.get("run_id");
        const rdir = p.get("run_dir");
        if (!rdir)
            return undefined;
        return rid || decodeURIComponent(rdir).replace(/\/+$/, "").split("/").pop() || "run";
    }, [route.name, runViewSearch]);
    const shellBackLabel = route.name === "project_dashboard" || route.name === "project_runs" ? "Back to projects" : "Back to project";
    const shellBackTarget = route.name === "project_dashboard" || route.name === "project_runs" ? "/projects" : `/project/${projectSlug}`;
    return (<div className="app">
      <header className="topbar">
        <div className="brand">
          <div className="logo" aria-hidden="true"/>
          <div>
            <h1>HiFi-Runner</h1>
            <p>{subtitle}</p>
          </div>
        </div>

        <nav className="tabs" aria-label="Top navigation">
          <button className="tab" aria-selected={route.name === "projects"} onClick={() => navigate("/projects")}>
            Projects
          </button>
        </nav>
      </header>

      {route.name === "projects" ? (<ProjectsPage onOpenProject={(slug) => navigate(`/project/${slug}`)}/>) : null}

      {inProjectContext && projectSlug ? (<ProjectShell slug={projectSlug} project={project ?? undefined} activeTab={route.name === "project_run" ? "run" : route.name === "project_settings" ? "settings" : route.name === "project_run_view" ? "runs" : "runs"} backLabel={shellBackLabel} runName={route.name === "project_run" ? cfg.run.name : route.name === "project_run_view" ? runViewRunName : undefined} onNavigate={(next) => {
                if (next === "runs")
                    navigate(`/project/${projectSlug}`);
                if (next === "run")
                    navigate(`/project/${projectSlug}/run`);
                if (next === "settings")
                    navigate(`/project/${projectSlug}/settings`);
            }} onBack={() => navigate(shellBackTarget)}>
          {projectErr ? (<div className="panel" style={{ marginTop: 18 }}>
              <div className="panelBody" style={{ color: "rgba(255,93,93,0.95)", fontSize: 12 }}>
                {projectErr}
              </div>
            </div>) : null}
          {projectBusy ? <div style={{ marginTop: 18 }} className="pill">Loading project…</div> : null}

          {route.name === "project_dashboard" ? (<ProjectDashboardPage project={project ?? undefined} onNavigate={(next) => {
                    if (next === "run")
                        navigate(`/project/${projectSlug}/run`);
                    if (next === "settings")
                        navigate(`/project/${projectSlug}/settings`);
                }} onOpenRun={(r) => navigate(`/project/${projectSlug}/runs/view?run_id=${encodeURIComponent(r.run_id)}&run_dir=${encodeURIComponent(r.path)}`)}/>) : null}

          {route.name === "project_sources" ? <ProjectDataSourcesPage slug={projectSlug} onContinue={(slug) => navigate(`/project/${slug}/run`)}/> : null}

          {route.name === "project_run" ? (<CreateRunPane key={runNonce} cfg={cfg} onChange={setCfg} project={project ?? undefined} catalog={catalog ?? undefined}/>) : null}

          {route.name === "project_runs" ? (<ProjectDashboardPage project={project ?? undefined} onNavigate={(next) => {
                    if (next === "run")
                        navigate(`/project/${projectSlug}/run`);
                    if (next === "settings")
                        navigate(`/project/${projectSlug}/settings`);
                }} onOpenRun={(r) => navigate(`/project/${projectSlug}/runs/view?run_id=${encodeURIComponent(r.run_id)}&run_dir=${encodeURIComponent(r.path)}`)}/>) : null}

          {route.name === "project_run_view" ? (() => {
                const params = new URLSearchParams(route.search);
                const runIdParam = params.get("run_id") ?? "";
                const runDirParam = params.get("run_dir") ?? "";
                if (!runDirParam) {
                    return (<div className="panel">
                  <div className="panelBody">
                    <div className="muted">Missing run_dir in URL.</div>
                    <button type="button" className="btn btnGhost" style={{ marginTop: 8 }} onClick={() => navigate(`/project/${projectSlug}`)}>Back to runs</button>
                  </div>
                </div>);
                }
                const runDir = decodeURIComponent(runDirParam);
                const runId = runIdParam || runDir.replace(/\/+$/, "").split("/").pop() || "run";
                return (<RunResultPage runId={runId} runDir={runDir} onBack={() => navigate(`/project/${projectSlug}`)}/>);
            })() : null}

          {route.name === "project_settings" ? <ProjectSettingsPage slug={projectSlug} onContinue={(slug) => navigate(`/project/${slug}/run`)}/> : null}
        </ProjectShell>) : null}

      {route.name === "manual_run" ? <CreateRunPane key={runNonce} cfg={cfg} onChange={setCfg}/> : null}

      {route.name === "runs" ? <RunsPane /> : null}

    </div>);
}
