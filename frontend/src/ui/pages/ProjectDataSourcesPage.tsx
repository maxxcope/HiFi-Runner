import React, { useEffect, useMemo, useState } from "react";
import { buildProjectCatalog, readProject, updateProjectSources } from "../../domain/api";
import type { Project, ProjectDataSources } from "../../domain/types";
import { FileBrowserModal } from "../components/FileBrowserModal";
type BrowseTarget = "aligned_root" | "raw_hifi_root" | "reference_fasta" | null;
export function ProjectDataSourcesPage(props: {
    slug: string;
    onContinue: (slug: string) => void;
}) {
    const { slug, onContinue } = props;
    const [project, setProject] = useState<Project | null>(null);
    const [sources, setSources] = useState<ProjectDataSources>({});
    const [catalogSummary, setCatalogSummary] = useState<{
        items: number;
        missing_bai: number;
    } | null>(null);
    const [busy, setBusy] = useState<string | null>(null);
    const [err, setErr] = useState<string | null>(null);
    const [browseTarget, setBrowseTarget] = useState<BrowseTarget>(null);
    async function loadProject() {
        setBusy("Loading project…");
        setErr(null);
        try {
            const res = await readProject(slug);
            setProject(res.project);
            setSources(res.project.data_sources ?? {});
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(null);
        }
    }
    useEffect(() => {
        void loadProject();
    }, [slug]);
    const hasAligned = Boolean((sources.aligned_root || "").trim());
    const hasRaw = Boolean((sources.raw_hifi_root || "").trim());
    const hasReference = Boolean((sources.reference_fasta || "").trim());
    const browseMode = useMemo(() => {
        if (!browseTarget)
            return null;
        return browseTarget === "reference_fasta" ? "file" : "dir";
    }, [browseTarget]);
    function updateSource(key: keyof ProjectDataSources, value: string) {
        setSources((prev) => ({ ...prev, [key]: value }));
    }
    async function saveSources() {
        setBusy("Saving sources…");
        setErr(null);
        try {
            const res = await updateProjectSources(slug, sources);
            setProject(res.project);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(null);
        }
    }
    async function buildCatalog() {
        setBusy("Scanning aligned BAMs…");
        setErr(null);
        try {
            const res = await buildProjectCatalog(slug);
            setCatalogSummary(res.summary);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(null);
        }
    }
    return (<div className="grid" style={{ gridTemplateColumns: "1fr 0.9fr" }}>
      <section className="panel">
        <div className="panelHeader">
          <h2>Data Sources</h2>
          <span className="hint">{project ? project.name : "Loading project…"}</span>
        </div>
        <div className="panelBody">
          {busy ? <span className="pill">{busy}</span> : null}
          {err ? (<div style={{ color: "rgba(255,93,93,0.95)", fontSize: 12, marginTop: 8, whiteSpace: "pre-wrap" }}>{err}</div>) : null}

          <div className="formGrid" style={{ gridTemplateColumns: "1fr" }}>
            <div className="field">
              <label>aligned_root (directory)</label>
              <div className="row">
                <input value={sources.aligned_root ?? ""} onChange={(e) => updateSource("aligned_root", e.target.value)} placeholder="/data/aligned"/>
                <button className="btn" type="button" onClick={() => setBrowseTarget("aligned_root")}>
                  Browse…
                </button>
              </div>
              <div className="muted" style={{ marginTop: 4 }}>
                Optional. Used to scan BAMs for aligned_bam entry mode.
              </div>
            </div>
            <div className="field">
              <label>raw_hifi_root (directory)</label>
              <div className="row">
                <input value={sources.raw_hifi_root ?? ""} onChange={(e) => updateSource("raw_hifi_root", e.target.value)} placeholder="/data/hifi_raw"/>
                <button className="btn" type="button" onClick={() => setBrowseTarget("raw_hifi_root")}>
                  Browse…
                </button>
              </div>
              <div className="muted" style={{ marginTop: 4 }}>
                Optional. Enables raw_hifi entry mode.
              </div>
            </div>
            <div className="field">
              <label>reference_fasta (file)</label>
              <div className="row">
                <input value={sources.reference_fasta ?? ""} onChange={(e) => updateSource("reference_fasta", e.target.value)} placeholder="/refs/mm39.fa"/>
                <button className="btn" type="button" onClick={() => setBrowseTarget("reference_fasta")}>
                  Browse…
                </button>
              </div>
              <div className="muted" style={{ marginTop: 4 }}>
                Optional for aligned_bam, required for raw_hifi.
              </div>
            </div>
            <div className="row">
              <button className="btn btnPrimary" type="button" onClick={saveSources} disabled={busy !== null}>
                Save sources
              </button>
              <button className="btn" type="button" onClick={buildCatalog} disabled={!hasAligned || busy !== null}>
                Scan &amp; build catalog
              </button>
              <button className="btn" type="button" onClick={() => onContinue(slug)} disabled={busy !== null}>
                Continue to run setup
              </button>
            </div>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panelHeader">
          <h2>Catalog</h2>
          <span className="hint">Paths only (no inference)</span>
        </div>
        <div className="panelBody">
          <div className="muted">
            {hasAligned ? "Aligned roots registered. Scan to build catalog.json." : "No aligned_root yet. Add one to scan for BAMs."}
          </div>
          <div style={{ marginTop: 10 }}>
            <div className="infoBox">
              <div className="infoBoxTitle">Current sources</div>
              <div className="muted" style={{ marginTop: 6 }}>
                aligned_root: {hasAligned ? sources.aligned_root : "(not set)"}
                <br />
                raw_hifi_root: {hasRaw ? sources.raw_hifi_root : "(not set)"}
                <br />
                reference_fasta: {hasReference ? sources.reference_fasta : "(not set)"}
              </div>
            </div>
          </div>
          {catalogSummary ? (<div style={{ marginTop: 12 }}>
              <div className="infoBox">
                <div className="infoBoxTitle">Last scan summary</div>
                <div className="muted" style={{ marginTop: 6 }}>
                  Found {catalogSummary.items} catalog item(s). Missing {catalogSummary.missing_bai} BAI(s).
                </div>
              </div>
            </div>) : null}
        </div>
      </section>

      {browseTarget ? (<FileBrowserModal slug={slug} open mode={browseMode!} extFilter={browseTarget === "reference_fasta" ? [".fa", ".fasta"] : undefined} onSelect={(p) => {
                updateSource(browseTarget, p);
                setBrowseTarget(null);
            }} onClose={() => setBrowseTarget(null)}/>) : null}
    </div>);
}
