import React, { createContext, useContext, useState } from "react";
import type { Project } from "../../domain/types";
type ProjectTab = "runs" | "run" | "settings";
export type HeaderOverride = {
    backLabel: string;
    onBack: () => void;
    title: string;
};
const ProjectHeaderActionsContext = createContext<{
    setHeaderActions: (node: React.ReactNode) => void;
} | null>(null);
const ProjectHeaderOverrideContext = createContext<{
    setHeaderOverride: (v: HeaderOverride | null) => void;
} | null>(null);
export function useProjectHeaderActions() {
    return useContext(ProjectHeaderActionsContext);
}
export function useProjectHeaderOverride() {
    return useContext(ProjectHeaderOverrideContext);
}
export function ProjectShell(props: {
    slug: string;
    project?: Project;
    activeTab: ProjectTab;
    onNavigate: (tab: ProjectTab) => void;
    onBack: () => void;
    backLabel?: string;
    runName?: string;
    children: React.ReactNode;
}) {
    const { slug, project, activeTab, onNavigate, onBack, backLabel = "Back to project", runName, children } = props;
    const title = project?.name || slug;
    const [headerActions, setHeaderActions] = useState<React.ReactNode>(null);
    const [headerOverride, setHeaderOverride] = useState<HeaderOverride | null>(null);
    const showOverride = headerOverride != null;
    return (<ProjectHeaderActionsContext.Provider value={{ setHeaderActions }}>
      <ProjectHeaderOverrideContext.Provider value={{ setHeaderOverride }}>
        <section className="AppSurface" style={{ marginTop: 18 }}>
          <div className="surfaceHeader projectHeader">
            <div className="projectHeaderInfo">
              {showOverride ? (<>
                  <button className="btn btnGhost" type="button" onClick={headerOverride.onBack} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <span aria-hidden>←</span> {headerOverride.backLabel}
                  </button>
                  <div>
                    <div className="projectTitle projectTitleModule">{headerOverride.title}</div>
                  </div>
                </>) : (<>
                  <button className="btn btnGhost" type="button" onClick={onBack}>
                    {backLabel}
                  </button>
                  <div>
                    <div className="projectTitle">{title}{runName ? ` – ${runName}` : ""}</div>
                  </div>
                </>)}
            </div>
            {headerActions && !showOverride ? (<div className="projectHeaderActions">{headerActions}</div>) : null}
          </div>
          <div className="surfaceBody">{children}</div>
        </section>
      </ProjectHeaderOverrideContext.Provider>
    </ProjectHeaderActionsContext.Provider>);
}
