import React, { useEffect, useState } from "react";
import type { Project } from "../../domain/types";
import type { SystemVitalsResult } from "../../domain/api";
import { getSystemVitals, readActiveRunStatus } from "../../domain/api";
import { RunsPane } from "../panes/RunsPane";
type NextStep = "settings" | "run";

// Show recent runs, quick actions, and live system status for the project.
export function ProjectDashboardPage(props: {
    project?: Project;
    onNavigate: (step: NextStep) => void;
    onOpenRun?: (run: {
        run_id: string;
        path: string;
        mode: string;
        created_utc: string;
    }) => void;
}) {
    const { project, onNavigate, onOpenRun } = props;
    const [systemVitals, setSystemVitals] = useState<SystemVitalsResult | null>(null);
    const [activeRun, setActiveRun] = useState<{
        run_id: string;
        run_dir: string;
    } | null>(null);
    const outputRoot = project?.path ? `${project.path}/runs` : "";
    useEffect(() => {
        let cancelled = false;
        const refresh = async () => {
            try {
                const status = await readActiveRunStatus();
                if (cancelled)
                    return;
                if (status.active && status.run_id && status.run_dir) {
                    setActiveRun({ run_id: status.run_id, run_dir: status.run_dir });
                    return;
                }
                setActiveRun(null);
            }
            catch {
                if (!cancelled)
                    setActiveRun(null);
            }
        };
        void refresh();
        const id = setInterval(() => void refresh(), 3000);
        return () => {
            cancelled = true;
            clearInterval(id);
        };
    }, []);
    useEffect(() => {
        const refresh = () => getSystemVitals().then(setSystemVitals).catch(() => { });
        refresh();
        const id = setInterval(refresh, 2000);
        return () => clearInterval(id);
    }, []);
    return (<div className="surfaceSplit" style={{ gridTemplateColumns: "1.4fr 0.6fr" }}>
      <RunsPane outputRoot={outputRoot} showInput={false} title="Recent runs" embedded onOpenRun={onOpenRun} headerActions={activeRun ? (<button className="btn btnGhost" type="button" onClick={() => {
                try {
                    localStorage.setItem("hifirunner:open_progress_on_next_run_page", "1");
                }
                catch {
                }
                onNavigate("run");
            }} title={`Resume active run: ${activeRun.run_id}`}>
              View progress
            </button>) : null}/>

      <div className="surfaceSection calloutPanel">
        <div className="surfaceSectionHeader">
          <h2>New run</h2>
        </div>
        <div className="surfaceSectionBody">
          <div className="muted" style={{ marginBottom: 10 }}>
            Start a new analysis run for this project. You’ll choose the run mode and inputs in the next steps.
          </div>
          <button className="btn btnPrimary" type="button" onClick={() => onNavigate("run")}>
            New run
          </button>
          {systemVitals && (<div style={{ marginTop: 20, paddingTop: 8 }}>
              <div style={{ fontWeight: 600, fontSize: 11, marginBottom: 6 }}>System stats</div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, fontSize: 10, fontVariantNumeric: "tabular-nums" }}>
                <div>
                  <div style={{ marginBottom: 2 }}>CPU</div>
                  <div className="progressTrack" style={{ height: 8, borderRadius: 4 }}>
                    <div className="progressFill" style={{ width: `${Math.min(100, systemVitals.cpu_percent)}%`, borderRadius: 4 }}/>
                  </div>
                  <div className="muted" style={{ marginTop: 2 }}>{systemVitals.cpu_percent}%</div>
                </div>
                <div>
                  <div style={{ marginBottom: 2 }}>Memory</div>
                  <div className="progressTrack" style={{ height: 8, borderRadius: 4 }}>
                    <div className="progressFill" style={{ width: `${systemVitals.ram.percent_used}%`, borderRadius: 4 }}/>
                  </div>
                  <div className="muted" style={{ marginTop: 2 }}>{systemVitals.ram.used_gib} / {systemVitals.ram.total_gib} GiB</div>
                  {systemVitals.ram.swap_total_gib > 0 && (<div className="muted" style={{ marginTop: 1, fontSize: 9 }}>Swap: {systemVitals.ram.swap_used_gib} / {systemVitals.ram.swap_total_gib} GiB</div>)}
                </div>
                <div>
                  <div style={{ marginBottom: 2 }}>GPU</div>
                  {systemVitals.gpu ? (<>
                      <div className="progressTrack" style={{ height: 8, borderRadius: 4 }}>
                        <div className="progressFill" style={{ width: `${Math.min(100, systemVitals.gpu.utilization_percent)}%`, borderRadius: 4 }}/>
                      </div>
                      <div className="muted" style={{ marginTop: 2 }}>{systemVitals.gpu.utilization_percent}% · {systemVitals.gpu.vram_display}</div>
                      {systemVitals.gpu.temperature_c != null && (<div className="muted" style={{ marginTop: 1 }}>{systemVitals.gpu.temperature_c}°C</div>)}
                    </>) : (<div className="muted">—</div>)}
                </div>
                <div title="High I/O Wait indicates the CPU is sitting idle waiting for the disk to read/write data.">
                  <div style={{ marginBottom: 2 }}>Disk Wait</div>
                  {systemVitals.disk_io_wait_percent != null ? (<>
                      <div className="progressTrack" style={{ height: 8, borderRadius: 4, backgroundColor: systemVitals.disk_io_wait_percent > 10 ? "var(--error-bg, #3d1a1a)" : undefined }}>
                        <div className="progressFill" style={{ width: `${Math.min(100, systemVitals.disk_io_wait_percent)}%`, borderRadius: 4, backgroundColor: systemVitals.disk_io_wait_percent > 10 ? "var(--error, #c00)" : undefined }}/>
                      </div>
                      <div className="muted" style={{ marginTop: 2, color: systemVitals.disk_io_wait_percent > 10 ? "var(--error, #c00)" : undefined }}>{systemVitals.disk_io_wait_percent}%</div>
                    </>) : (<div className="muted">—</div>)}
                </div>
              </div>
            </div>)}
        </div>
      </div>
    </div>);
}
