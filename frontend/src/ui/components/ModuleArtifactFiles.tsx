import React, { useEffect, useState } from "react";
import { getRunArtifactBundleUrl, readRunArtifactList } from "../../domain/api";
type Props = {
    runDir: string;
    moduleKey: string;
    sampleId: string;
    artifactScope?: "all" | "sample" | "cohort" | "run";
};
export function ModuleArtifactFiles({ runDir, moduleKey, sampleId, artifactScope = "sample" }: Props) {
    const [state, setState] = useState<"idle" | "loading" | "done" | "error">("idle");
    const [files, setFiles] = useState<{
        path: string;
        name: string;
    }[]>([]);
    const [err, setErr] = useState<string | null>(null);
    const [selectedPaths, setSelectedPaths] = useState<Set<string>>(new Set());
    const [downloading, setDownloading] = useState(false);
    useEffect(() => {
        let cancelled = false;
        setState("loading");
        setErr(null);
        readRunArtifactList(runDir, moduleKey, sampleId, artifactScope)
            .then((res) => {
            if (!cancelled) {
                const list = res.files ?? [];
                setFiles(list);
                setSelectedPaths(new Set(list.map((f) => f.path)));
                setState("done");
            }
        })
            .catch((e) => {
            if (!cancelled) {
                setFiles([]);
                setErr(String(e?.message || e));
                setState("error");
            }
        });
        return () => {
            cancelled = true;
        };
    }, [runDir, moduleKey, sampleId, artifactScope]);
    const hasFiles = files.length > 0;
    const selectedCount = selectedPaths.size;
    const allSelected = hasFiles && selectedCount === files.length;
    const noneSelected = selectedCount === 0;
    const togglePath = (path: string) => {
        setSelectedPaths((prev) => {
            const next = new Set(prev);
            if (next.has(path))
                next.delete(path);
            else
                next.add(path);
            return next;
        });
    };
    const selectAll = () => setSelectedPaths(new Set(files.map((f) => f.path)));
    const deselectAll = () => setSelectedPaths(new Set());
    const handleDownloadSelected = async () => {
        if (noneSelected)
            return;
        setDownloading(true);
        try {
            const paths = Array.from(selectedPaths);
            const downloadUrl = getRunArtifactBundleUrl(runDir, moduleKey, sampleId, paths, artifactScope);
            const res = await fetch(downloadUrl, { credentials: "include" });
            if (!res.ok)
                throw new Error(await res.text());
            const blob = await res.blob();
            const cd = res.headers.get("Content-Disposition") || "";
            const match = cd.match(/filename\*?=(?:UTF-8'')?["']?([^"'\s;]+)["']?/i) || cd.match(/filename=["']?([^"'\s;]+)["']?/i);
            const nameFromServer = match ? match[1].trim() : null;
            const fallbackName = `${moduleKey}_${sampleId}.zip`.replace(/[^a-zA-Z0-9._-]/g, "_");
            const downloadName = (nameFromServer && nameFromServer.toLowerCase().endsWith(".zip")) ? nameFromServer : fallbackName;
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = downloadName;
            a.style.display = "none";
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        }
        catch (e) {
            console.error("Download failed:", e);
        }
        finally {
            setDownloading(false);
        }
    };
    return (<section className="moduleArtifactFiles" aria-label="Module output files">
      <div className="moduleArtifactFilesHeader">
        <h3 className="moduleArtifactFilesTitle">Output files</h3>
        {state === "done" && hasFiles && (<div className="moduleArtifactFilesActions">
            <span className="moduleArtifactFilesSelectLinks">
              <button type="button" className="btnLink" onClick={selectAll} aria-pressed={allSelected}>
                Select all
              </button>
              <span className="moduleArtifactFilesSelectSep">·</span>
              <button type="button" className="btnLink" onClick={deselectAll} aria-pressed={noneSelected}>
                Deselect all
              </button>
            </span>
            <button type="button" className="btn btnPrimary moduleArtifactFilesDownload" onClick={handleDownloadSelected} disabled={noneSelected || downloading} title={noneSelected ? "Select at least one file" : `Download ${selectedCount} selected file(s) as zip`}>
              {downloading ? "Downloading…" : `Download selected (${selectedCount})`}
            </button>
          </div>)}
      </div>
      {state === "loading" && (<p className="muted moduleArtifactFilesStatus">Loading file list…</p>)}
      {state === "error" && (<p className="moduleArtifactFilesStatus moduleArtifactFilesError">{err}</p>)}
      {state === "done" && !hasFiles && (<p className="muted moduleArtifactFilesStatus">No output files found for this module and sample.</p>)}
      {state === "done" && hasFiles && (<>
          <p className="muted moduleArtifactFilesHint">Select the files to include in the zip, then click Download selected.</p>
          <ul className="moduleArtifactFilesList" role="list">
            {files.map((f) => (<li key={f.path} className="moduleArtifactFilesItem">
                <label className="moduleArtifactFilesItemLabel">
                  <input type="checkbox" checked={selectedPaths.has(f.path)} onChange={() => togglePath(f.path)} className="moduleArtifactFilesCheckbox" aria-label={`Include ${f.name} in download`}/>
                  <code className="moduleArtifactFilesPath" title={f.path}>
                    {f.path}
                  </code>
                </label>
              </li>))}
          </ul>
        </>)}
    </section>);
}
