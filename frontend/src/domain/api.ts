import type { Project, ProjectCatalog, ProjectSummary, ProjectDataSources, RunConfig, } from "./types";
import { API_BASE_URL } from "../config/apiBase";
export type ValidateResult = {
    ok: boolean;
    errors: string[];
};
export type YamlResult = {
    yaml: string;
};
export type CreateRunResult = {
    run_id: string;
    run_dir: string;
};
export type RunStateResult = {
    run_state: any;
};
export type ActiveRunStatusResult = {
    active: boolean;
    run_id: string | null;
    run_dir: string | null;
    overall_state: string | null;
    lock: {
        present: boolean;
        healthy: boolean;
        stale_reason: string | null;
        acquired_at: string | null;
        owner_pid: number | null;
        backend_instance_id: string | null;
    };
    backend: {
        pid: number;
        instance_id: string;
        hifirunner_home: string;
        hifirunner_home_source: "env" | "default";
    };
};
export type ListRunsResult = {
    runs: {
        run_id: string;
        path: string;
        mode: string;
        created_utc: string;
    }[];
};
export type ReadRunYamlResult = {
    yaml: string;
};
export type ReadRunManifestResult = {
    manifest: any;
};
export type ReadTaskGraphResult = {
    task_graph: any;
};
export type ReadRunSummaryResult = {
    summary: {
        sample_metrics?: Record<string, {
            align?: {
                mapped_pct?: number;
                mean_depth?: number;
            };
            qc?: {
                mean_cov?: number;
                pct_20x?: number;
                reads_m?: number;
                pct_q20?: number;
                dup_pct?: number;
                mean_read_kb?: number;
            };
            snv?: {
                snvs?: number;
                indels?: number;
                ts_tv?: number;
                het?: number;
                hom?: number;
                gq50?: number;
            };
            sv?: {
                del?: number;
                ins?: number;
                inv?: number;
                dup?: number;
                bnd?: number;
            };
            cnv?: {
                segments?: number;
                gains?: number;
                losses?: number;
                mb_affected?: number;
                sample_id?: string;
            };
            tr?: {
                loci?: number;
                expansions?: number;
                contractions?: number;
            };
            phasing?: {
                phased_pct?: number;
                n_blocks?: number;
                n50?: number;
                switch_err_pct?: number;
            };
            methylation?: {
                cpg_methylation_pct?: number;
                cpg_sites_m?: number;
            };
            mtdna?: {
                het_variants?: number | null;
                max_het_pct?: number | null;
                mean_depth?: number | null;
                status?: string;
                warning?: string;
            };
        }>;
        compare_metrics?: {
            scopes?: Record<string, any>;
            within_mouse?: Record<string, {
                samples?: string[];
                sv?: {
                    error?: string;
                    shared?: number;
                    private_total?: number;
                    private_by_sample?: Record<string, number>;
                    artifact_path?: string;
                    expected_samples?: string[];
                    artifact_samples?: string[];
                    per_sample_sv_counts?: Record<string, number>;
                    bounds?: {
                        shared_le_min?: number;
                        private_total_le_sum?: number;
                    };
                };
                snv?: {
                    error?: string;
                    status?: string;
                    pairwise_shared?: Array<{
                        sample_a: string;
                        sample_b: string;
                        shared: number;
                    }>;
                };
                tr?: {
                    error?: string;
                    status?: string;
                    reason?: string;
                    reason_code?: string;
                    shared_loci?: number;
                    private_total?: number;
                    private_by_sample?: Record<string, number>;
                    diff_loci?: number;
                    diff_by_sample?: Record<string, number>;
                    artifact_path?: string;
                };
                methylation?: {
                    error?: string;
                    status?: string;
                    reason?: string;
                    reason_code?: string;
                    shared_sites?: number;
                    private_total?: number;
                    private_by_sample?: Record<string, number>;
                    diff_sites?: number;
                    diff_by_sample?: Record<string, number>;
                    artifact_path?: string;
                };
                mtdna?: {
                    error?: string;
                    status?: string;
                    reason?: string;
                    reason_code?: string;
                    shared_variants?: number;
                    private_total?: number;
                    private_by_sample?: Record<string, number>;
                    diff_variants?: number;
                    diff_by_sample?: Record<string, number>;
                    mode?: string;
                    artifact_path?: string;
                };
            }>;
            pedigree?: Record<string, PedigreeCompareUnitSummary>;
        };
    };
};
export type PedigreeCompareModuleStatus = "ok" | "partial" | "no_artifacts" | "unsupported";
export type PedigreeCompareModuleSummary = {
    module?: string;
    status?: PedigreeCompareModuleStatus | string;
    summary_type?: string;
    metrics?: Record<string, unknown>;
    notes?: string[];
};
export type PedigreeCompareUnitSummary = {
    scope?: string;
    scope_type?: string;
    scope_id?: string;
    unit_type?: string;
    tissue?: string;
    child_mouse_id?: string;
    mother_mouse_id?: string;
    father_mouse_id?: string;
    child_sample_id?: string;
    mother_sample_id?: string;
    father_sample_id?: string;
    relationship?: {
        child_mouse?: string;
        mother_mouse?: string;
        father_mouse?: string;
    };
    samples?: {
        child?: string;
        mother?: string;
        father?: string;
    };
    modules?: Record<string, PedigreeCompareModuleSummary>;
};
export type RunLogsResult = {
    server_time: string;
    run_dir: string;
    log_sources: {
        label: string;
        rel: string;
    }[];
    selected: {
        label: string;
        rel: string;
    } | null;
    view: "merged" | "file";
    log_tail: string;
    merged_tail: string;
    last_error: {
        stage: string;
        message: string;
    } | null;
};
export type RunContainerStatsResult = {
    run_dir: string;
    containers: {
        id: string;
        name: string;
        cpu_percent: string;
        mem_usage: string;
        uptime: string;
    }[];
};
export type SystemVitalsResult = {
    cpu_percent: number;
    ram: {
        total_gib: number;
        used_gib: number;
        available_gib: number;
        percent_used: number;
        swap_total_gib: number;
        swap_used_gib: number;
        swap_percent_used: number;
    };
    gpu: {
        utilization_percent: number;
        vram_used_mb: number;
        vram_total_mb: number;
        vram_display: string;
        temperature_c: number | null;
    } | null;
    disk_io_wait_percent: number | null;
};
export type ProjectListResult = {
    projects: ProjectSummary[];
};
export type ProjectCreateResult = {
    project: ProjectSummary;
};
export type ProjectReadResult = {
    project: Project;
    catalog_exists: boolean;
};
export type ProjectUpdateSourcesResult = {
    project: Project;
};
export type ProjectBuildCatalogResult = {
    catalog: ProjectCatalog;
    summary: {
        items: number;
        missing_bai: number;
    };
};
export type ProjectCatalogResult = {
    catalog: ProjectCatalog;
};
export type FsRootsResult = {
    roots: string[];
    hifirunner_home?: string;
    hifirunner_home_source?: "env" | "default";
    roots_json_path?: string;
};
export type FsListResult = {
    path: string;
    entries: {
        name: string;
        path: string;
        kind: "file" | "dir";
    }[];
};
export type ProjectDeleteResult = {
    deleted: string;
};
export type RunDeleteResult = {
    deleted: string;
};
type ApiErrorPayload = {
    status: number;
    url: string;
    bodyText: string;
    bodyJson?: any;
};
async function postJson<T>(path: string, body: unknown): Promise<T> {
    const url = `${API_BASE_URL}${path}`;
    const res = await fetch(url, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
    });
    if (!res.ok) {
        const txt = await res.text();
        let parsed: any;
        try {
            parsed = JSON.parse(txt);
        }
        catch {
            parsed = undefined;
        }
        const err = new Error(txt || res.statusText) as Error & ApiErrorPayload;
        err.status = res.status;
        err.url = url;
        err.bodyText = txt;
        err.bodyJson = parsed;
        throw err;
    }
    return (await res.json()) as T;
}
async function getJson<T>(url: URL): Promise<T> {
    const res = await fetch(url.toString());
    if (!res.ok) {
        const txt = await res.text();
        let parsed: any;
        try {
            parsed = JSON.parse(txt);
        }
        catch {
            parsed = undefined;
        }
        const err = new Error(txt || res.statusText) as Error & ApiErrorPayload;
        err.status = res.status;
        err.url = url.toString();
        err.bodyText = txt;
        err.bodyJson = parsed;
        throw err;
    }
    return (await res.json()) as T;
}
export async function validateConfig(cfg: RunConfig): Promise<ValidateResult> {
    return await postJson<ValidateResult>("/api/validate", { config: cfg });
}
export async function exportYaml(cfg: RunConfig): Promise<YamlResult> {
    return await postJson<YamlResult>("/api/export/yaml", { config: cfg });
}
export async function createRun(cfg: RunConfig): Promise<CreateRunResult> {
    return await postJson<CreateRunResult>("/api/run/launch", { config: cfg });
}
export async function freezeRun(cfg: RunConfig): Promise<CreateRunResult> {
    return await postJson<CreateRunResult>("/api/run/freeze", { config: cfg });
}
export async function launchRunFromDir(runDir: string, cfg: RunConfig): Promise<CreateRunResult> {
    return await postJson<CreateRunResult>("/api/run/launch", { run_dir: runDir, config: cfg });
}
export async function readRunYaml(runDir: string): Promise<ReadRunYamlResult> {
    const u = new URL("/api/run/config/yaml", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ReadRunYamlResult;
}
export async function readRunManifest(runDir: string): Promise<ReadRunManifestResult> {
    const u = new URL("/api/run/manifest", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ReadRunManifestResult;
}
export async function readTaskGraph(runDir: string): Promise<ReadTaskGraphResult> {
    const u = new URL("/api/run/task_graph", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ReadTaskGraphResult;
}
export async function readRunSummary(runDir: string): Promise<ReadRunSummaryResult> {
    const u = new URL("/api/run/summary", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    u.searchParams.set("t", String(Date.now()));
    const res = await fetch(u.toString(), { cache: "no-store" });
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ReadRunSummaryResult;
}
export type RunPlotsIndexResult = {
    module_key: string;
    sample_id: string;
    generated_utc: string;
    plots: Array<{
        plot_id: string;
        title: string;
        caption: string;
        filename: string;
        source_files: string[];
    }>;
};
export async function readRunPlotsIndex(runDir: string, sampleId: string, moduleKey: string): Promise<RunPlotsIndexResult | null> {
    const u = new URL("/api/run/plots/index", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    u.searchParams.set("sample_id", sampleId);
    u.searchParams.set("module_key", moduleKey);
    const res = await fetch(u.toString());
    if (res.status === 404)
        return null;
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as RunPlotsIndexResult;
}
export function getRunArtifactUrl(runDir: string, relativePath: string): string {
    const u = new URL("/api/run/artifact", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    u.searchParams.set("path", relativePath);
    return u.toString();
}
export type RunArtifactListResult = {
    run_dir: string;
    module: string;
    scope: string;
    sample_id: string | null;
    files: {
        path: string;
        name: string;
    }[];
};
export async function readRunArtifactList(
    runDir: string,
    module: string,
    sampleId: string,
    scope: "all" | "sample" | "cohort" | "run" = "all",
): Promise<RunArtifactListResult> {
    const u = new URL("/api/run/artifact-list", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    u.searchParams.set("module", module);
    u.searchParams.set("sample_id", sampleId);
    u.searchParams.set("scope", scope);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as RunArtifactListResult;
}
export function getRunArtifactBundleUrl(
    runDir: string,
    module: string,
    sampleId: string,
    paths?: string[],
    scope: "all" | "sample" | "cohort" | "run" = "all",
): string {
    const u = new URL("/api/run/artifact-bundle", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    u.searchParams.set("module", module);
    u.searchParams.set("sample_id", sampleId);
    u.searchParams.set("scope", scope);
    if (paths && paths.length > 0) {
        paths.forEach((p) => u.searchParams.append("paths", p));
    }
    return u.toString();
}
export async function readRunState(runDir: string): Promise<RunStateResult> {
    const u = new URL("/api/run/state", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    return await getJson<RunStateResult>(u);
}
export async function readActiveRunStatus(): Promise<ActiveRunStatusResult> {
    const u = new URL("/api/run/active", API_BASE_URL);
    return await getJson<ActiveRunStatusResult>(u);
}
export async function readRunLogs(runDir: string, opts?: {
    view?: "merged" | "file";
    which?: string;
    lines?: number;
    maxFiles?: number;
}): Promise<RunLogsResult> {
    const u = new URL("/api/run/logs", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    if (opts?.view)
        u.searchParams.set("view", opts.view);
    if (opts?.which)
        u.searchParams.set("which", opts.which);
    if (opts?.lines)
        u.searchParams.set("lines", String(opts.lines));
    if (opts?.maxFiles)
        u.searchParams.set("max_files", String(opts.maxFiles));
    return await getJson<RunLogsResult>(u);
}
export async function readRunContainerStats(runDir: string): Promise<RunContainerStatsResult> {
    const u = new URL("/api/run/container-stats", API_BASE_URL);
    u.searchParams.set("run_dir", runDir);
    return await getJson<RunContainerStatsResult>(u);
}
export async function getSystemVitals(): Promise<SystemVitalsResult> {
    const u = new URL("/api/system/vitals", API_BASE_URL);
    return await getJson<SystemVitalsResult>(u);
}
export async function listRuns(outputRoot: string): Promise<ListRunsResult> {
    const u = new URL("/api/runs", API_BASE_URL);
    u.searchParams.set("output_root", outputRoot);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ListRunsResult;
}
export async function listProjects(): Promise<ProjectListResult> {
    const res = await fetch(`${API_BASE_URL}/api/projects`);
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ProjectListResult;
}
export async function createProject(name: string, description?: string): Promise<ProjectCreateResult> {
    return await postJson<ProjectCreateResult>("/api/projects/create", { name, description });
}
export async function readProject(slug: string): Promise<ProjectReadResult> {
    const u = new URL("/api/projects/read", API_BASE_URL);
    u.searchParams.set("slug", slug);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ProjectReadResult;
}
export async function updateProjectSources(slug: string, dataSources: ProjectDataSources): Promise<ProjectUpdateSourcesResult> {
    return await postJson<ProjectUpdateSourcesResult>("/api/projects/update_sources", { slug, data_sources: dataSources });
}
export async function buildProjectCatalog(slug: string): Promise<ProjectBuildCatalogResult> {
    return await postJson<ProjectBuildCatalogResult>("/api/projects/build_catalog", { slug });
}
export async function readProjectCatalog(slug: string): Promise<ProjectCatalogResult> {
    const u = new URL("/api/projects/catalog", API_BASE_URL);
    u.searchParams.set("slug", slug);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as ProjectCatalogResult;
}
export async function deleteProject(slug: string): Promise<ProjectDeleteResult> {
    return await postJson<ProjectDeleteResult>("/api/projects/delete", { slug });
}
export async function listFsRoots(slug: string): Promise<FsRootsResult> {
    const u = new URL("/api/fs/roots", API_BASE_URL);
    u.searchParams.set("slug", slug);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as FsRootsResult;
}
export async function listFs(slug: string, path: string): Promise<FsListResult> {
    const u = new URL("/api/fs/list", API_BASE_URL);
    u.searchParams.set("slug", slug);
    u.searchParams.set("path", path);
    const res = await fetch(u.toString());
    if (!res.ok)
        throw new Error(await res.text());
    return (await res.json()) as FsListResult;
}
export async function deleteRun(runDir: string, outputRoot: string): Promise<RunDeleteResult> {
    return await postJson<RunDeleteResult>("/api/run/delete", { run_dir: runDir, output_root: outputRoot });
}
