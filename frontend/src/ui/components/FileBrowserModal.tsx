import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { listFs, listFsRoots } from "../../domain/api";
type FsEntry = {
    name: string;
    path: string;
    kind: "file" | "dir";
};

// Build clickable breadcrumb segments from an absolute path.
function pathToBreadcrumbs(path: string): Array<{
    name: string;
    path: string;
}> {
    if (!path || path === "/")
        return [{ name: "/", path: "/" }];
    const parts = path.split("/").filter(Boolean);
    const result: Array<{
        name: string;
        path: string;
    }> = [{ name: "/", path: "/" }];
    let current = "";
    for (const part of parts) {
        current += "/" + part;
        result.push({ name: part, path: current });
    }
    return result;
}

// Present a restricted file-system browser for selecting project paths.
export function FileBrowserModal(props: {
    slug: string;
    open: boolean;
    mode: "file" | "dir";
    extFilter?: string[];
    title?: string;
    description?: string;
    selectLabel?: string;
    initialPath?: string | null;
    onSelect: (path: string, entries?: FsEntry[]) => void;
    onClose: () => void;
}) {
    const { slug, open, mode, extFilter, title, description, selectLabel, initialPath, onSelect, onClose } = props;
    const [roots, setRoots] = useState<string[]>([]);
    const [homePath, setHomePath] = useState<string | null>(null);
    const [homeSource, setHomeSource] = useState<"env" | "default" | null>(null);
    const [rootsJsonPath, setRootsJsonPath] = useState<string | null>(null);
    const [path, setPath] = useState<string | null>(null);
    const [entries, setEntries] = useState<FsEntry[]>([]);
    const [busy, setBusy] = useState<boolean>(false);
    const [err, setErr] = useState<string | null>(null);
    const [selectedFile, setSelectedFile] = useState<string | null>(null);
    const dialogRef = useRef<HTMLDivElement | null>(null);
    const contentRef = useRef<HTMLDivElement | null>(null);
    const heightTimerRef = useRef<number | null>(null);
    const [dialogHeightPx, setDialogHeightPx] = useState<number | null>(null);
    const filters = useMemo(() => (extFilter ?? []).map((e) => e.toLowerCase()), [extFilter]);

    // Load allowed browse roots configured for this project.
    async function loadRoots() {
        setBusy(true);
        setErr(null);
        try {
            const res = await listFsRoots(slug);
            setRoots(res.roots ?? []);
            setHomePath(res.hifirunner_home ?? null);
            setHomeSource(res.hifirunner_home_source ?? null);
            setRootsJsonPath(res.roots_json_path ?? null);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(false);
        }
    }

    // Load entries for the requested directory path.
    async function loadPath(nextPath: string) {
        setSelectedFile(null);
        setBusy(true);
        setErr(null);
        try {
            const res = await listFs(slug, nextPath);
            setPath(res.path);
            setEntries(res.entries ?? []);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(false);
        }
    }
    useEffect(() => {
        if (!open)
            return;
        void loadRoots().then(() => {
            if (initialPath) {
                void loadPath(initialPath);
            }
        });
        setPath(null);
        setEntries([]);
        setErr(null);
        setSelectedFile(null);
    }, [open, slug, initialPath]);
    useLayoutEffect(() => {
        if (!open)
            return;
        const dialog = dialogRef.current;
        const content = contentRef.current;
        if (!dialog || !content)
            return;
        if (heightTimerRef.current) {
            window.clearTimeout(heightTimerRef.current);
            heightTimerRef.current = null;
        }
        const prev = dialog.getBoundingClientRect().height;
        if (!Number.isNaN(prev) && prev > 0)
            setDialogHeightPx(prev);
        const next = content.getBoundingClientRect().height;
        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                setDialogHeightPx(next);
                heightTimerRef.current = window.setTimeout(() => {
                    setDialogHeightPx(null);
                    heightTimerRef.current = null;
                }, 220);
            });
        });
    }, [
        open,
        path,
        busy,
        err,
        roots.length,
        entries.length,
        selectedFile,
    ]);
    if (!open)
        return null;
    const canSelectDir = mode === "dir" && path;
    const canSelectFile = mode === "file" && selectedFile;
    const showEntries = path !== null;
    const showHomeWarning = homeSource === "default" && Boolean(homePath && homePath.includes("/_hifirunner_home"));
    function showRootSelector() {
        setSelectedFile(null);
        setErr(null);
        setPath(null);
        setEntries([]);
    }
    function goUp() {
        if (!path)
            return;
        if (currentRoot && path.replace(/\/+$/, "") === currentRoot.replace(/\/+$/, "")) {
            showRootSelector();
            return;
        }
        const parent = path === "/" ? "/" : path.replace(/\/+$/, "").split("/").slice(0, -1).join("/") || "/";
        if (!parent)
            return;
        setSelectedFile(null);
        void loadPath(parent);
    }
    const filteredEntries = entries.filter((e) => {
        if (e.kind === "dir")
            return true;
        if (!filters.length)
            return true;
        const lower = e.name.toLowerCase();
        return filters.some((ext) => lower.endsWith(ext));
    });
    const currentRoot = useMemo(() => {
        if (!path)
            return null;
        const cleaned = roots.map((r) => r.replace(/\/+$/, ""));
        const match = cleaned
            .filter((r) => path === r || path.startsWith(r + "/"))
            .sort((a, b) => b.length - a.length)[0];
        return match ?? null;
    }, [path, roots]);

    // Navigate by breadcrumb while staying under the current root.
    function navigateToBreadcrumb(crumbPath: string) {
        if (!path)
            return;
        if (currentRoot) {
            const cp = crumbPath.replace(/\/+$/, "") || "/";
            const root = currentRoot.replace(/\/+$/, "") || "/";
            const isCurrentRoot = cp === root;
            const isBelowRoot = cp.startsWith(root + "/");
            if (!isCurrentRoot && !isBelowRoot) {
                showRootSelector();
                return;
            }
        }
        void loadPath(crumbPath);
    }
    const selectText = selectLabel || (mode === "dir" ? "Select folder" : "Select file");
    const modalTitle = title || "Browse files";
    const modalDescription = description || (mode === "dir" ? "Select a folder for this data source." : "Select a file for this data source.");
    return (<div className="modalOverlay" role="dialog" aria-modal="true" aria-label="File browser" onMouseDown={(e) => {
            if (e.target === e.currentTarget)
                onClose();
        }}>
      <div ref={dialogRef} className="modalDialog modalDialogSmooth" onMouseDown={(e) => e.stopPropagation()} style={{
            maxWidth: 780,
            height: dialogHeightPx != null ? `${Math.round(dialogHeightPx)}px` : undefined,
            overflow: dialogHeightPx != null ? "hidden" : undefined,
        }}>
        <div ref={contentRef} className="modalDialogContent">
        <div className="modalHeader">
          <div>
            <div className="modalTitle">{modalTitle}</div>
            <div className="muted" style={{ marginTop: 2 }}>
              {modalDescription}
            </div>
          </div>
          <div className="row">
            <button className="btn btnGhost" type="button" onClick={onClose}>
              Cancel
            </button>
            {mode === "dir" ? (<button className="btn btnPrimary" type="button" onClick={() => onSelect(path!)} disabled={!canSelectDir}>
                {selectText}
              </button>) : (<button className="btn btnPrimary" type="button" onClick={() => selectedFile && onSelect(selectedFile, entries)} disabled={!canSelectFile}>
                {selectText}
              </button>)}
          </div>
        </div>

        <div className="modalBody">
          {busy ? <div className="pill">Loading…</div> : null}
          {err ? (<div style={{ color: "rgba(255,93,93,0.95)", fontSize: 12, marginTop: 8, whiteSpace: "pre-wrap" }}>
              {err}
            </div>) : null}

          {!showEntries ? (<div className="fileBrowserRoots">
              <div className="sectionLabel">Allowed roots</div>
              <div className="sectionHint">
                Choose a root to start browsing. You can only browse within registered data roots.
              </div>
              {homePath ? (<div className="homeInfo">
                  Active HiFiRunner home: <span className="homeInfoPath">{homePath}</span>
                  {homeSource ? ` (source: ${homeSource})` : ""}
                  {rootsJsonPath ? (<div className="homeInfoSub">roots.json: {rootsJsonPath}</div>) : null}
                </div>) : null}
              {showHomeWarning ? (<div className="homeWarning">
                  Backend is using repo-local home. To fix Docker mounts, restart backend with
                  HIFIRUNNER_HOME=/data1/HiFiRunner_home (env vars do NOT apply via --reload).
                </div>) : null}
              <div className="fileBrowserRootList">
                {roots.map((r) => (<button key={r} className="btn btnSecondary" type="button" onClick={() => void loadPath(r)}>
                    {r}
                  </button>))}
                {roots.length === 0 && !busy ? (<div className="emptyState">
                    <div className="emptyStateIcon">📂</div>
                    <div className="emptyStateText">No roots configured yet. Add roots in project settings.</div>
                  </div>) : null}
              </div>
            </div>) : (<div className="fileBrowserBody">
              <div className="fileBrowserHeader">
                <nav className="fileBrowserBreadcrumbs" aria-label="Directory breadcrumbs">
                  {pathToBreadcrumbs(path!).map((crumb, i, arr) => (<React.Fragment key={crumb.path}>
                      {i > 0 ? <span className="fileBrowserSep">/</span> : null}
                      <button type="button" className={`fileBrowserBreadcrumb${i === arr.length - 1 ? " current" : ""}`} onClick={() => i < arr.length - 1 && navigateToBreadcrumb(crumb.path)} disabled={i === arr.length - 1} aria-current={i === arr.length - 1 ? "location" : undefined}>
                        {crumb.name}
                      </button>
                    </React.Fragment>))}
                </nav>
                <button className="btn btnGhost" type="button" onClick={goUp} disabled={path === "/"} aria-label="Go up one directory">
                  ← Back
                </button>
              </div>
              {currentRoot ? <div className="fileBrowserCurrentRoot">Root: {currentRoot}</div> : null}
              <div className="muted" style={{ fontFamily: "var(--mono)", fontSize: 12 }}>
                Current directory: {path}
              </div>

              <div className="fileBrowserList">
                {filteredEntries.map((e) => (<button key={e.path} type="button" className={`fileBrowserEntry${selectedFile === e.path ? " selected" : ""}`} onClick={() => {
                    if (e.kind === "dir") {
                        setSelectedFile(null);
                        void loadPath(e.path);
                    }
                    else if (mode === "file") {
                        setSelectedFile(e.path);
                    }
                }} aria-label={e.kind === "dir" ? `Open folder ${e.name}` : `Select file ${e.name}`}>
                    <span className={`fileIcon ${e.kind}`} aria-hidden="true"/>
                    <span>{e.name}</span>
                  </button>))}
                {filteredEntries.length === 0 && !busy ? (<div className="emptyState">
                    <div className="emptyStateText">This folder is empty.</div>
                  </div>) : null}
              </div>
            </div>)}
        </div>
        </div>
      </div>
    </div>);
}
