import React from "react";
import { ProjectDataSourcesPage } from "./ProjectDataSourcesPage";
export function ProjectSettingsPage(props: {
    slug: string;
    onContinue?: (slug: string) => void;
}) {
    const { slug } = props;
    const { onContinue } = props;
    return (<div style={{ display: "grid", gap: 14 }}>
      <section className="panel">
        <div className="panelHeader">
          <h2>Project settings</h2>
          <span className="hint">Defaults &amp; catalog tools</span>
        </div>
        <div className="panelBody">
          <div className="muted">
            Optional: set project defaults so New run is faster. You can still override per run.
          </div>
        </div>
      </section>

      <ProjectDataSourcesPage slug={slug} onContinue={onContinue ?? (() => undefined)}/>
    </div>);
}
