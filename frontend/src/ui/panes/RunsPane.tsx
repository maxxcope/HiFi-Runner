import React, { useEffect, useMemo, useState } from "react";
import { deleteRun, listRuns } from "../../domain/api";
import { Hint } from "../components/Hint";
type RunRow = {
    run_id: string;
    path: string;
    mode: string;
    created_utc: string;
};

// Render the run-history table with selection and delete actions.
export function RunsPane(props: {
    outputRoot?: string;
    showInput?: boolean;
    title?: string;
    embedded?: boolean;
    onOpenRun?: (run: RunRow) => void;
    headerActions?: React.ReactNode;
} = {}) {
    const { outputRoot: outputRootProp, showInput = true, title = "Run history", embedded = false, onOpenRun, headerActions } = props;
    const [outputRoot, setOutputRoot] = useState<string>(outputRootProp ?? "");
    const [runs, setRuns] = useState<{
        run_id: string;
        path: string;
        mode: string;
        created_utc: string;
    }[]>([]);
    const [busy, setBusy] = useState<string | null>(null);
    const [err, setErr] = useState<string | null>(null);
    const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
    const [confirmDelete, setConfirmDelete] = useState<{
        run_id: string;
        path: string;
    }[] | null>(null);
    const [deleteBusy, setDeleteBusy] = useState<boolean>(false);

    // Toggle selection for a single run row.
    function toggleSelect(runId: string) {
        setSelectedIds((prev) => {
            const next = new Set(prev);
            if (next.has(runId))
                next.delete(runId);
            else
                next.add(runId);
            return next;
        });
    }

    // Toggle all rows between fully selected and fully cleared.
    function toggleSelectAll() {
        if (selectedIds.size === runs.length) {
            setSelectedIds(new Set());
        }
        else {
            setSelectedIds(new Set(runs.map((r) => r.run_id)));
        }
    }
    const canRefresh = useMemo(() => Boolean((outputRoot || "").trim()), [outputRoot]);

    // Reload the run list for the current output root.
    async function refresh(nextRoot?: string) {
        setErr(null);
        setBusy("Loading…");
        try {
            const root = (nextRoot ?? outputRoot).trim();
            const res = await listRuns(root);
            setRuns(res.runs);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(null);
        }
    }

    // Execute confirmed deletion and refresh the list after completion.
    async function handleDeleteConfirmed() {
        if (!confirmDelete || confirmDelete.length === 0)
            return;
        const root = outputRoot.trim();
        if (!root) {
            setErr("Output root is required to delete runs.");
            setConfirmDelete(null);
            return;
        }
        setDeleteBusy(true);
        setErr(null);
        try {
            for (const item of confirmDelete) {
                await deleteRun(item.path, root);
            }
            setConfirmDelete(null);
            setSelectedIds(new Set());
            await refresh(root);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setDeleteBusy(false);
        }
    }

    // Open the delete confirmation dialog for the selected rows.
    function requestDelete(items: {
        run_id: string;
        path: string;
    }[]) {
        if (items.length > 0)
            setConfirmDelete(items);
    }
    useEffect(() => {
        if (outputRootProp !== undefined) {
            setOutputRoot(outputRootProp);
            if (outputRootProp.trim()) {
                void refresh(outputRootProp);
            }
        }
    }, [outputRootProp]);
    const selectedRuns = runs.filter((r) => selectedIds.has(r.run_id));
    const header = (<div className="sectionHeaderRow">
      <div className="row">
        <h2>{title}</h2>
        <Hint text="Shows folders containing run_manifest.json."/>
      </div>
      <div className="row" style={{ gap: 8 }}>
        {headerActions}
        {selectedIds.size > 0 ? (<button className="btn btnGhost" type="button" onClick={() => requestDelete(selectedRuns)} aria-label={`Delete ${selectedIds.size} selected run(s)`}>
            Delete selected ({selectedIds.size})
          </button>) : null}
        {embedded ? (<button className="btn btnGhost" onClick={() => refresh()} disabled={!canRefresh || busy !== null} aria-label="Refresh runs list">
            Refresh
          </button>) : null}
      </div>
    </div>);
    const body = (<>
      {showInput ? (<div className="row" style={{ justifyContent: "space-between" }}>
          <div style={{ flex: 1 }}>
            <div className="field">
              <label>Output root (same folder you set when creating runs)</label>
              <input value={outputRoot} onChange={(e) => setOutputRoot(e.target.value)} placeholder="/path/to/runs"/>
            </div>
          </div>
          <div className="row" style={{ marginTop: 22 }}>
            {busy ? <span className="pill">{busy}</span> : null}
            <button className="btn btnPrimary" onClick={() => refresh()} disabled={!canRefresh}>
              Refresh
            </button>
          </div>
        </div>) : (<div className="outputRootRow">
          <span className="outputRootLabel">Output root</span>
          {busy ? (<span className="pill">{busy}</span>) : (<span className="outputRootPath">{outputRoot || "(not set)"}</span>)}
        </div>)}

      {err ? (<div style={{ marginTop: 10, color: "rgba(255,93,93,0.95)", fontSize: 12, whiteSpace: "pre-wrap" }}>{err}</div>) : null}

      <table className="table" style={{ marginTop: 12 }}>
        <thead>
          <tr>
            <th style={{ width: 36 }}>
              <input type="checkbox" className="runSelectCheckbox" checked={runs.length > 0 && selectedIds.size === runs.length} onChange={toggleSelectAll} aria-label="Select all runs" title="Select all"/>
            </th>
            <th>run_id</th>
            <th>mode</th>
            <th>created_utc</th>
            <th>path</th>
            <th className="actionCol"/>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (<tr key={r.run_id}>
              <td>
                <input type="checkbox" className="runSelectCheckbox" checked={selectedIds.has(r.run_id)} onChange={() => toggleSelect(r.run_id)} aria-label={`Select run ${r.run_id}`}/>
              </td>
              <td>{r.run_id}</td>
              <td>{r.mode}</td>
              <td>{r.created_utc}</td>
              <td style={{ fontFamily: "var(--mono)", fontSize: 11 }}>{r.path}</td>
              <td className="actionCol">
                {onOpenRun ? (<button className="btn btnGhost iconBtn" type="button" onClick={() => onOpenRun(r)} aria-label={`View results for run ${r.run_id}`} title="View results">
                    <svg viewBox="0 0 24 24" aria-hidden="true" width={18} height={18}>
                      <path d="M12 10l-4 4 4 4M16 14h-8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                    </svg>
                  </button>) : null}
                <button className="btn btnGhost iconBtn" type="button" onClick={() => requestDelete([r])} aria-label={`Delete run ${r.run_id}`} title="Delete run">
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M9 3h6l1 2h4v2H4V5h4l1-2zm1 6v8m4-8v8M6 7h12l-1 13H7L6 7z" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"/>
                  </svg>
                </button>
              </td>
            </tr>))}
          {runs.length === 0 ? (<tr>
              <td colSpan={6}>
                <div className="emptyState">
                  <div className="emptyStateIcon">🧬</div>
                  <div className="emptyStateText">No runs found yet. Create a new run to get started.</div>
                </div>
              </td>
            </tr>) : null}
        </tbody>
      </table>
    </>);
    const confirmModal = confirmDelete && confirmDelete.length > 0 ? (<div className="modalOverlay" role="dialog" aria-modal="true" aria-label="Confirm delete">
      <div className="modalDialog" onMouseDown={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <div className="modalHeader">
          <div>
            <div className="modalTitle">Delete {confirmDelete.length === 1 ? "run" : `${confirmDelete.length} runs`}?</div>
            <div className="muted" style={{ marginTop: 2 }}>
              {confirmDelete.length === 1
            ? `This will permanently remove run "${confirmDelete[0].run_id}".`
            : `This will permanently remove ${confirmDelete.length} runs: ${confirmDelete.map((x) => x.run_id).join(", ")}.`}
            </div>
          </div>
          <div className="row">
            <button className="btn btnGhost" type="button" onClick={() => setConfirmDelete(null)} disabled={deleteBusy}>
              Cancel
            </button>
            <button className="btn btnPrimary" type="button" onClick={handleDeleteConfirmed} disabled={deleteBusy}>
              {deleteBusy ? "Deleting…" : "Delete"}
            </button>
          </div>
        </div>
      </div>
    </div>) : null;
    if (embedded) {
        return (<section className="surfaceSection">
        <div className="surfaceSectionHeader">{header}</div>
        <div className="surfaceSectionBody">
          {body}
        </div>
        {confirmModal}
      </section>);
    }
    return (<div className="grid" style={{ gridTemplateColumns: "1fr" }}>
      <section className="panel">
        <div className="panelHeader">{header}</div>
        <div className="panelBody">
          {body}
        </div>
        {confirmModal}
      </section>
    </div>);
}
