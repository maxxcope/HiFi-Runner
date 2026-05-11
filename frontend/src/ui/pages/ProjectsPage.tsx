import React, { useEffect, useState } from "react";
import { createProject, deleteProject, listProjects } from "../../domain/api";
import type { ProjectSummary } from "../../domain/types";
import { Hint } from "../components/Hint";
export function ProjectsPage(props: {
    onOpenProject: (slug: string) => void;
}) {
    const { onOpenProject } = props;
    const [projects, setProjects] = useState<ProjectSummary[]>([]);
    const [name, setName] = useState<string>("");
    const [description, setDescription] = useState<string>("");
    const [busy, setBusy] = useState<boolean>(false);
    const [err, setErr] = useState<string | null>(null);
    const [confirmDelete, setConfirmDelete] = useState<ProjectSummary | null>(null);
    const [deleteBusy, setDeleteBusy] = useState<boolean>(false);
    async function refresh() {
        setBusy(true);
        setErr(null);
        try {
            const res = await listProjects();
            setProjects(res.projects ?? []);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(false);
        }
    }
    useEffect(() => {
        void refresh();
    }, []);
    async function handleCreate() {
        const trimmed = name.trim();
        if (!trimmed) {
            setErr("Project name is required.");
            return;
        }
        setBusy(true);
        setErr(null);
        try {
            const res = await createProject(trimmed, description.trim() || undefined);
            setName("");
            setDescription("");
            await refresh();
            onOpenProject(res.project.slug);
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setBusy(false);
        }
    }
    async function handleDeleteConfirmed() {
        if (!confirmDelete)
            return;
        setDeleteBusy(true);
        setErr(null);
        try {
            await deleteProject(confirmDelete.slug);
            setConfirmDelete(null);
            await refresh();
        }
        catch (e) {
            setErr(String(e));
        }
        finally {
            setDeleteBusy(false);
        }
    }
    return (<section className="AppSurface" style={{ marginTop: 18 }}>
      <div className="surfaceSplit">
        <div className="surfaceSection">
          <div className="surfaceSectionHeader">
            <h2>Projects</h2>
            <div className="row">
              <span className="hint">{busy ? "Loading…" : `${projects.length} project(s)`}</span>
              <button className="btn btnGhost" type="button" onClick={refresh} disabled={busy} aria-label="Refresh projects list">
                Refresh
              </button>
            </div>
          </div>
          <div className="surfaceSectionBody">
            {err ? (<div style={{ color: "rgba(255,93,93,0.95)", fontSize: 12, marginBottom: 10 }}>{err}</div>) : null}
            <table className="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Slug</th>
                  <th>Created</th>
                  <th />
                  <th className="actionCol"/>
                </tr>
              </thead>
              <tbody>
                {projects.map((p) => (<tr key={p.slug} onDoubleClick={() => onOpenProject(p.slug)}>
                    <td>{p.name}</td>
                    <td style={{ fontFamily: "var(--mono)" }}>{p.slug}</td>
                    <td style={{ fontFamily: "var(--mono)", fontSize: 12 }}>{p.created_at}</td>
                    <td>
                      <button className="btn btnSecondary" type="button" onClick={() => onOpenProject(p.slug)}>
                        Open
                      </button>
                    </td>
                    <td className="actionCol">
                      <button className="btn btnGhost iconBtn" type="button" onClick={() => setConfirmDelete(p)} aria-label={`Delete project ${p.name}`} title="Delete project">
                        <svg viewBox="0 0 24 24" aria-hidden="true">
                          <path d="M9 3h6l1 2h4v2H4V5h4l1-2zm1 6v8m4-8v8M6 7h12l-1 13H7L6 7z" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"/>
                        </svg>
                      </button>
                    </td>
                  </tr>))}
                {projects.length === 0 ? (<tr>
                    <td colSpan={5}>
                      <div className="emptyState">
                        <div className="emptyStateIcon">📁</div>
                        <div className="emptyStateText">No projects yet. Create one to get started.</div>
                      </div>
                    </td>
                  </tr>) : null}
              </tbody>
            </table>
          </div>
        </div>

        <div className="surfaceSection">
          <div className="surfaceSectionHeader">
            <h2>Create a project</h2>
            <Hint text="Projects live under _hifirunner_home on disk."/>
          </div>
          <div className="surfaceSectionBody">
            <div className="formGrid" style={{ gridTemplateColumns: "1fr" }}>
              <div className="field">
                <label>Project name</label>
                <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Mouse cohort A"/>
              </div>
              <div className="field">
                <label>Description (optional)</label>
                <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Notes for this project"/>
              </div>
              <div className="row">
                <button className="btn btnPrimary" type="button" onClick={handleCreate} disabled={busy}>
                  Create project
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
      {confirmDelete ? (<div className="modalOverlay" role="dialog" aria-modal="true" aria-label="Confirm delete">
          <div className="modalDialog" onMouseDown={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div className="modalHeader">
              <div>
                <div className="modalTitle">Delete project?</div>
                <div className="muted" style={{ marginTop: 2 }}>
                  This will permanently remove project "{confirmDelete.name}" and its files.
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
        </div>) : null}
    </section>);
}
