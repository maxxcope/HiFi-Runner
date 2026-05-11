import React, { useEffect, useMemo, useRef, useState } from "react";
import type { Project, ProjectCatalog, RunConfig, Sample } from "../../domain/types";
import type { ActiveRunStatusResult, ReadRunSummaryResult, SystemVitalsResult } from "../../domain/api";
import { deleteRun, exportYaml, freezeRun, getRunArtifactUrl, getSystemVitals, launchRunFromDir, readActiveRunStatus, readRunContainerStats, readRunLogs, readRunManifest, readRunPlotsIndex, readRunState, readRunSummary, readRunYaml, readTaskGraph, validateConfig, } from "../../domain/api";
import { FileBrowserModal } from "../components/FileBrowserModal";
import { Hint } from "../components/Hint";
import { ModuleArtifactFiles } from "../components/ModuleArtifactFiles";
import { RunResultPage } from "../pages/RunResultPage";
import { useProjectHeaderActions, useProjectHeaderOverride } from "../components/ProjectShell";
type Step = "run" | "inputs" | "cohort" | "modules" | "review";
type RunStatus = "idle" | "running" | "done" | "error";
type ModuleKey = "align" | "qc" | "snv" | "sv" | "cnv" | "tr" | "phasing" | "methylation" | "mtdna" | "compare";
const ANALYSIS_MODULES: ModuleKey[] = ["snv", "sv", "cnv", "tr", "methylation", "mtdna"];
const COMPARE_SOURCE_MODULES: ModuleKey[] = ["snv", "sv", "tr", "methylation", "mtdna"];
const MODULE_DISPLAY_ORDER: ModuleKey[] = [
    "align",
    "qc",
    "snv",
    "sv",
    "cnv",
    "tr",
    "phasing",
    "methylation",
    "mtdna",
    "compare",
];
const ACTIVE_RUN_POINTER_KEY = "hifirunner:active_run_pointer";
const OPEN_PROGRESS_ON_NAV_KEY = "hifirunner:open_progress_on_next_run_page";
const MISSING_RUN_404_CONSECUTIVE_LIMIT = 5;
type ActiveRunPointer = {
    run_id: string;
    run_dir: string;
    saved_at_utc: string;
};
type SharedActiveRun = {
    run_id: string;
    run_dir: string;
    overall_state: string | null;
};
type ModuleProgress = {
    key: ModuleKey;
    label: string;
    status: "pending" | "running" | "done" | "skipped" | "error";
    pct: number;
};
function normalizeModuleKey(raw: unknown): ModuleKey | null {
    const key = String(raw ?? "").trim().toLowerCase();
    if (!key || key === "stage_inputs")
        return null;
    if (key === "align" || key === "alignment")
        return "align";
    if (key === "qc")
        return "qc";
    if (key === "snv")
        return "snv";
    if (key === "sv")
        return "sv";
    if (key === "cnv")
        return "cnv";
    if (key === "tr" || key === "trgt" || key === "tandem_repeats")
        return "tr";
    if (key === "phasing")
        return "phasing";
    if (key === "methylation")
        return "methylation";
    if (key === "mtdna" || key === "mtdna_extract")
        return "mtdna";
    if (key === "compare" || key === "comparison")
        return "compare";
    return null;
}
function orderModuleKeys(keys: Iterable<ModuleKey>): ModuleKey[] {
    const keySet = new Set<ModuleKey>(keys);
    return MODULE_DISPLAY_ORDER.filter((k) => keySet.has(k));
}
function sameModuleKeys(a: ModuleKey[], b: ModuleKey[]): boolean {
    if (a.length !== b.length)
        return false;
    for (let i = 0; i < a.length; i++) {
        if (a[i] !== b[i])
            return false;
    }
    return true;
}
function deriveEnabledModuleKeysFromManifest(manifest: any): ModuleKey[] {
    const modules = manifest?.modules ?? {};
    const out: ModuleKey[] = [];
    for (const [rawKey, value] of Object.entries(modules)) {
        if (!value || typeof value !== "object" || !(value as any).enabled)
            continue;
        const normalized = normalizeModuleKey(rawKey);
        if (normalized)
            out.push(normalized);
    }
    return orderModuleKeys(out);
}
function deriveFallbackModuleKeysFromRunState(runState: any): ModuleKey[] {
    const tasks = runState?.tasks;
    if (!tasks || typeof tasks !== "object")
        return [];
    const out: ModuleKey[] = [];
    for (const [taskId, task] of Object.entries(tasks as Record<string, any>)) {
        const byModuleName = normalizeModuleKey((task as any)?.module_name);
        if (byModuleName)
            out.push(byModuleName);
        const byTaskPrefix = normalizeModuleKey(String(taskId).split("__")[0] ?? "");
        if (byTaskPrefix)
            out.push(byTaskPrefix);
    }
    return orderModuleKeys(out);
}
function readActiveRunPointer(): ActiveRunPointer | null {
    try {
        const raw = localStorage.getItem(ACTIVE_RUN_POINTER_KEY);
        if (!raw)
            return null;
        const parsed = JSON.parse(raw) as Partial<ActiveRunPointer>;
        if (!parsed || !parsed.run_dir || !parsed.run_id)
            return null;
        return {
            run_dir: String(parsed.run_dir),
            run_id: String(parsed.run_id),
            saved_at_utc: String(parsed.saved_at_utc ?? new Date().toISOString()),
        };
    }
    catch {
        return null;
    }
}
function writeActiveRunPointer(runInfo: {
    run_id: string;
    run_dir: string;
}) {
    try {
        const payload: ActiveRunPointer = {
            run_dir: runInfo.run_dir,
            run_id: runInfo.run_id,
            saved_at_utc: new Date().toISOString(),
        };
        localStorage.setItem(ACTIVE_RUN_POINTER_KEY, JSON.stringify(payload));
    }
    catch {
    }
}
function clearActiveRunPointer() {
    try {
        localStorage.removeItem(ACTIVE_RUN_POINTER_KEY);
    }
    catch {
    }
}
function consumeOpenProgressOnNextRunPageFlag(): boolean {
    try {
        const raw = localStorage.getItem(OPEN_PROGRESS_ON_NAV_KEY);
        if (!raw)
            return false;
        localStorage.removeItem(OPEN_PROGRESS_ON_NAV_KEY);
        return true;
    }
    catch {
        return false;
    }
}
function toSharedActiveRun(status: ActiveRunStatusResult | null | undefined): SharedActiveRun | null {
    if (!status?.active)
        return null;
    const runId = String(status.run_id ?? "").trim();
    const runDir = String(status.run_dir ?? "").trim();
    if (!runId || !runDir)
        return null;
    const overall = String(status.overall_state ?? "").trim() || null;
    return {
        run_id: runId,
        run_dir: runDir,
        overall_state: overall,
    };
}
function toSharedActiveRunFromConflict(detail: any): SharedActiveRun | null {
    const runId = String(detail?.run_id ?? "").trim();
    const runDir = String(detail?.run_dir ?? "").trim();
    if (!runId || !runDir)
        return null;
    const overall = String(detail?.overall_state ?? "").trim() || null;
    return {
        run_id: runId,
        run_dir: runDir,
        overall_state: overall,
    };
}
function formatTimeRemaining(seconds: number | null | undefined): string | null {
    if (seconds == null || seconds <= 0 || !Number.isFinite(seconds))
        return null;
    const sec = Math.round(seconds);
    if (sec < 60)
        return `~${sec} sec left`;
    if (sec < 3600)
        return `~${Math.round(sec / 60)} min left`;
    const h = Math.floor(sec / 3600);
    const m = Math.round((sec % 3600) / 60);
    return m > 0 ? `~${h} h ${m} min left` : `~${h} h left`;
}
function hash32(s: string): number {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) {
        h ^= s.charCodeAt(i);
        h = Math.imul(h, 16777619);
    }
    return h >>> 0;
}
function rng01(seed: number): number {
    const x = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return x / 4294967296;
}
function range(seed: number, lo: number, hi: number): number {
    return lo + (hi - lo) * rng01(seed);
}
function hasInvalidIdChars(s: string): boolean {
    if (!s.length)
        return false;
    return !/^[a-zA-Z0-9][a-zA-Z0-9_-]*$/.test(s);
}
function pedigreeAmbiguityErrors(cfg: RunConfig): string[] {
    const compareCfg = (cfg.modules?.compare as any) ?? {};
    const compareEnabled = Boolean(compareCfg.enabled);
    const pedigreeClassify = Boolean(compareCfg.pedigree_classify);
    if (!compareEnabled || !pedigreeClassify)
        return [];
    const samples = cfg.inputs.samples ?? [];
    const rels = cfg.cohort.pedigree.relationships ?? [];
    if (!rels.length)
        return [];
    const countsByMouseTissue = new Map<string, number>();
    const tissuesByMouse = new Map<string, Set<string>>();
    for (const s of samples) {
        const mouseId = String(s.mouse_id ?? "").trim();
        const tissue = String(s.tissue ?? "").trim();
        if (!mouseId || !tissue)
            continue;
        const key = `${mouseId}\u0000${tissue}`;
        countsByMouseTissue.set(key, (countsByMouseTissue.get(key) ?? 0) + 1);
        if (!tissuesByMouse.has(mouseId))
            tissuesByMouse.set(mouseId, new Set<string>());
        tissuesByMouse.get(mouseId)!.add(tissue);
    }
    const out: string[] = [];
    const seen = new Set<string>();
    for (const rel of rels) {
        const child = String(rel.child ?? "").trim();
        const mother = String(rel.mother ?? "").trim();
        const father = String(rel.father ?? "").trim();
        if (!child || !mother || !father)
            continue;
        const childTissues = tissuesByMouse.get(child) ?? new Set<string>();
        const motherTissues = tissuesByMouse.get(mother) ?? new Set<string>();
        const fatherTissues = tissuesByMouse.get(father) ?? new Set<string>();
        for (const tissue of childTissues) {
            if (!motherTissues.has(tissue) || !fatherTissues.has(tissue))
                continue;
            const roleEntries: Array<{
                role: string;
                mouseId: string;
            }> = [
                { role: "child", mouseId: child },
                { role: "mother", mouseId: mother },
                { role: "father", mouseId: father },
            ];
            for (const { role, mouseId } of roleEntries) {
                const key = `${mouseId}\u0000${tissue}`;
                const count = countsByMouseTissue.get(key) ?? 0;
                if (count <= 1)
                    continue;
                const dedupeKey = `${role}|${mouseId}|${tissue}|${count}`;
                if (seen.has(dedupeKey))
                    continue;
                seen.add(dedupeKey);
                out.push(`Pedigree comparison cannot be run for tissue '${tissue}' because ${role} mouse '${mouseId}' has ${count} samples for that tissue. Pedigree requires exactly one sample per role per tissue. Remove one duplicate or use a different tissue.`);
            }
        }
    }
    return out;
}
function clamp(n: number, lo: number, hi: number) {
    return Math.max(lo, Math.min(hi, n));
}
function fmtPct(x: number): string {
    return `${Math.round(x * 100)}%`;
}
type SampleMetrics = {
    align?: {
        mapped_pct: number;
        mean_depth: number;
    };
    qc?: {
        mean_cov: number;
        pct_20x: number;
        reads_m: number;
        pct_q20: number;
        dup_pct: number;
        mean_read_kb: number;
    };
    snv?: {
        snvs: number;
        indels: number;
        ts_tv: number;
        het: number;
        hom: number;
        gq50: number;
    };
    sv?: {
        del: number;
        ins: number;
        inv: number;
        dup: number;
        bnd: number;
    };
    cnv?: {
        segments: number;
        gains: number;
        losses: number;
        mb_affected: number;
    };
    tr?: {
        loci: number | null;
        expansions: number | null;
        contractions: number | null;
        trParseError?: string;
    };
    phasing?: {
        phased_pct: number;
        n_blocks: number;
        switch_err_pct?: number | null;
        n50?: number;
    };
    methylation?: {
        cpg_methylation_pct: number | null;
        cpg_sites_m: number | null;
    };
    mtdna?: {
        het_variants: number | null;
        max_het_pct: number | null;
        mean_depth: number | null;
        warning?: string;
    };
};
function mockSampleMetrics(runKey: string, s: Sample): SampleMetrics {
    const base = `${runKey}:${s.sample_id || s.bam_path || "sample"}`;
    const a = hash32(`${base}:align`);
    const q = hash32(`${base}:qc`);
    const n = hash32(`${base}:snv`);
    const v = hash32(`${base}:sv`);
    const c = hash32(`${base}:cnv`);
    const t = hash32(`${base}:tr`);
    const m = hash32(`${base}:methylation`);
    const mt = hash32(`${base}:mtdna`);
    return {
        align: { mapped_pct: clamp(range(a, 0.94, 0.995), 0, 1), mean_depth: Math.round(range(a + 1, 18, 45)) },
        qc: {
            mean_cov: Math.round(range(q, 18, 45)),
            pct_20x: clamp(range(q + 1, 0.65, 0.98), 0, 1),
            reads_m: Math.round(range(q + 2, 10, 28)),
            pct_q20: clamp(range(q + 3, 0.75, 0.98), 0, 1),
            dup_pct: clamp(range(q + 4, 0.02, 0.18), 0, 1),
            mean_read_kb: Math.round(range(q + 5, 12, 22) * 10) / 10,
        },
        snv: {
            snvs: Math.round(range(n, 65000, 135000)),
            indels: Math.round(range(n + 1, 9000, 25000)),
            ts_tv: Math.round(range(n + 2, 1.9, 2.35) * 100) / 100,
            het: Math.round(range(n + 3, 42000, 98000)),
            hom: Math.round(range(n + 4, 15000, 38000)),
            gq50: Math.round(range(n + 5, 45, 78)),
        },
        sv: {
            del: Math.round(range(v, 3500, 7200)),
            ins: Math.round(range(v + 1, 2800, 6400)),
            inv: Math.round(range(v + 2, 120, 520)),
            dup: Math.round(range(v + 3, 90, 420)),
            bnd: Math.round(range(v + 4, 40, 260)),
        },
        cnv: {
            segments: Math.round(range(c, 8, 32)),
            gains: Math.round(range(c + 1, 2, 18)),
            losses: Math.round(range(c + 2, 2, 18)),
            mb_affected: Math.round(range(c + 3, 18, 120)),
        },
        tr: { loci: Math.round(range(t, 800, 3200)), expansions: Math.round(range(t + 1, 15, 120)), contractions: Math.round(range(t + 2, 10, 95)) },
        methylation: { cpg_methylation_pct: Math.round(range(m, 58, 78)), cpg_sites_m: Math.round(range(m + 1, 16, 30)) },
        mtdna: { het_variants: Math.round(range(mt, 2, 18)), max_het_pct: Math.round(range(mt + 1, 2, 32)), mean_depth: Math.round(range(mt + 2, 400, 3800)) },
    };
}
const ZERO_SAMPLE_METRICS: SampleMetrics = {
    align: { mapped_pct: 0, mean_depth: 0 },
    qc: { mean_cov: 0, pct_20x: 0, reads_m: 0, pct_q20: 0, dup_pct: 0, mean_read_kb: 0 },
    snv: { snvs: 0, indels: 0, ts_tv: 0, het: 0, hom: 0, gq50: 0 },
    sv: { del: 0, ins: 0, inv: 0, dup: 0, bnd: 0 },
    cnv: { segments: 0, gains: 0, losses: 0, mb_affected: 0 },
    tr: { loci: 0, expansions: 0, contractions: 0 },
    methylation: { cpg_methylation_pct: null, cpg_sites_m: null },
    mtdna: { het_variants: 0, max_het_pct: 0, mean_depth: 0 },
    phasing: { phased_pct: 0, n_blocks: 0, switch_err_pct: null },
};
type RunSummarySampleMetrics = {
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
        loci?: number | null;
        expansions?: number | null;
        contractions?: number | null;
        status?: string;
        message?: string;
        expansion_contraction_status?: string;
    };
    phasing?: {
        phased_pct?: number;
        n_blocks?: number;
        n50?: number;
        switch_err_pct?: number | null;
    };
    methylation?: {
        cpg_methylation_pct?: number | null;
        cpg_sites_m?: number | null;
    };
    mtdna?: {
        het_variants?: number | null;
        max_het_pct?: number | null;
        mean_depth?: number | null;
        status?: string;
        warning?: string;
    };
};
type RunSummary = ReadRunSummaryResult["summary"];
function buildSampleMetricsForResults(runSummary: RunSummary | null, runState: {
    tasks?: Record<string, {
        state?: string;
        error?: string;
        failure_reason?: string;
    }>;
} | null, sampleId: string | undefined): {
    met: SampleMetrics;
    moduleFailReasons: Record<string, string>;
    moduleSoftWarnings: Record<string, string>;
} {
    const sampleMetrics = (runSummary?.sample_metrics ?? {}) as Record<string, RunSummarySampleMetrics>;
    const sampleMetricKeys = Object.keys(sampleMetrics);
    const resolvedSampleId = sampleId && sampleMetrics[sampleId] ? sampleId : (sampleMetricKeys[0] ?? "");
    const sm = resolvedSampleId ? (sampleMetrics[resolvedSampleId] as RunSummarySampleMetrics | undefined) : undefined;
    const tasks = runState?.tasks ?? {};
    const moduleFailReasons: Record<string, string> = {};
    const moduleSoftWarnings: Record<string, string> = {};
    for (const [taskId, task] of Object.entries(tasks)) {
        if (task.state !== "SOFT_FAIL" && task.state !== "ERROR")
            continue;
        const msg = task.failure_reason || task.error;
        if (!msg)
            continue;
        const parts = taskId.split("__");
        const scope = parts.length >= 2 ? parts.slice(1).join("__") : "";
        if (scope !== (resolvedSampleId ?? ""))
            continue;
        let moduleKey = parts[0];
        if (!moduleKey)
            continue;
        if (moduleKey === "mtdna_extract")
            moduleKey = "mtdna";
        if (task.state === "SOFT_FAIL")
            moduleSoftWarnings[moduleKey] = msg;
        else if (task.state === "ERROR")
            moduleFailReasons[moduleKey] = msg;
    }
    const met: SampleMetrics = {
        ...ZERO_SAMPLE_METRICS,
        align: sm?.align
            ? { mapped_pct: sm.align.mapped_pct ?? 0, mean_depth: sm.align.mean_depth ?? 0 }
            : ZERO_SAMPLE_METRICS.align,
        qc: sm?.qc
            ? {
                mean_cov: sm.qc.mean_cov ?? 0,
                pct_20x: sm.qc.pct_20x ?? 0,
                reads_m: sm.qc.reads_m ?? 0,
                pct_q20: sm.qc.pct_q20 ?? 0,
                dup_pct: sm.qc.dup_pct ?? 0,
                mean_read_kb: sm.qc.mean_read_kb ?? 0,
            }
            : ZERO_SAMPLE_METRICS.qc,
        snv: sm?.snv
            ? {
                snvs: sm.snv.snvs ?? 0,
                indels: sm.snv.indels ?? 0,
                ts_tv: sm.snv.ts_tv ?? 0,
                het: sm.snv.het ?? 0,
                hom: sm.snv.hom ?? 0,
                gq50: sm.snv.gq50 ?? 0,
            }
            : ZERO_SAMPLE_METRICS.snv,
        sv: sm?.sv
            ? {
                del: sm.sv.del ?? 0,
                ins: sm.sv.ins ?? 0,
                inv: sm.sv.inv ?? 0,
                dup: sm.sv.dup ?? 0,
                bnd: sm.sv.bnd ?? 0,
            }
            : ZERO_SAMPLE_METRICS.sv,
        cnv: runSummary
            ? sm?.cnv
                ? {
                    segments: sm.cnv.segments ?? 0,
                    gains: sm.cnv.gains ?? 0,
                    losses: sm.cnv.losses ?? 0,
                    mb_affected: sm.cnv.mb_affected ?? 0,
                }
                : undefined
            : undefined,
        tr: sm?.tr
            ? (sm.tr as {
                status?: string;
                message?: string;
            }).status === "parse_error"
                ? {
                    loci: null,
                    expansions: null,
                    contractions: null,
                    trParseError: (sm.tr as {
                        message?: string;
                    }).message ?? "Parse error",
                }
                : {
                    loci: sm.tr.loci ?? 0,
                    expansions: sm.tr.expansions ?? null,
                    contractions: sm.tr.contractions ?? null,
                }
            : ZERO_SAMPLE_METRICS.tr,
        phasing: sm?.phasing
            ? {
                phased_pct: sm.phasing.phased_pct ?? 0,
                n_blocks: sm.phasing.n_blocks ?? 0,
                switch_err_pct: sm.phasing.switch_err_pct ?? null,
                n50: sm.phasing.n50,
            }
            : { phased_pct: 0, n_blocks: 0, switch_err_pct: null },
        methylation: runSummary
            ? sm?.methylation
                ? { cpg_methylation_pct: sm.methylation.cpg_methylation_pct ?? null, cpg_sites_m: sm.methylation.cpg_sites_m ?? null }
                : { cpg_methylation_pct: null, cpg_sites_m: null }
            : undefined,
        mtdna: runSummary
            ? sm?.mtdna
                ? {
                    het_variants: sm.mtdna.het_variants ?? null,
                    max_het_pct: sm.mtdna.max_het_pct ?? null,
                    mean_depth: sm.mtdna.mean_depth ?? null,
                    warning: sm.mtdna.warning,
                }
                : { het_variants: null, max_het_pct: null, mean_depth: null }
            : undefined,
    };
    return { met, moduleFailReasons, moduleSoftWarnings };
}
export function CreateRunPane(props: {
    cfg: RunConfig;
    onChange: (cfg: RunConfig) => void;
    project?: Project;
    catalog?: ProjectCatalog;
}) {
    const { cfg, onChange, project, catalog } = props;
    const stepOrder: Step[] = ["run", "inputs", "cohort", "modules", "review"];
    const [stepIdx, setStepIdx] = useState<number>(0);
    const step = stepOrder[stepIdx]!;
    const [yaml, setYaml] = useState<string>("");
    const [validate, setValidate] = useState<{
        ok: boolean;
        errors: string[];
    } | null>(null);
    const [busy, setBusy] = useState<string | null>(null);
    const [errText, setErrText] = useState<string | null>(null);
    const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
    const [compareNotice, setCompareNotice] = useState<string | null>(null);
    const [runStatus, setRunStatus] = useState<RunStatus>("idle");
    const [runInfo, setRunInfo] = useState<{
        run_id: string;
        run_dir: string;
    } | null>(null);
    const [sharedActiveRun, setSharedActiveRun] = useState<SharedActiveRun | null>(null);
    const [activeRunModuleKeys, setActiveRunModuleKeys] = useState<ModuleKey[]>([]);
    const [moduleProgress, setModuleProgress] = useState<ModuleProgress[]>([]);
    const [runState, setRunState] = useState<any | null>(null);
    const [runModalOpen, setRunModalOpen] = useState<boolean>(false);
    const [resultsViewOpen, setResultsViewOpen] = useState<boolean>(false);
    const [killConfirmOpen, setKillConfirmOpen] = useState<boolean>(false);
    const [killBusy, setKillBusy] = useState<boolean>(false);
    const [lastErrorAt, setLastErrorAt] = useState<string | null>(null);
    const [lastErrorDetails, setLastErrorDetails] = useState<{
        status?: number;
        url?: string;
        detail?: any;
    } | null>(null);
    const [eventLog, setEventLog] = useState<Array<{
        ts: string;
        event: string;
        details?: any;
    }>>([]);
    const [logSources, setLogSources] = useState<Array<{
        label: string;
        rel: string;
    }>>([]);
    const [selectedLog, setSelectedLog] = useState<{
        label: string;
        rel: string;
    } | null>(null);
    const [logTail, setLogTail] = useState<string>("");
    const [mergedTail, setMergedTail] = useState<string>("");
    const [logLastUpdated, setLogLastUpdated] = useState<string | null>(null);
    const [backendLastError, setBackendLastError] = useState<{
        stage: string;
        message: string;
    } | null>(null);
    const [logView, setLogView] = useState<"merged" | "file">("merged");
    const [logHasNew, setLogHasNew] = useState<boolean>(false);
    const [containerStats, setContainerStats] = useState<{
        id: string;
        name: string;
        cpu_percent: string;
        mem_usage: string;
        uptime: string;
    }[]>([]);
    const [systemVitals, setSystemVitals] = useState<SystemVitalsResult | null>(null);
    const [yamlModalOpen, setYamlModalOpen] = useState<boolean>(false);
    const [yamlModalText, setYamlModalText] = useState<string>("");
    const [artifactModalOpen, setArtifactModalOpen] = useState<boolean>(false);
    const [artifactModalTitle, setArtifactModalTitle] = useState<string>("");
    const [artifactModalText, setArtifactModalText] = useState<string>("");
    const [runSummary, setRunSummary] = useState<RunSummary | null>(null);
    const [plotsRefreshKey] = useState(0);
    const [modulePlotsView, setModulePlotsView] = useState<{
        sampleId: string;
        moduleKey: string;
        moduleLabel: string;
    } | null>(null);
    const [catalogSelection, setCatalogSelection] = useState<string[]>([]);
    const [browseTarget, setBrowseTarget] = useState<"reference_fasta" | "aligned_root" | "hifiraw_root" | "tr_catalog" | "mtdna_reference" | null>(null);
    const [sampleBrowse, setSampleBrowse] = useState<{
        index: number;
        kind: "bam" | "bai";
    } | null>(null);
    const [showStepErrors, setShowStepErrors] = useState<{
        inputs: boolean;
        cohort: boolean;
    }>({ inputs: false, cohort: false });
    const lastOverallRef = useRef<string>("");
    const missingRun404CountRef = useRef<number>(0);
    const logTailRef = useRef<HTMLDivElement | null>(null);
    const logStickRef = useRef<boolean>(true);
    const logLengthRef = useRef<number>(0);
    const compareNoticeTimer = useRef<number | null>(null);
    const pendingFreezeRef = useRef<Promise<{
        run_id: string;
        run_dir: string;
    }> | null>(null);
    const cancelRequestedRef = useRef<boolean>(false);
    const activeModuleSourceRef = useRef<"none" | "state" | "manifest">("none");
    const projectSources = project?.data_sources ?? {};
    const isRawEntry = cfg.inputs.entry_mode === "raw_hifi";
    const isAlignedEntry = cfg.inputs.entry_mode === "aligned_bam";
    const sampleBaseDir = isAlignedEntry ? (cfg.inputs.aligned_root || "").trim() : (cfg.inputs.hifiraw_root || "").trim();
    const availableEntryModes = useMemo(() => {
        const modes: Array<"aligned_bam" | "raw_hifi"> = [];
        if ((projectSources.aligned_root || "").trim())
            modes.push("aligned_bam");
        if ((projectSources.raw_hifi_root || "").trim())
            modes.push("raw_hifi");
        return project ? (modes.length ? modes : ["aligned_bam", "raw_hifi"]) : ["aligned_bam", "raw_hifi"];
    }, [project, projectSources.aligned_root, projectSources.raw_hifi_root]);
    const alignedCatalogItems = useMemo(() => {
        const items = catalog?.items ?? [];
        return items.filter((i) => i.kind === "aligned_bam") as Array<{
            kind: "aligned_bam";
            sample_id: string;
            bam_path: string;
            bai_path?: string | null;
        }>;
    }, [catalog]);
    useEffect(() => {
        setCatalogSelection([]);
    }, [project?.slug]);
    const stepTitle = useMemo(() => {
        switch (step) {
            case "run":
                return "Run";
            case "inputs":
                return "Inputs";
            case "cohort":
                return "Cohort & pedigree";
            case "modules":
                return "Modules";
            case "review":
                return "Run & results";
        }
    }, [step]);
    async function refreshYaml() {
        try {
            const y = await exportYaml(cfg);
            setYaml(y.yaml);
        }
        catch (e) {
            setYaml("");
            setErrText(String(e));
        }
    }
    useEffect(() => {
        if (showAdvanced)
            void refreshYaml();
    }, [cfg, showAdvanced]);
    async function refreshValidation() {
        try {
            const res = await validateConfig(cfg);
            setValidate(res);
        }
        catch (e) {
            setValidate(null);
            setErrText(String(e));
        }
    }
    useEffect(() => {
        if (step !== "review")
            return;
        setErrText(null);
        void refreshValidation();
    }, [step, cfg]);
    useEffect(() => {
        if (!resultsViewOpen)
            setModulePlotsView(null);
    }, [resultsViewOpen]);
    const setHeaderOverride = useProjectHeaderOverride()?.setHeaderOverride;
    useEffect(() => {
        if (!setHeaderOverride)
            return;
        if (modulePlotsView) {
            setHeaderOverride({
                backLabel: "Back to results",
                onBack: () => {
                    setModulePlotsView(null);
                    setHeaderOverride(null);
                },
                title: modulePlotsView.moduleLabel,
            });
        }
        else {
            setHeaderOverride(null);
        }
        return () => {
            setHeaderOverride(null);
        };
    }, [modulePlotsView, setHeaderOverride]);
    const draftEnabledModuleKeys = useMemo(() => {
        return MODULE_DISPLAY_ORDER.filter((k) => Boolean((cfg.modules?.[k] as any)?.enabled));
    }, [cfg]);
    function applyActiveModuleKeys(nextKeys: ModuleKey[], source: "state" | "manifest") {
        const orderedNext = orderModuleKeys(nextKeys);
        if (orderedNext.length === 0)
            return;
        setActiveRunModuleKeys((prev) => {
            const orderedPrev = orderModuleKeys(prev);
            const currentSource = activeModuleSourceRef.current;
            if (source === "manifest") {
                activeModuleSourceRef.current = "manifest";
                return sameModuleKeys(orderedPrev, orderedNext) ? prev : orderedNext;
            }
            if (currentSource === "manifest")
                return prev;
            activeModuleSourceRef.current = "state";
            const merged = orderedPrev.length === 0 ? orderedNext : orderModuleKeys([...orderedPrev, ...orderedNext]);
            return sameModuleKeys(orderedPrev, merged) ? prev : merged;
        });
    }
    const isLaunchedRunMonitoring = runStatus === "running" && !!runInfo?.run_dir && !busy;
    const progressModuleKeys = useMemo(() => {
        if (isLaunchedRunMonitoring)
            return activeRunModuleKeys;
        return draftEnabledModuleKeys;
    }, [isLaunchedRunMonitoring, activeRunModuleKeys, draftEnabledModuleKeys]);
    const moduleLabels: Record<ModuleKey, string> = useMemo(() => ({
        align: "Alignment",
        qc: "QC",
        snv: "SNV/Indel calling",
        sv: "SV calling",
        cnv: "CNV calling",
        tr: "Tandem repeats",
        phasing: "Phasing",
        methylation: "Methylation",
        mtdna: "mtDNA",
        compare: "Comparison/interpretation",
    }), []);
    const moduleMeta: Record<ModuleKey, {
        desc: string;
        scope: "sample" | "cohort";
    }> = useMemo(() => ({
        align: { scope: "sample", desc: "Align raw HiFi reads to the reference (only for entry_mode=raw_hifi)." },
        qc: { scope: "sample", desc: "Basic coverage/stats QC on each sample." },
        snv: { scope: "sample", desc: "Call SNVs/indels (DeepVariant)." },
        sv: { scope: "sample", desc: "Call structural variants (pbsv)." },
        cnv: { scope: "sample", desc: "Call copy-number variants." },
        tr: { scope: "sample", desc: "Call tandem repeats." },
        phasing: { scope: "sample", desc: "Phase variants / haplotag reads." },
        methylation: { scope: "sample", desc: "Methylation calling." },
        mtdna: { scope: "sample", desc: "Mitochondrial analysis." },
        compare: { scope: "cohort", desc: "Cross-tissue and pedigree-aware comparison/interpretation." },
    }), []);
    function buildModuleProgress(moduleKeys: ModuleKey[]): ModuleProgress[] {
        return moduleKeys.map((k) => ({
            key: k,
            label: moduleLabels[k],
            status: "pending",
            pct: 0,
        }));
    }
    const isInitializing = runStatus === "running" && (!!busy || !runInfo?.run_dir);
    function deriveModuleProgressFromRunState(state: any | null, moduleKeys: ModuleKey[]): ModuleProgress[] {
        const tasks = state?.tasks ? Object.values(state.tasks) : [];
        const byModule = new Map<ModuleKey, any[]>();
        for (const t of tasks) {
            const keyAny = (t as any)?.module_name as string | undefined;
            if (!keyAny || keyAny === "stage_inputs")
                continue;
            const key = keyAny as ModuleKey;
            if (!byModule.has(key))
                byModule.set(key, []);
            byModule.get(key)!.push(t);
        }
        return moduleKeys.map((k) => {
            const list = byModule.get(k) ?? [];
            if (!list.length) {
                return { key: k, label: moduleLabels[k], status: "pending", pct: 0 };
            }
            const total = list.length;
            const done = list.filter((t) => t.state === "DONE" || t.state === "SKIPPED" || t.state === "SKIPPED_CACHED")
                .length;
            const softFailed = list.filter((t) => t.state === "SOFT_FAIL").length;
            const running = list.some((t) => t.state === "RUNNING");
            const errored = list.some((t) => t.state === "ERROR" || t.state === "BLOCKED");
            const finished = done + softFailed;
            const pct = total ? Math.round(list.reduce((acc, t) => acc + (t.progress_pct || 0), 0) / total) : 0;
            const status = errored ? "error" : running ? "running" : finished === total ? (softFailed > 0 ? "skipped" : "done") : "pending";
            return { key: k, label: moduleLabels[k], status, pct };
        });
    }
    const launchBlockedByActiveRun = Boolean(sharedActiveRun?.run_dir);
    function attachToSharedActiveRun(active: SharedActiveRun, message?: string) {
        setSharedActiveRun(active);
        setRunInfo({ run_id: active.run_id, run_dir: active.run_dir });
        setRunStatus("running");
        setBusy(null);
        missingRun404CountRef.current = 0;
        setRunModalOpen(false);
        if (message) {
            setErrText(message);
        }
        writeActiveRunPointer({ run_id: active.run_id, run_dir: active.run_dir });
        pushEvent("shared_active_run_attached", {
            run_id: active.run_id,
            run_dir: active.run_dir,
            overall_state: active.overall_state,
        });
    }
    async function onStartRun() {
        if (sharedActiveRun) {
            attachToSharedActiveRun(sharedActiveRun, `Another run is already active (${sharedActiveRun.run_id}). Attached to the shared active run.`);
            return;
        }
        if (startRunBlockedByPedigreeLayout) {
            setRunStatus("error");
            setErrText(pedigreeLayoutErrors.join("\n"));
            return;
        }
        setErrText(null);
        setLastErrorAt(null);
        setLastErrorDetails(null);
        setBusy("Freezing…");
        setRunStatus("running");
        missingRun404CountRef.current = 0;
        setModuleProgress(buildModuleProgress(draftEnabledModuleKeys));
        setRunInfo(null);
        setRunModalOpen(true);
        setResultsViewOpen(false);
        cancelRequestedRef.current = false;
        pushEvent("freeze_started", { action: "freeze", url: "/api/run/freeze" });
        let frozen: {
            run_id: string;
            run_dir: string;
        } | null = null;
        try {
            const cleanCfg = structuredClone(cfg);
            for (const key of Object.keys(cleanCfg.modules)) {
                if (!cleanCfg.modules[key].enabled) {
                    delete cleanCfg.modules[key];
                }
            }
            const launchedModuleKeys = orderModuleKeys(Object.keys(cleanCfg.modules)
                .map((k) => normalizeModuleKey(k))
                .filter((k): k is ModuleKey => Boolean(k)));
            setActiveRunModuleKeys(launchedModuleKeys);
            activeModuleSourceRef.current = launchedModuleKeys.length > 0 ? "state" : "none";
            const freezePromise = freezeRun(cleanCfg);
            pendingFreezeRef.current = freezePromise;
            frozen = await freezePromise;
            pendingFreezeRef.current = null;
            setRunInfo(frozen);
            writeActiveRunPointer(frozen);
        }
        catch (e) {
            pendingFreezeRef.current = null;
            const errAny = e as any;
            if (errAny?.status === 409) {
                const active = toSharedActiveRunFromConflict(errAny?.bodyJson?.active_run);
                if (active) {
                    attachToSharedActiveRun(active, `Run start is blocked: ${active.run_id} is already active.`);
                    return;
                }
            }
            setBusy(null);
            setRunStatus("error");
            const errTs = new Date().toISOString();
            setLastErrorAt(errTs);
            setLastErrorDetails({ status: errAny?.status, url: errAny?.url, detail: errAny?.bodyJson ?? errAny?.bodyText });
            const msg = `Freeze failed: ${String(e)}`;
            if (msg.includes("Failed to fetch") || msg.includes("ECONNREFUSED") || msg.includes("NetworkError")) {
                setErrText("Backend not reachable. Start the Python backend first:\n\n" +
                    'cd "/Users/maxcope/Desktop/University/CS4490/Pipeline Code"\n' +
                    "python3 -m venv .venv\n" +
                    "source .venv/bin/activate\n" +
                    "pip install -r backend/requirements.txt\n" +
                    "uvicorn backend.app.main:app --host 127.0.0.1 --port 8787 --reload\n");
            }
            else {
                setErrText(msg);
            }
            pushEvent("freeze_failed", { status: errAny?.status, url: errAny?.url, detail: errAny?.bodyJson ?? errAny?.bodyText });
            return;
        }
        try {
            if (cancelRequestedRef.current) {
                setBusy(null);
                setRunStatus("idle");
                setRunInfo(null);
                return;
            }
            setBusy("Launching…");
            pushEvent("launch_started", { action: "launch", url: "/api/run/launch" });
            const launched = await launchRunFromDir(frozen.run_dir, cfg);
            setRunInfo(launched);
            writeActiveRunPointer(launched);
            setBusy(null);
            pushEvent("launch_succeeded", { run_id: launched.run_id });
        }
        catch (e) {
            const errAny = e as any;
            if (errAny?.status === 409) {
                const active = toSharedActiveRunFromConflict(errAny?.bodyJson?.active_run);
                if (active) {
                    attachToSharedActiveRun(active, `Run launch is blocked: ${active.run_id} is already active.`);
                    return;
                }
            }
            setBusy(null);
            setRunStatus("error");
            const errTs = new Date().toISOString();
            setLastErrorAt(errTs);
            setLastErrorDetails({ status: errAny?.status, url: errAny?.url, detail: errAny?.bodyJson ?? errAny?.bodyText });
            const msg = `Launch failed: ${String(e)}`;
            if (msg.includes("Failed to fetch") || msg.includes("ECONNREFUSED") || msg.includes("NetworkError")) {
                setErrText("Backend not reachable. Start the Python backend first:\n\n" +
                    'cd "/Users/maxcope/Desktop/University/CS4490/Pipeline Code"\n' +
                    "python3 -m venv .venv\n" +
                    "source .venv/bin/activate\n" +
                    "pip install -r backend/requirements.txt\n" +
                    "uvicorn backend.app.main:app --host 127.0.0.1 --port 8787 --reload\n");
            }
            else {
                setErrText(msg);
            }
            pushEvent("launch_failed", { status: errAny?.status, url: errAny?.url, detail: errAny?.bodyJson ?? errAny?.bodyText });
        }
    }
    useEffect(() => {
        if (runStatus !== "running" && !runInfo?.run_dir) {
            activeModuleSourceRef.current = "none";
            setActiveRunModuleKeys([]);
            return;
        }
    }, [runInfo?.run_dir, runStatus]);
    useEffect(() => {
        if (!isLaunchedRunMonitoring || !runInfo?.run_dir)
            return;
        let cancelled = false;
        readRunManifest(runInfo.run_dir)
            .then((res) => {
            if (cancelled)
                return;
            const fromManifest = deriveEnabledModuleKeysFromManifest(res.manifest);
            applyActiveModuleKeys(fromManifest, "manifest");
        })
            .catch(() => {
        });
        return () => {
            cancelled = true;
        };
    }, [runInfo?.run_dir, isLaunchedRunMonitoring]);
    useEffect(() => {
        if (!isLaunchedRunMonitoring || !runInfo?.run_dir)
            return;
        const runDir = runInfo?.run_dir;
        if (!runDir)
            return;
        let cancelled = false;
        const completionTimers: number[] = [];
        function summaryLooksEmpty(summary: RunSummary | null): boolean {
            const sampleMetrics = (summary?.sample_metrics ?? {}) as Record<string, RunSummarySampleMetrics>;
            for (const sm of Object.values(sampleMetrics)) {
                const tr = (sm as any).tr as {
                    loci?: number | null;
                    expansions?: number | null;
                    contractions?: number | null;
                } | undefined;
                if (!tr)
                    continue;
                const loci = tr.loci ?? 0;
                const expansions = tr.expansions;
                const contractions = tr.contractions;
                const hasCounts = loci > 0 && (expansions != null || contractions != null);
                if (hasCounts)
                    return false;
            }
            return true;
        }
        function scheduleSummaryRefreshBurst() {
            const delays = [0, 300, 1000, 2500];
            delays.forEach((delay) => {
                const timerId = window.setTimeout(() => {
                    if (cancelled)
                        return;
                    void readRunSummary(runDir)
                        .then((res) => {
                        if (cancelled)
                            return;
                        setRunSummary(res.summary);
                        if (!summaryLooksEmpty(res.summary)) {
                            completionTimers.forEach((t) => window.clearTimeout(t));
                        }
                    })
                        .catch(() => {
                    });
                }, delay);
                completionTimers.push(timerId);
            });
        }
        async function tick() {
            try {
                const res = await readRunState(runDir);
                if (cancelled)
                    return;
                missingRun404CountRef.current = 0;
                setErrText(null);
                setLastErrorAt(null);
                setLastErrorDetails(null);
                setRunState(res.run_state);
                const fromState = deriveFallbackModuleKeysFromRunState(res.run_state);
                applyActiveModuleKeys(fromState, "state");
                const keysForProgress = progressModuleKeys.length > 0 ? progressModuleKeys : fromState;
                setModuleProgress(deriveModuleProgressFromRunState(res.run_state, keysForProgress));
                const overall = String(res.run_state?.overall_state || "");
                if (overall && overall !== lastOverallRef.current) {
                    lastOverallRef.current = overall;
                    if (overall === "DONE") {
                        pushEvent("run_completed");
                        scheduleSummaryRefreshBurst();
                        clearActiveRunPointer();
                    }
                    if (overall === "ERROR") {
                        pushEvent("run_failed", { stage: "runtime" });
                        clearActiveRunPointer();
                    }
                }
                if (overall === "DONE")
                    setRunStatus("done");
                if (overall === "ERROR") {
                    setRunStatus("error");
                    setLastErrorAt(new Date().toISOString());
                    setRunModalOpen(true);
                    setLogView("merged");
                }
            }
            catch (e) {
                if (!cancelled) {
                    const errAny = e as any;
                    setErrText(String(e));
                    if (errAny?.status === 404) {
                        missingRun404CountRef.current += 1;
                        if (missingRun404CountRef.current >= MISSING_RUN_404_CONSECUTIVE_LIMIT) {
                            setRunStatus("error");
                            setRunModalOpen(true);
                            clearActiveRunPointer();
                        }
                    }
                    else {
                        missingRun404CountRef.current = 0;
                    }
                    setLastErrorAt(new Date().toISOString());
                    setLastErrorDetails({ status: errAny?.status, url: errAny?.url, detail: errAny?.bodyJson ?? errAny?.bodyText });
                    pushEvent("poll_failed", { status: errAny?.status, url: errAny?.url });
                }
            }
        }
        void tick();
        const id = window.setInterval(() => void tick(), 1000);
        return () => {
            cancelled = true;
            window.clearInterval(id);
            completionTimers.forEach((t) => window.clearTimeout(t));
        };
    }, [runInfo?.run_dir, isLaunchedRunMonitoring, progressModuleKeys]);
    useEffect(() => {
        if (!runModalOpen || runStatus !== "running" || !runInfo?.run_dir)
            return;
        let cancelled = false;
        async function tickLogs() {
            if (cancelled)
                return;
            await refreshRunLogs(selectedLog?.rel, logView);
        }
        void tickLogs();
        const id = window.setInterval(() => void tickLogs(), 2000);
        return () => {
            cancelled = true;
            window.clearInterval(id);
        };
    }, [runModalOpen, runStatus, runInfo?.run_dir, logView, selectedLog?.rel]);
    useEffect(() => {
        if (!runModalOpen || runStatus !== "running" || !runInfo?.run_dir)
            return;
        let cancelled = false;
        let inFlight = false;
        async function tickStats() {
            if (cancelled || inFlight)
                return;
            inFlight = true;
            try {
                const res = await readRunContainerStats(runInfo!.run_dir);
                if (!cancelled) {
                    const list = res.containers || [];
                    setContainerStats(list);
                }
            }
            catch {
                if (!cancelled)
                    setContainerStats([]);
            }
            finally {
                inFlight = false;
            }
        }
        void tickStats();
        const id = window.setInterval(() => void tickStats(), 2000);
        return () => {
            cancelled = true;
            window.clearInterval(id);
        };
    }, [runModalOpen, runStatus, runInfo?.run_dir]);
    useEffect(() => {
        if (runStatus !== "running") {
            setContainerStats([]);
            setSystemVitals(null);
        }
    }, [runStatus]);
    useEffect(() => {
        if (!runModalOpen || runStatus !== "running")
            return;
        let cancelled = false;
        async function tickVitals() {
            if (cancelled)
                return;
            try {
                const v = await getSystemVitals();
                if (!cancelled)
                    setSystemVitals(v);
            }
            catch {
                if (!cancelled)
                    setSystemVitals(null);
            }
        }
        void tickVitals();
        const id = window.setInterval(() => void tickVitals(), 2000);
        return () => {
            cancelled = true;
            window.clearInterval(id);
        };
    }, [runModalOpen, runStatus]);
    useEffect(() => {
        if (!runModalOpen)
            return;
        const el = logTailRef.current;
        if (!el)
            return;
        const text = logView === "merged" ? mergedTail : logTail;
        const nextLen = text?.length ?? 0;
        const grew = nextLen > logLengthRef.current;
        logLengthRef.current = nextLen;
        if (logStickRef.current) {
            if (grew)
                scrollLogsToBottom();
            setLogHasNew(false);
        }
        else if (grew) {
            setLogHasNew(true);
        }
    }, [mergedTail, logTail, logView, runModalOpen]);
    useEffect(() => {
        const text = logView === "merged" ? mergedTail : logTail;
        logLengthRef.current = text?.length ?? 0;
        setLogHasNew(false);
    }, [logView]);
    function openRunModal() {
        setRunModalOpen(true);
        logStickRef.current = true;
        setLogHasNew(false);
        pushEvent("modal_opened", { name: "run_progress" });
        void refreshRunLogs(undefined, logView);
    }
    function closeRunModal() {
        setRunModalOpen(false);
        pushEvent("modal_closed", { name: "run_progress" });
    }
    function deriveOutputRootFromRunDir(runDir: string) {
        const cleaned = runDir.replace(/\/+$/, "");
        const parts = cleaned.split("/");
        if (parts.length <= 1)
            return "";
        return parts.slice(0, -1).join("/");
    }
    async function handleKillRunConfirmed() {
        cancelRequestedRef.current = true;
        let targetInfo = runInfo;
        if (!targetInfo?.run_dir && pendingFreezeRef.current) {
            try {
                targetInfo = await pendingFreezeRef.current;
                setRunInfo(targetInfo);
            }
            catch (e) {
                setErrText(`Delete failed: ${String(e)}`);
                setKillConfirmOpen(false);
                return;
            }
        }
        if (!targetInfo?.run_dir) {
            setErrText("Run directory not ready yet. Please try again in a moment.");
            setKillConfirmOpen(false);
            return;
        }
        const derivedRoot = deriveOutputRootFromRunDir(targetInfo.run_dir);
        const outputRoot = derivedRoot || (cfg.run.output_root || "").trim();
        if (!outputRoot) {
            setErrText("Output root is required to delete runs.");
            setKillConfirmOpen(false);
            return;
        }
        setKillBusy(true);
        setErrText(null);
        try {
            await deleteRun(targetInfo.run_dir, outputRoot);
            setKillConfirmOpen(false);
            setRunModalOpen(false);
            setRunInfo(null);
            setRunStatus("idle");
            setModuleProgress(buildModuleProgress(draftEnabledModuleKeys));
            clearActiveRunPointer();
            window.location.href = "/";
            pushEvent("run_deleted", { run_dir: targetInfo.run_dir });
        }
        catch (e) {
            const errAny = e as any;
            const detail = typeof errAny?.bodyJson === "string"
                ? errAny.bodyJson
                : errAny?.bodyJson?.detail || errAny?.bodyText || String(e);
            setErrText(`Delete failed: ${detail}`);
        }
        finally {
            setKillBusy(false);
        }
    }
    function openResultsView() {
        setRunModalOpen(false);
        setResultsViewOpen(true);
    }
    function closeResultsView() {
        setResultsViewOpen(false);
    }
    const setHeaderActions = useProjectHeaderActions()?.setHeaderActions;
    useEffect(() => {
        if (!setHeaderActions)
            return;
        if (resultsViewOpen) {
            setHeaderActions(<div className="row" style={{ gap: 10 }}>
          <button className="btn" type="button" onClick={() => {
                    closeResultsView();
                    setStepIdx(stepOrder.indexOf("review"));
                }}>
            Back to configuration
          </button>
          {runInfo ? (<button className="btn btnPrimary" type="button" onClick={onStartRun} disabled={runStatus === "running" || launchBlockedByActiveRun} title={launchBlockedByActiveRun ? "A shared run is active. Launch actions are disabled." : undefined}>
              Redo run
            </button>) : null}
        </div>);
        }
        else {
            setHeaderActions(null);
        }
        return () => setHeaderActions(null);
    }, [resultsViewOpen, setHeaderActions, runInfo, runStatus, launchBlockedByActiveRun]);
    useEffect(() => {
        const stored = readActiveRunPointer();
        if (!stored || runInfo?.run_dir || sharedActiveRun?.run_dir)
            return;
        setRunInfo({ run_id: stored.run_id, run_dir: stored.run_dir });
        setRunStatus("running");
        missingRun404CountRef.current = 0;
        setRunModalOpen(false);
        pushEvent("run_resumed", { run_dir: stored.run_dir });
    }, [runInfo?.run_dir, sharedActiveRun?.run_dir]);
    useEffect(() => {
        if (runStatus !== "running" || !runInfo?.run_dir)
            return;
        if (!consumeOpenProgressOnNextRunPageFlag())
            return;
        openRunModal();
    }, [runStatus, runInfo?.run_dir]);
    useEffect(() => {
        let cancelled = false;
        async function refreshActiveRun() {
            try {
                const status = await readActiveRunStatus();
                if (cancelled)
                    return;
                const active = toSharedActiveRun(status);
                setSharedActiveRun(active);
                if (!active)
                    return;
                if (runInfo?.run_dir === active.run_dir && runStatus === "running")
                    return;
                setRunInfo({ run_id: active.run_id, run_dir: active.run_dir });
                setRunStatus("running");
                missingRun404CountRef.current = 0;
                setRunModalOpen(false);
                writeActiveRunPointer({ run_id: active.run_id, run_dir: active.run_dir });
                pushEvent("run_resumed_shared", { run_dir: active.run_dir });
            }
            catch {
                if (!cancelled)
                    setSharedActiveRun(null);
            }
        }
        void refreshActiveRun();
        const id = window.setInterval(() => void refreshActiveRun(), 3000);
        return () => {
            cancelled = true;
            window.clearInterval(id);
        };
    }, [runInfo?.run_dir, runStatus]);
    useEffect(() => {
        if (runStatus === "running" && runInfo?.run_dir) {
            writeActiveRunPointer(runInfo);
            return;
        }
        if ((runStatus === "done" || runStatus === "error") && runInfo?.run_dir) {
            clearActiveRunPointer();
        }
    }, [runInfo?.run_dir, runInfo?.run_id, runStatus]);
    useEffect(() => {
        if (!runModalOpen)
            return;
        function onKey(e: KeyboardEvent) {
            if (e.key === "Escape")
                closeRunModal();
        }
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [runModalOpen]);
    async function openYamlModal() {
        setYamlModalOpen(true);
        setYamlModalText("Loading…");
        try {
            if (runInfo?.run_dir) {
                const res = await readRunYaml(runInfo.run_dir);
                setYamlModalText(res.yaml);
            }
            else {
                const res = await exportYaml(cfg);
                setYamlModalText(res.yaml);
            }
        }
        catch (e) {
            setYamlModalText(String(e));
        }
    }
    function closeYamlModal() {
        setYamlModalOpen(false);
    }
    async function openArtifactModal(kind: "manifest" | "task_graph") {
        const title = kind === "manifest" ? "run_manifest.json" : "task_graph.json";
        setArtifactModalTitle(title);
        setArtifactModalOpen(true);
        setArtifactModalText("Loading…");
        try {
            if (!runInfo?.run_dir) {
                setArtifactModalText("Run directory not available yet.");
                return;
            }
            if (kind === "manifest") {
                const res = await readRunManifest(runInfo.run_dir);
                setArtifactModalText(JSON.stringify(res.manifest, null, 2));
            }
            else {
                const res = await readTaskGraph(runInfo.run_dir);
                setArtifactModalText(JSON.stringify(res.task_graph, null, 2));
            }
        }
        catch (e) {
            setArtifactModalText(String(e));
        }
    }
    function closeArtifactModal() {
        setArtifactModalOpen(false);
    }
    useEffect(() => {
        if (!resultsViewOpen || !runInfo?.run_dir) {
            setRunSummary(null);
            return;
        }
        let cancelled = false;
        readRunSummary(runInfo.run_dir)
            .then((res) => {
            if (!cancelled)
                setRunSummary(res.summary);
        })
            .catch(() => {
            if (!cancelled)
                setRunSummary(null);
        });
        return () => {
            cancelled = true;
        };
    }, [resultsViewOpen, runInfo?.run_dir]);
    function downloadYaml() {
        if (!yaml)
            return;
        const blob = new Blob([yaml], { type: "text/yaml;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "run_config.yaml";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    }
    const summary = useMemo(() => {
        const enabledModules = Object.entries(cfg.modules)
            .filter(([_k, v]) => v && typeof v === "object" && Boolean((v as any).enabled))
            .map(([k, v]) => {
            const vv: any = v;
            const details = [];
            if (vv.caller)
                details.push(`caller=${vv.caller}`);
            if (vv.tool)
                details.push(`tool=${vv.tool}`);
            if (vv.aligner)
                details.push(`aligner=${vv.aligner}`);
            if (vv.preset)
                details.push(`preset=${vv.preset}`);
            return details.length ? `${k} (${details.join(", ")})` : k;
        });
        const sampleCount = cfg.inputs.samples.length;
        const mice = cfg.cohort.mice.map((m) => `${m.mouse_id}: ${m.tissues.join(", ")}`);
        const relCount = cfg.cohort.pedigree.relationships?.length ?? 0;
        const pedigree = relCount > 0 ? `${relCount} relationship(s)` : "none";
        return [
            { label: "Run name", value: cfg.run.name || "my_run" },
            {
                label: "Mode",
                value: cfg.run.mode,
            },
            { label: "Output root", value: cfg.run.output_root || "(not set)" },
            { label: "Reference ID", value: cfg.reference.reference_id || "(not set)" },
            { label: "Entry mode", value: cfg.inputs.entry_mode },
            { label: "Samples", value: `${sampleCount}` },
            { label: "Cohort", value: mice.length ? mice.join(" • ") : "(not set)" },
            { label: "Pedigree", value: pedigree },
            { label: "Modules enabled", value: enabledModules.length ? enabledModules.join(", ") : "(none)" },
        ];
    }, [cfg]);
    const isRunning = runStatus === "running";
    const canBack = stepIdx > 0 && !isRunning;
    const canNext = stepIdx < stepOrder.length - 1 && !isRunning && step !== "review";
    const inputErrors = useMemo(() => {
        const sampleErrors = cfg.inputs.samples.map((s) => ({
            sample_id: !(s.sample_id || "").trim(),
            mouse_id: !(s.mouse_id || "").trim(),
            tissue: !(s.tissue || "").trim(),
            bam_path: !(s.bam_path || "").trim(),
            bai_path: isAlignedEntry && !(s.bai_path || "").trim(),
            invalid_sample_id_chars: hasInvalidIdChars(s.sample_id ?? ""),
            invalid_mouse_id_chars: hasInvalidIdChars(s.mouse_id ?? ""),
            invalid_tissue_chars: hasInvalidIdChars(s.tissue ?? ""),
        }));
        return {
            reference_id: !(cfg.reference.reference_id || "").trim(),
            reference_fasta: isRawEntry && !(cfg.reference.fasta_path || "").trim(),
            aligned_root: isAlignedEntry && !(cfg.inputs.aligned_root || "").trim(),
            hifiraw_root: isRawEntry && !(cfg.inputs.hifiraw_root || "").trim(),
            samples_empty: cfg.inputs.samples.length === 0,
            sampleErrors,
        };
    }, [
        cfg.inputs.aligned_root,
        cfg.inputs.hifiraw_root,
        cfg.inputs.samples,
        cfg.reference.fasta_path,
        cfg.reference.reference_id,
        isAlignedEntry,
        isRawEntry,
    ]);
    const isInputsValid = useMemo(() => {
        if (inputErrors.reference_id)
            return false;
        if (inputErrors.reference_fasta)
            return false;
        if (inputErrors.aligned_root)
            return false;
        if (inputErrors.hifiraw_root)
            return false;
        if (inputErrors.samples_empty)
            return false;
        if (inputErrors.sampleErrors.some((e) => e.invalid_sample_id_chars || e.invalid_mouse_id_chars || e.invalid_tissue_chars))
            return false;
        return !inputErrors.sampleErrors.some((e) => e.sample_id || e.mouse_id || e.tissue || e.bam_path || e.bai_path);
    }, [inputErrors]);
    const pedigreeRequired = Boolean((cfg.modules?.compare as any)?.pedigree_classify);
    const pedigreeEnabled = (cfg.cohort.pedigree.relationships?.length ?? 0) > 0;
    const pedigreeLayoutErrors = useMemo(() => pedigreeAmbiguityErrors(cfg), [cfg]);
    const isCohortValid = !pedigreeRequired || (pedigreeEnabled && cfg.cohort.pedigree.relationships.length > 0 && pedigreeLayoutErrors.length === 0);
    const startRunBlockedByPedigreeLayout = pedigreeRequired && pedigreeLayoutErrors.length > 0;
    const nextDisabled = !canNext ||
        (step === "inputs" && showStepErrors.inputs && !isInputsValid) ||
        (step === "cohort" && showStepErrors.cohort && !isCohortValid);
    function formatLocalTimestamp(value: string | Date) {
        const d = typeof value === "string" ? new Date(value) : value;
        if (Number.isNaN(d.getTime()))
            return String(value);
        const pad = (n: number) => String(n).padStart(2, "0");
        const year = d.getFullYear();
        const month = pad(d.getMonth() + 1);
        const day = pad(d.getDate());
        const hours = pad(d.getHours());
        const minutes = pad(d.getMinutes());
        const seconds = pad(d.getSeconds());
        const tz = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" })
            .formatToParts(d)
            .find((p) => p.type === "timeZoneName")?.value;
        return `${year}-${month}-${day} ${hours}:${minutes}:${seconds}${tz ? ` ${tz}` : ""}`;
    }
    function pushEvent(event: string, details?: Record<string, any>) {
        const ts = new Date().toISOString();
        const next = [...eventLog, { ts, event, details }].slice(-30);
        setEventLog(next);
        const prefix = formatLocalTimestamp(ts);
        if (details) {
            console.log(`[${prefix}] ${event}`, details);
        }
        else {
            console.log(`[${prefix}] ${event}`);
        }
    }
    async function refreshRunLogs(which?: string, view?: "merged" | "file") {
        if (!runInfo?.run_dir)
            return;
        try {
            const res = await readRunLogs(runInfo.run_dir, {
                view: view ?? logView,
                which,
                lines: 200,
                maxFiles: 8,
            });
            setLogSources(res.log_sources || []);
            setSelectedLog(res.selected || null);
            setLogTail(res.log_tail || "");
            setMergedTail(res.merged_tail || "");
            setLogLastUpdated(res.server_time || new Date().toISOString());
            setBackendLastError(res.last_error || null);
            if (!view && res.view)
                setLogView(res.view);
        }
        catch (e) {
            const errAny = e as any;
            pushEvent("logs_failed", { status: errAny?.status, url: errAny?.url });
        }
    }
    function isNearLogBottom(el: HTMLDivElement) {
        return el.scrollHeight - el.scrollTop - el.clientHeight < 24;
    }
    function scrollLogsToBottom() {
        const el = logTailRef.current;
        if (!el)
            return;
        el.scrollTop = el.scrollHeight;
        logStickRef.current = true;
        setLogHasNew(false);
    }
    function handleNext() {
        if (step === "inputs" && !isInputsValid) {
            setShowStepErrors((prev) => ({ ...prev, inputs: true }));
            return;
        }
        if (step === "cohort" && !isCohortValid) {
            setShowStepErrors((prev) => ({ ...prev, cohort: true }));
            return;
        }
        setStepIdx((i) => Math.min(stepOrder.length - 1, i + 1));
    }
    function setField(path: string, value: any) {
        const parts = path.split(".");
        const next = structuredClone(cfg) as any;
        let cur = next;
        for (let i = 0; i < parts.length - 1; i++)
            cur = cur[parts[i]];
        cur[parts[parts.length - 1]] = value;
        onChange(next);
    }
    function setFields(pairs: Array<[
        path: string,
        value: any
    ]>) {
        const next = structuredClone(cfg) as any;
        for (const [path, value] of pairs) {
            const parts = path.split(".");
            let cur = next;
            for (let i = 0; i < parts.length - 1; i++)
                cur = cur[parts[i]];
            cur[parts[parts.length - 1]] = value;
        }
        onChange(next);
    }
    useEffect(() => {
        if (!project)
            return;
        const patches: Array<[
            string,
            any
        ]> = [];
        const outputRoot = cfg.run.output_root || "";
        const desiredOutput = `${project.path}/runs`;
        if (!outputRoot.trim() || outputRoot === ".hifirunner_runs") {
            patches.push(["run.output_root", desiredOutput]);
        }
        if ((projectSources.aligned_root || "").trim() && cfg.inputs.aligned_root !== projectSources.aligned_root) {
            patches.push(["inputs.aligned_root", projectSources.aligned_root]);
        }
        if ((projectSources.raw_hifi_root || "").trim() && cfg.inputs.hifiraw_root !== projectSources.raw_hifi_root) {
            patches.push(["inputs.hifiraw_root", projectSources.raw_hifi_root]);
        }
        if ((projectSources.reference_fasta || "").trim() && cfg.reference.fasta_path !== projectSources.reference_fasta) {
            patches.push(["reference.fasta_path", projectSources.reference_fasta]);
        }
        if (availableEntryModes.length && !availableEntryModes.includes(cfg.inputs.entry_mode)) {
            patches.push(["inputs.entry_mode", availableEntryModes[0]]);
        }
        if (patches.length)
            setFields(patches);
    }, [project, projectSources.aligned_root, projectSources.raw_hifi_root, projectSources.reference_fasta, availableEntryModes.join("|")]);
    useEffect(() => {
        if (!project || alignedCatalogItems.length === 0)
            return;
        if (catalogSelection.length)
            return;
        const fromSamples = cfg.inputs.samples
            .map((s) => s.sample_id)
            .filter((id) => alignedCatalogItems.some((c) => c.sample_id === id));
        if (fromSamples.length)
            setCatalogSelection(fromSamples);
    }, [project, alignedCatalogItems.length]);
    useEffect(() => {
        if (!project || alignedCatalogItems.length === 0)
            return;
        if (catalogSelection.length === 0)
            return;
        const existingById = new Map(cfg.inputs.samples.map((s) => [s.sample_id, s]));
        const byId = new Map(alignedCatalogItems.map((i) => [i.sample_id, i]));
        const nextSamples = catalogSelection.map((id) => {
            const existing = existingById.get(id);
            const catalogItem = byId.get(id)!;
            return {
                sample_id: id,
                mouse_id: existing?.mouse_id ?? "",
                tissue: existing?.tissue ?? "",
                bam_path: catalogItem.bam_path,
                bai_path: catalogItem.bai_path ?? "",
            };
        });
        setField("inputs.samples", nextSamples);
    }, [catalogSelection.join("|"), alignedCatalogItems.length, project?.slug]);
    function deriveCohortMiceFromSamples(samples: Sample[]): Array<{
        mouse_id: string;
        tissues: string[];
    }> {
        const byMouse = new Map<string, Set<string>>();
        for (const s of samples) {
            const mid = (s.mouse_id || "").trim();
            const tissue = (s.tissue || "").trim();
            if (!mid || !tissue)
                continue;
            if (!byMouse.has(mid))
                byMouse.set(mid, new Set());
            byMouse.get(mid)!.add(tissue);
        }
        return [...byMouse.entries()]
            .sort((a, b) => a[0].localeCompare(b[0]))
            .map(([mouse_id, tissues]) => ({ mouse_id, tissues: [...tissues].sort() }));
    }
    const derivedCohortMice = useMemo(() => deriveCohortMiceFromSamples(cfg.inputs.samples), [cfg.inputs.samples]);
    useEffect(() => {
        const desiredAlign = cfg.inputs.entry_mode === "raw_hifi";
        const curAlign = Boolean((cfg.modules?.align as any)?.enabled);
        if (curAlign !== desiredAlign)
            setField("modules.align.enabled", desiredAlign);
    }, [cfg.inputs.entry_mode]);
    useEffect(() => {
        const a = JSON.stringify(cfg.cohort.mice ?? []);
        const b = JSON.stringify(derivedCohortMice);
        if (a !== b)
            setField("cohort.mice", derivedCohortMice);
    }, [derivedCohortMice]);
    function addSample() {
        const newOnes: Sample[] = [
            {
                sample_id: "",
                mouse_id: "",
                tissue: "",
                bam_path: "",
                bai_path: "",
            },
        ];
        setField("inputs.samples", [...cfg.inputs.samples, ...newOnes]);
    }
    function updateSample(idx: number, patch: Partial<Sample>) {
        const next = cfg.inputs.samples.map((s, i) => (i === idx ? { ...s, ...patch } : s));
        setField("inputs.samples", next);
    }
    function removeSample(idx: number) {
        const next = cfg.inputs.samples.filter((_s, i) => i !== idx);
        setField("inputs.samples", next);
    }
    function findBaiForBam(bamPath: string, entries?: Array<{
        name: string;
        path: string;
        kind: "file" | "dir";
    }>) {
        if (!entries)
            return "";
        const fileName = bamPath.split("/").pop() || "";
        const base = fileName.endsWith(".bam") ? fileName.slice(0, -4) : fileName;
        const candidates = new Set([`${fileName}.bai`, `${base}.bai`, `${base}.bam.bai`]);
        const match = entries.find((e) => e.kind === "file" && candidates.has(e.name));
        return match?.path || "";
    }
    function handleSampleBrowseSelect(path: string, entries?: Array<{
        name: string;
        path: string;
        kind: "file" | "dir";
    }>) {
        if (!sampleBrowse)
            return;
        const idx = sampleBrowse.index;
        if (sampleBrowse.kind === "bam") {
            const bai = findBaiForBam(path, entries);
            const patch: Partial<Sample> = { bam_path: path, bai_path: bai || "" };
            updateSample(idx, patch);
        }
        else {
            updateSample(idx, { bai_path: path });
        }
        setSampleBrowse(null);
    }
    function handleModuleToggle(k: ModuleKey, checked: boolean) {
        if (k === "compare" && checked) {
            const anyCompareModuleEnabled = COMPARE_SOURCE_MODULES.some((m) => Boolean((cfg.modules as any)?.[m]?.enabled));
            if (!anyCompareModuleEnabled) {
                setCompareNotice("Comparison requires at least one compare module to be enabled (SNV, SV, TR, methylation, or mtDNA).");
                if (compareNoticeTimer.current)
                    window.clearTimeout(compareNoticeTimer.current);
                compareNoticeTimer.current = window.setTimeout(() => setCompareNotice(null), 2500);
                return;
            }
            const samples = cfg.inputs.samples ?? [];
            const byMouse = new Map<string, number>();
            for (const s of samples) {
                const mid = String(s.mouse_id ?? "").trim();
                if (!mid)
                    continue;
                byMouse.set(mid, (byMouse.get(mid) ?? 0) + 1);
            }
            const withinEligible = [...byMouse.values()].some((n) => n >= 2);
            const compareCfg = (cfg.modules?.compare as any) ?? {};
            const withinSelected = Boolean(compareCfg.within_mouse);
            const pedigreeSelected = Boolean(compareCfg.pedigree_classify);
            const rels = cfg.cohort.pedigree.relationships ?? [];
            const byMouseTissue = new Map<string, Set<string>>();
            for (const s of samples) {
                const mid = String(s.mouse_id ?? "").trim();
                const tissue = String(s.tissue ?? "").trim();
                if (!mid || !tissue)
                    continue;
                if (!byMouseTissue.has(mid))
                    byMouseTissue.set(mid, new Set<string>());
                byMouseTissue.get(mid)!.add(tissue);
            }
            const pedigreeEligible = rels.some((r) => {
                const child = String(r.child ?? "").trim();
                const mother = String(r.mother ?? "").trim();
                const father = String(r.father ?? "").trim();
                if (!child || !mother || !father)
                    return false;
                const ct = byMouseTissue.get(child) ?? new Set<string>();
                const mt = byMouseTissue.get(mother) ?? new Set<string>();
                const ft = byMouseTissue.get(father) ?? new Set<string>();
                for (const t of ct) {
                    if (mt.has(t) && ft.has(t))
                        return true;
                }
                return false;
            });
            const anyModeSelected = withinSelected || pedigreeSelected;
            const selectedModeEligible = (withinSelected && withinEligible) || (pedigreeSelected && pedigreeEligible);
            if (!anyModeSelected) {
                setCompareNotice("Comparison requires at least one compare mode to be selected (within_mouse or pedigree_classify).");
                if (compareNoticeTimer.current)
                    window.clearTimeout(compareNoticeTimer.current);
                compareNoticeTimer.current = window.setTimeout(() => setCompareNotice(null), 2500);
                return;
            }
            if (!selectedModeEligible) {
                setCompareNotice("Comparison requires eligible samples for at least one selected compare mode.");
                if (compareNoticeTimer.current)
                    window.clearTimeout(compareNoticeTimer.current);
                compareNoticeTimer.current = window.setTimeout(() => setCompareNotice(null), 2500);
                return;
            }
        }
        const patches: Array<[
            string,
            any
        ]> = [[`modules.${k}.enabled`, checked]];
        if (checked) {
            if (k === "phasing") {
                const snvEnabled = Boolean((cfg.modules.snv as any)?.enabled);
                if (!snvEnabled) {
                    patches.push(["modules.snv.enabled", true]);
                }
            }
        }
        else {
            if (k === "snv") {
                const phasingEnabled = Boolean((cfg.modules.phasing as any)?.enabled);
                if (phasingEnabled)
                    patches.push(["modules.phasing.enabled", false]);
            }
            if (ANALYSIS_MODULES.includes(k)) {
                const remainingAnalysis = ANALYSIS_MODULES.filter((m) => m !== k).some((m) => Boolean((cfg.modules as any)?.[m]?.enabled));
                const compareEnabled = Boolean((cfg.modules.compare as any)?.enabled);
                if (!remainingAnalysis && compareEnabled) {
                    patches.push(["modules.compare.enabled", false]);
                }
            }
        }
        setFields(patches);
    }
    return (<div className="grid" style={{ gridTemplateColumns: "1fr" }}>
      <section className={["panel", resultsViewOpen ? "panelNoBorder" : ""].filter(Boolean).join(" ")}>
        <div className="panelHeader">
          <h2>{resultsViewOpen ? "Results" : "Build a run"}</h2>
          <div className="rowWrap">
            {busy ? <span className="pill">{busy}</span> : null}
            {runStatus === "error" ? <span className="pill pillBad">Action failed</span> : null}
            {sharedActiveRun ? <span className="pill">Shared active run: {sharedActiveRun.run_id}</span> : null}
            {(runStatus === "running" || runStatus === "error") && !runModalOpen ? (<button className="btn btnGhost" type="button" onClick={openRunModal}>
                View progress
              </button>) : null}
          </div>
        </div>

        <div className="panelBody">
          {!resultsViewOpen ? (<div className="wizardHeader">
              <div>
                <div className="title">{stepTitle}</div>
                <nav className="wizardStepper" aria-label="Wizard progress">
                  {stepOrder.map((s, i) => (<React.Fragment key={s}>
                      {i > 0 ? <span className={`wizardStepLine${i <= stepIdx ? " completed" : ""}`}/> : null}
                      <button type="button" className={`wizardStep${i === stepIdx ? " active" : ""}${i < stepIdx ? " completed" : ""}`} onClick={() => {
                    if (isRunning)
                        return;
                    if (i > stepIdx && step === "inputs" && !isInputsValid) {
                        setShowStepErrors((prev) => ({ ...prev, inputs: true }));
                        return;
                    }
                    if (i > stepIdx && step === "cohort" && !isCohortValid) {
                        setShowStepErrors((prev) => ({ ...prev, cohort: true }));
                        return;
                    }
                    setStepIdx(i);
                }} disabled={isRunning} aria-current={i === stepIdx ? "step" : undefined} aria-label={`Step ${i + 1}: ${s === "run" ? "Run" : s === "inputs" ? "Inputs" : s === "cohort" ? "Cohort" : s === "modules" ? "Modules" : "Review"}`}>
                        {i < stepIdx ? "✓" : i + 1}
                      </button>
                    </React.Fragment>))}
                </nav>
              </div>
              <div className="row">
                <button className="btn btnGhost" onClick={() => setStepIdx((i) => Math.max(0, i - 1))} disabled={!canBack}>
                  Back
                </button>
                {step === "review" ? (<div className="row">
                    {runStatus === "done" && runInfo ? (<button className="btn btnGhost" type="button" onClick={openResultsView}>
                        View results
                      </button>) : null}
                    <button className="btn btnPrimary" onClick={onStartRun} disabled={isRunning || startRunBlockedByPedigreeLayout || launchBlockedByActiveRun} title={launchBlockedByActiveRun
                    ? "A shared run is active. Launch actions are disabled."
                    : runStatus === "done"
                        ? "Creates a new run folder and replays the run"
                        : "Creates a run folder and starts the run"}>
                      {isRunning ? "Running…" : runStatus === "done" ? "Redo run" : "Start run"}
                    </button>
                  </div>) : (<button className="btn btnPrimary" onClick={handleNext} disabled={nextDisabled}>
                    Next
                  </button>)}
              </div>
            </div>) : setHeaderActions ? null : (<div className="row" style={{ justifyContent: runInfo ? "flex-end" : "space-between", marginBottom: 14 }}>
              {!runInfo ? (<div className="muted" style={{ marginTop: 2 }}>
                  No run yet. Go back and click Start run.
                </div>) : null}
              <div className="row">
                <button className="btn" type="button" onClick={() => {
                closeResultsView();
                setStepIdx(stepOrder.indexOf("review"));
            }}>
                  Back to configuration
                </button>
                {runInfo ? (<button className="btn btnPrimary" type="button" onClick={onStartRun} disabled={isRunning || startRunBlockedByPedigreeLayout || launchBlockedByActiveRun} title={launchBlockedByActiveRun ? "A shared run is active. Launch actions are disabled." : undefined}>
                    Redo run
                  </button>) : null}
              </div>
            </div>)}

          {resultsViewOpen && runInfo?.run_dir ? (<RunResultPage runId={runInfo.run_id} runDir={runInfo.run_dir}/>) : null}


          {browseTarget ? (<FileBrowserModal slug={project?.slug ?? ""} open mode={browseTarget === "reference_fasta" || browseTarget === "tr_catalog" || browseTarget === "mtdna_reference" ? "file" : "dir"} extFilter={browseTarget === "reference_fasta" || browseTarget === "mtdna_reference"
                ? [".fa", ".fasta"]
                : browseTarget === "tr_catalog"
                    ? [".bed"]
                    : undefined} onSelect={(p) => {
                if (browseTarget === "reference_fasta")
                    setField("reference.fasta_path", p);
                if (browseTarget === "aligned_root")
                    setField("inputs.aligned_root", p);
                if (browseTarget === "hifiraw_root")
                    setField("inputs.hifiraw_root", p);
                if (browseTarget === "tr_catalog")
                    setField("modules.tr.catalog_path", p);
                if (browseTarget === "mtdna_reference")
                    setField("modules.mtdna.reference_fa_path", p);
                setBrowseTarget(null);
            }} onClose={() => setBrowseTarget(null)}/>) : null}

          {sampleBrowse ? (<FileBrowserModal slug={project?.slug ?? ""} open mode="file" title={sampleBrowse.kind === "bam" ? "Select BAM" : "Select BAI"} description={sampleBrowse.kind === "bam" ? "Choose an aligned BAM file from allowed roots." : "Choose a BAI index file from allowed roots."} selectLabel={sampleBrowse.kind === "bam" ? "Select BAM" : "Select BAI"} extFilter={sampleBrowse.kind === "bam" ? [".bam"] : [".bai"]} initialPath={sampleBaseDir || null} onSelect={handleSampleBrowseSelect} onClose={() => setSampleBrowse(null)}/>) : null}

          {!resultsViewOpen ? (<>
          {step === "run" ? (<div className="formGrid">
              <div className="field">
                <label>Run name</label>
                <input value={cfg.run.name} onChange={(e) => setField("run.name", e.target.value)}/>
              </div>
              <div className="field">
                <label>Mode</label>
                <select value={cfg.run.mode} onChange={(e) => setField("run.mode", e.target.value)}>
                  <option value="single_mouse">single_mouse</option>
                  <option value="cohort">cohort</option>
                </select>
              </div>
              <div className="field" style={{ gridColumn: "1 / -1" }}>
                <label>Description</label>
                <input value={cfg.run.description ?? ""} onChange={(e) => setField("run.description", e.target.value)}/>
              </div>
              <div className="field" style={{ gridColumn: "1 / -1" }}>
                <label>
                  <span className="labelRow">
                    Output root (absolute path)
                    <Hint text="Base folder where each run folder is created (absolute path required)."/>
                  </span>
                </label>
                <input value={cfg.run.output_root} onChange={(e) => setField("run.output_root", e.target.value)} placeholder="/path/to/runs" autoComplete="off" spellCheck={false}/>
                <div className="muted" style={{ marginTop: 6 }}>
                  The backend will create: &lt;output_root&gt;/&lt;run_id&gt;/ (standardized layout).
                </div>
              </div>
              <div className="field" style={{ gridColumn: "1 / -1", marginTop: 8 }}>
                <label>
                  <span className="labelRow">
                    Fail fast
                    <Hint text="Stop scheduling new tasks after the first failure."/>
                  </span>
                </label>
                <div className="row" style={{ marginTop: 6 }}>
                  <label className="switch" title="Fail fast">
                    <input type="checkbox" checked={Boolean(cfg.run.fail_fast ?? true)} onChange={(e) => setField("run.fail_fast", e.target.checked)}/>
                    <span className="switchTrack">
                      <span className="switchThumb"/>
                    </span>
                  </label>
                  <span className="muted" style={{ marginLeft: 8 }}>Stop scheduling new tasks after the first failure.</span>
                </div>
              </div>
            </div>) : null}

          {step === "inputs" ? (<div>
              <div className="settingsPanel">
                <div className="settingsSection">
                  <div className="settingsSectionHeader">Reference</div>
                  <div className="settingsGrid">
                    <div className="field">
                      <label>
                        Reference ID
                        {inputErrors.reference_id ? <span className="requiredMark">*</span> : null}
                      </label>
                      <input value={cfg.reference.reference_id} onChange={(e) => setField("reference.reference_id", e.target.value)} placeholder="mm39_B6"/>
                      {showStepErrors.inputs && inputErrors.reference_id ? (<div className="fieldError">Required.</div>) : null}
                    </div>
                    <div className="field">
                      <label>Entry mode</label>
                      <select value={cfg.inputs.entry_mode} onChange={(e) => setField("inputs.entry_mode", e.target.value)} disabled={Boolean(project && availableEntryModes.length === 1)}>
                        {availableEntryModes.map((m) => (<option key={m} value={m}>
                            {m}
                          </option>))}
                      </select>
                      {project && availableEntryModes.length === 1 ? (<div className="muted" style={{ marginTop: 4 }}>
                          Entry mode locked by Data Sources.
                        </div>) : null}
                    </div>
                    <div className="field" style={{ gridColumn: "1 / -1" }}>
                      <label>
                        <span className="labelRow">
                          Reference FASTA path
                          {inputErrors.reference_fasta ? <span className="requiredMark">*</span> : null}
                        </span>
                      </label>
                      <div className="helperText">Required.</div>
                      <div className="pathRow">
                        <input value={cfg.reference.fasta_path ?? ""} onChange={(e) => setField("reference.fasta_path", e.target.value)} placeholder="/refs/mm39.fa" autoComplete="off" spellCheck={false} readOnly={Boolean(project && projectSources.reference_fasta)}/>
                        <button className="btn btnGhost" type="button" onClick={() => setBrowseTarget("reference_fasta")} disabled={Boolean(project && projectSources.reference_fasta) || !project?.slug}>
                          Browse
                        </button>
                      </div>
                      {project && projectSources.reference_fasta ? (<div className="muted" style={{ marginTop: 4 }}>
                          Managed by Data Sources for this project.
                        </div>) : null}
                      {showStepErrors.inputs && inputErrors.reference_fasta ? (<div className="fieldError">Required for raw entry.</div>) : null}
                    </div>
                  </div>
                </div>

                <div className="settingsSection">
                  <div className="settingsSectionHeader">
                    <span className="labelRow">
                      Browse roots
                      <Hint text="Directory roots for browsing input files. Only one is active based on Entry mode. Specify actual sample files in the Samples table below."/>
                    </span>
                  </div>
                  <div className="settingsGrid">
                    <div className="field">
                      <label>
                        <span className="labelRow">
                          Aligned BAM root
                          {inputErrors.aligned_root ? <span className="requiredMark">*</span> : null}
                        </span>
                      </label>
                      <div className="helperText">Used only for aligned entry.</div>
                      <div className="pathRow">
                        <input value={cfg.inputs.aligned_root ?? ""} onChange={(e) => setField("inputs.aligned_root", e.target.value)} placeholder="/data/aligned" autoComplete="off" spellCheck={false} readOnly={Boolean(project && projectSources.aligned_root)} disabled={isRawEntry}/>
                        <button className="btn btnGhost" type="button" onClick={() => setBrowseTarget("aligned_root")} disabled={isRawEntry || Boolean(project && projectSources.aligned_root) || !project?.slug}>
                          Browse
                        </button>
                      </div>
                      {project && projectSources.aligned_root ? (<div className="muted" style={{ marginTop: 4 }}>
                          Managed by Data Sources for this project.
                        </div>) : null}
                      {showStepErrors.inputs && inputErrors.aligned_root ? (<div className="fieldError">Required for aligned entry.</div>) : null}
                    </div>
                    <div className="field">
                      <label>
                        <span className="labelRow">
                          Raw HiFi root
                          {inputErrors.hifiraw_root ? <span className="requiredMark">*</span> : null}
                        </span>
                      </label>
                      <div className="helperText">Used only for raw entry.</div>
                      <div className="pathRow">
                        <input value={cfg.inputs.hifiraw_root ?? ""} onChange={(e) => setField("inputs.hifiraw_root", e.target.value)} placeholder="/data/hifiraw" autoComplete="off" spellCheck={false} readOnly={Boolean(project && projectSources.raw_hifi_root)} disabled={isAlignedEntry}/>
                        <button className="btn btnGhost" type="button" onClick={() => setBrowseTarget("hifiraw_root")} disabled={isAlignedEntry || Boolean(project && projectSources.raw_hifi_root) || !project?.slug}>
                          Browse
                        </button>
                      </div>
                      {project && projectSources.raw_hifi_root ? (<div className="muted" style={{ marginTop: 4 }}>
                          Managed by Data Sources for this project.
                        </div>) : null}
                      {showStepErrors.inputs && inputErrors.hifiraw_root ? (<div className="fieldError">Required for raw entry.</div>) : null}
                    </div>
                  </div>
                </div>
              </div>

            {alignedCatalogItems.length ? (<div className="infoBox" style={{ marginTop: 12 }}>
                <div className="infoBoxTitle">Catalog samples</div>
                <div className="muted" style={{ marginTop: 6 }}>
                  Select samples to populate the table below (paths are filled from catalog.json).
                </div>
                <div className="catalogList">
                  {alignedCatalogItems.map((item) => {
                        const checked = catalogSelection.includes(item.sample_id);
                        return (<label key={item.sample_id} className="catalogItem">
                        <input type="checkbox" checked={checked} onChange={(e) => {
                                const next = e.target.checked
                                    ? Array.from(new Set([...catalogSelection, item.sample_id]))
                                    : catalogSelection.filter((id) => id !== item.sample_id);
                                setCatalogSelection(next);
                            }}/>
                        <span style={{ fontFamily: "var(--mono)" }}>{item.sample_id}</span>
                      </label>);
                    })}
                </div>
              </div>) : null}

              <div className="row" style={{ justifyContent: "space-between", marginTop: 16 }}>
                <div>
                  <div className="sectionLabel">Samples</div>
                  <div className="sectionHint" style={{ marginBottom: 0 }}>
                    The authoritative list of samples for this run. Each tissue should have its own BAM file.
                  </div>
                  <div className="muted" style={{ marginTop: 4, fontSize: 12 }}>
                    Current base directory: <span style={{ fontFamily: "var(--mono)" }}>{sampleBaseDir || "(not set)"}</span>
                  </div>
                </div>
                <div className="row">
                  <button className="btn btnPrimary" onClick={addSample}>
                    Add sample
                  </button>
                </div>
              </div>

              <table className="table" style={{ marginTop: 10 }}>
                <thead>
                  <tr>
                    <th>sample_id</th>
                    <th>mouse_id</th>
                    <th>tissue</th>
                    <th>bam_path</th>
                    <th>bai_path</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {cfg.inputs.samples.map((s, i) => (<tr key={i}>
                      <td>
                        <input value={s.sample_id} onChange={(e) => updateSample(i, { sample_id: e.target.value })} className={hasInvalidIdChars(s.sample_id) ? "inputInvalidChars" : undefined}/>
                        {(showStepErrors.inputs && inputErrors.sampleErrors[i]?.sample_id) ? (<div className="fieldError">Required.</div>) : (showStepErrors.inputs && inputErrors.sampleErrors[i]?.invalid_sample_id_chars) ? (<div className="fieldError">Use letters/numbers, may include _ or -, and must start with a letter/number.</div>) : null}
                      </td>
                      <td>
                        <input value={s.mouse_id} onChange={(e) => updateSample(i, { mouse_id: e.target.value })} className={hasInvalidIdChars(s.mouse_id) ? "inputInvalidChars" : undefined}/>
                        {(showStepErrors.inputs && inputErrors.sampleErrors[i]?.mouse_id) ? (<div className="fieldError">Required.</div>) : (showStepErrors.inputs && inputErrors.sampleErrors[i]?.invalid_mouse_id_chars) ? (<div className="fieldError">Use letters/numbers, may include _ or -, and must start with a letter/number.</div>) : null}
                      </td>
                      <td>
                        <input value={s.tissue} onChange={(e) => updateSample(i, { tissue: e.target.value })} className={hasInvalidIdChars(s.tissue) ? "inputInvalidChars" : undefined}/>
                        {(showStepErrors.inputs && inputErrors.sampleErrors[i]?.tissue) ? (<div className="fieldError">Required.</div>) : (showStepErrors.inputs && inputErrors.sampleErrors[i]?.invalid_tissue_chars) ? (<div className="fieldError">Use letters/numbers, may include _ or -, and must start with a letter/number.</div>) : null}
                      </td>
                      <td>
                        <div className="pathRow">
                          <input value={s.bam_path} onChange={(e) => updateSample(i, { bam_path: e.target.value })} placeholder="/path/sample.bam" autoComplete="off" spellCheck={false}/>
                          <button className="btn btnGhost btnMini" type="button" onClick={() => setSampleBrowse({ index: i, kind: "bam" })} disabled={!project?.slug} aria-label="Browse for BAM file">
                            Browse
                          </button>
                        </div>
                        {showStepErrors.inputs && inputErrors.sampleErrors[i]?.bam_path ? (<div className="fieldError">Required.</div>) : null}
                      </td>
                      <td>
                        {isRawEntry ? (<div className="muted" style={{ fontSize: 11 }}>
                            Not required for raw entry.
                          </div>) : (<div className="pathRow">
                            <input value={s.bai_path ?? ""} onChange={(e) => updateSample(i, { bai_path: e.target.value })} placeholder="optional" autoComplete="off" spellCheck={false}/>
                            <button className="btn btnGhost btnMini" type="button" onClick={() => setSampleBrowse({ index: i, kind: "bai" })} disabled={!project?.slug} aria-label="Browse for BAI file">
                              Browse
                            </button>
                          </div>)}
                        {showStepErrors.inputs && inputErrors.sampleErrors[i]?.bai_path ? (<div className="fieldError">Required for aligned entry.</div>) : null}
                      </td>
                      <td>
                        <button className="btn btnDanger" onClick={() => removeSample(i)}>
                          Remove
                        </button>
                      </td>
                    </tr>))}
                  {cfg.inputs.samples.length === 0 ? (<tr>
                      <td colSpan={6} className="muted">
                        No samples yet. Add at least one sample (one BAM per tissue sample).
                      </td>
                    </tr>) : null}
                </tbody>
              </table>
              {showStepErrors.inputs && inputErrors.samples_empty ? (<div className="fieldError">Add at least one sample.</div>) : null}
            </div>) : null}

          {step === "cohort" ? (<div>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>Cohort</div>
                  <div className="muted">Automatically derived from Samples (mouse_id + tissue). Edit Samples to change.</div>
                </div>
              </div>

              <table className="table" style={{ marginTop: 10 }}>
                <thead>
                  <tr>
                    <th>mouse_id</th>
                    <th>tissues (comma-separated)</th>
                  </tr>
                </thead>
                <tbody>
                  {cfg.cohort.mice.map((m, i) => (<tr key={i}>
                      <td>
                        <input value={m.mouse_id} readOnly/>
                      </td>
                      <td>
                        <input value={m.tissues.join(",")} readOnly/>
                      </td>
                    </tr>))}
                  {cfg.cohort.mice.length === 0 ? (<tr>
                      <td colSpan={2} className="muted">
                        No cohort yet. Add samples with mouse_id + tissue in Step 2.
                      </td>
                    </tr>) : null}
                </tbody>
              </table>

              <div style={{ marginTop: 16 }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>Pedigree</div>
                  <div className="muted">Enter mouse_id values from the Cohort table above (child, mother, father). Add a relationship to enable pedigree.</div>
                </div>
                <div className="muted" style={{ marginTop: 6 }}>
                  Required only when compare.pedigree_classify is enabled in Modules.
                </div>
                {showStepErrors.cohort && pedigreeRequired && cfg.cohort.pedigree.relationships.length === 0 ? (<div className="fieldError">Add at least one pedigree relationship for compare.pedigree_classify.</div>) : null}
                {showStepErrors.cohort && pedigreeLayoutErrors.length > 0 ? (<div className="fieldError">{pedigreeLayoutErrors[0]}</div>) : null}

                <table className="table" style={{ marginTop: 10 }}>
                  <thead>
                    <tr>
                      <th>child</th>
                      <th>mother</th>
                      <th>father</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {cfg.cohort.pedigree.relationships.map((r, i) => (<tr key={i}>
                        <td>
                          <input value={r.child} onChange={(e) => {
                        const rels = cfg.cohort.pedigree.relationships.map((x, j) => (j === i ? { ...x, child: e.target.value } : x));
                        setField("cohort.pedigree.relationships", rels);
                    }}/>
                        </td>
                        <td>
                          <input value={r.mother} onChange={(e) => {
                        const rels = cfg.cohort.pedigree.relationships.map((x, j) => (j === i ? { ...x, mother: e.target.value } : x));
                        setField("cohort.pedigree.relationships", rels);
                    }}/>
                        </td>
                        <td>
                          <input value={r.father} onChange={(e) => {
                        const rels = cfg.cohort.pedigree.relationships.map((x, j) => (j === i ? { ...x, father: e.target.value } : x));
                        setField("cohort.pedigree.relationships", rels);
                    }}/>
                        </td>
                        <td>
                          <button className="btn btnDanger" type="button" onClick={() => {
                        const rels = cfg.cohort.pedigree.relationships.filter((_x, j) => j !== i);
                        setFields([
                            ["cohort.pedigree.relationships", rels],
                            ["cohort.pedigree.enabled", rels.length > 0],
                        ]);
                    }}>
                            Remove
                          </button>
                        </td>
                      </tr>))}
                    <tr>
                      <td colSpan={4}>
                        <button className="btn" type="button" onClick={() => {
                    const rels = [
                        ...cfg.cohort.pedigree.relationships,
                        { child: "", mother: "", father: "" },
                    ];
                    setFields([
                        ["cohort.pedigree.relationships", rels],
                        ["cohort.pedigree.enabled", true],
                    ]);
                }}>
                          Add relationship
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>) : null}

          {step === "modules" ? (<div style={{ display: "grid", gap: 12 }}>
              <div className="moduleGrid">
                {(Object.keys(cfg.modules) as ModuleKey[]).map((k) => {
                    const v = cfg.modules[k];
                    if (!v || typeof v !== "object")
                        return null;
                    const enabled = Boolean((v as any).enabled);
                    const meta = moduleMeta[k] ?? { scope: "sample", desc: "" };
                    const hasCaller = "caller" in v || "callers" in v;
                    const hasTool = "tool" in v;
                    const hasAligner = "aligner" in v;
                    const hasPreset = "preset" in v;
                    const hasModel = "model" in v;
                    const disabled = !enabled;
                    const svCallersRaw = k === "sv"
                        ? Array.isArray((v as any).callers)
                            ? ((v as any).callers as string[])
                            : (v as any).caller
                                ? [String((v as any).caller)]
                                : []
                        : [];
                    const svCallers = (svCallersRaw.filter((c) => c === "pbsv")).length
                        ? svCallersRaw.filter((c) => c === "pbsv")
                        : ["pbsv"];
                    const trCatalogMissing = k === "tr" && enabled && !String((v as any).catalog_path ?? "").trim();
                    const mtdnaReferenceMissing = k === "mtdna" && enabled && !String((v as any).reference_fa_path ?? "").trim();
                    const compareLocked = false;
                    const entryLocked = (k === "align" && (cfg.inputs.entry_mode === "raw_hifi" || cfg.inputs.entry_mode === "aligned_bam")) ||
                        compareLocked;
                    const lockNote = compareLocked
                        ? "Comparison requires eligible samples for the selected compare mode."
                        : k === "align"
                            ? cfg.inputs.entry_mode === "raw_hifi"
                                ? "Locked on because entry_mode=raw_hifi"
                                : "Locked off because entry_mode=aligned_bam"
                            : "";
                    return (<div key={k} className="moduleCard">
                      <div className="moduleHeader">
                        <div>
                          <div className="moduleTitle">{moduleLabels[k] ?? k}</div>
                          <div className="moduleDesc">{meta.desc}</div>
                          {entryLocked ? (<div className="muted" style={{ marginTop: 6 }}>
                              {lockNote}
                            </div>) : null}
                        </div>

                        <label className="switch" title="Enable/disable module">
                          <input type="checkbox" checked={enabled} onChange={(e) => handleModuleToggle(k, e.target.checked)} disabled={entryLocked}/>
                          <span className="switchTrack">
                            <span className="switchThumb"/>
                          </span>
                        </label>
                      </div>

                      <div className="moduleBody" style={{ opacity: disabled ? 0.65 : 1 }}>
                        {hasCaller ? (k === "sv" ? (<div className="miniRow">
                              <label>Callers</label>
                              <div className="svCallerList">
                                {["pbsv"].map((caller) => {
                                const checked = svCallers.includes(caller);
                                return (<label key={caller} className="svCallerOption">
                                      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => {
                                        const next = e.target.checked
                                            ? Array.from(new Set([...svCallers, caller]))
                                            : svCallers.filter((c) => c !== caller);
                                        setField(`modules.${k}.callers`, next.length ? next : ["pbsv"]);
                                    }}/>
                                      <span>{caller}</span>
                                    </label>);
                            })}
                              </div>
                            </div>) : (<div className="miniRow">
                              <label>Caller</label>
                              <select value={String((v as any).caller)} onChange={(e) => setField(`modules.${k}.caller`, e.target.value)} disabled={disabled}>
                                {k === "snv" ? (<>
                                    <option value="deepvariant">deepvariant</option>
                                  </>) : k === "cnv" ? (<option value="hificnv">hificnv</option>) : k === "tr" ? (<option value="trgt">trgt</option>) : (<option value={String((v as any).caller)}>{String((v as any).caller)}</option>)}
                              </select>
                            </div>)) : null}

                        {hasTool ? (<div className="miniRow">
                            <label>Tool</label>
                            <select value={String((v as any).tool)} onChange={(e) => setField(`modules.${k}.tool`, e.target.value)} disabled={disabled}>
                              {k === "phasing" ? <option value="hiphase">hiphase</option> : null}
                              {k === "methylation" ? <option value="modkit">modkit</option> : null}
                              {k === "mtdna" ? <option value="mito">mito</option> : null}
                            </select>
                          </div>) : null}

                        {hasAligner ? (<div className="miniRow">
                            <label>Aligner</label>
                            <select value={String((v as any).aligner)} onChange={(e) => setField(`modules.${k}.aligner`, e.target.value)} disabled={disabled}>
                              <option value="pbmm2">pbmm2</option>
                            </select>
                          </div>) : null}

                        {hasPreset ? (<div className="miniRow">
                            <label>Preset</label>
                            <input value={String((v as any).preset ?? "")} onChange={(e) => setField(`modules.${k}.preset`, e.target.value)} disabled={disabled}/>
                          </div>) : null}

                        {hasModel ? (<div className="miniRow">
                            <label>Model</label>
                            <input value={String((v as any).model ?? "")} onChange={(e) => setField(`modules.${k}.model`, e.target.value)} disabled={disabled}/>
                          </div>) : null}

                        {k === "snv" && enabled ? (<div className="miniRow">
                            <label>Enable GPU Acceleration (DeepVariant)</label>
                            <select value={String(Boolean((v as any).use_gpu))} onChange={(e) => setField("modules.snv.use_gpu", e.target.value === "true")} disabled={disabled}>
                              <option value="false">false</option>
                              <option value="true">true</option>
                            </select>
                          </div>) : null}

                        {k === "qc" ? (<div className="miniRow">
                            <label>Tools</label>
                            <input value={Array.isArray((v as any).tools) ? (v as any).tools.join(",") : ""} onChange={(e) => setField("modules.qc.tools", e.target.value
                                .split(",")
                                .map((x) => x.trim())
                                .filter(Boolean))} disabled={disabled} placeholder="samtools_stats,mosdepth"/>
                          </div>) : null}

                        {k === "tr" ? (<div className="miniRow">
                            <label>
                              <span className="labelRow">
                                Catalog Path
                                {enabled ? <span className="requiredMark">*</span> : null}
                              </span>
                            </label>
                            <div className="pathRow">
                              <input value={String((v as any).catalog_path ?? "")} onChange={(e) => setField(`modules.tr.catalog_path`, e.target.value)} disabled={disabled} placeholder="/path/to/tr_catalog.bed"/>
                              <button className="btn btnGhost btnMini" type="button" onClick={() => setBrowseTarget("tr_catalog")} disabled={disabled || !project?.slug}>
                                Browse
                              </button>
                            </div>
                            {trCatalogMissing ? <div className="fieldError">Required when TR module is enabled.</div> : null}
                          </div>) : null}

                        {k === "mtdna" ? (<div className="miniRow">
                            <label>
                              <span className="labelRow">
                                Mitochondrial Reference (.fa / .fasta)
                                {enabled ? <span className="requiredMark">*</span> : null}
                              </span>
                            </label>
                            <div className="pathRow">
                              <input value={String((v as any).reference_fa_path ?? "")} onChange={(e) => setField(`modules.mtdna.reference_fa_path`, e.target.value)} disabled={disabled} placeholder="/path/to/mito_reference.fa"/>
                              <button className="btn btnGhost btnMini" type="button" onClick={() => setBrowseTarget("mtdna_reference")} disabled={disabled || !project?.slug}>
                                Browse
                              </button>
                            </div>
                            {mtdnaReferenceMissing ? <div className="fieldError">Required when mtDNA module is enabled.</div> : null}
                          </div>) : null}

                        {k === "compare" ? (<div style={{ display: "grid", gap: 8 }}>
                            <div className="miniRow">
                              <label>within_mouse</label>
                              <select value={String(Boolean((v as any).within_mouse))} onChange={(e) => setField("modules.compare.within_mouse", e.target.value === "true")} disabled={disabled}>
                                <option value="true">true</option>
                                <option value="false">false</option>
                              </select>
                            </div>
                            <div className="miniRow">
                              <label>pedigree_classify</label>
                              <select value={String(Boolean((v as any).pedigree_classify))} onChange={(e) => setField("modules.compare.pedigree_classify", e.target.value === "true")} disabled={disabled}>
                                <option value="false">false</option>
                                <option value="true">true</option>
                              </select>
                            </div>
                            <div className="muted" style={{ marginTop: -2 }}>
                              pedigree_classify requires at least one pedigree relationship (child, mother, father).
                            </div>
                            <div className="muted" style={{ marginTop: -2 }}>
                              Pedigree comparison requires one sample per mouse per tissue for each matched trio unit.
                            </div>
                            {compareNotice ? <div className="fieldError">{compareNotice}</div> : null}
                            {pedigreeLayoutErrors.length > 0 ? <div className="fieldError">{pedigreeLayoutErrors[0]}</div> : null}
                          </div>) : null}

                        <details>
                          <summary className="muted" style={{ cursor: "pointer" }}>
                            Advanced flags
                          </summary>
                          <input value={String((v as any).advanced_flags ?? "")} onChange={(e) => setField(`modules.${k}.advanced_flags`, e.target.value)} placeholder="extra CLI flags" disabled={disabled} style={{ marginTop: 8 }}/>
                        </details>
                      </div>
                    </div>);
                })}
              </div>

              
            </div>) : null}

          {step === "review" ? (<div>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>Review</div>
                  <div className="muted">Confirm the plan, then click Start run. Progress and outputs open in a window.</div>
                </div>
                {showAdvanced ? (<div className="row">
                    <button className="btn" onClick={refreshYaml}>
                      Refresh YAML
                    </button>
                    <button className="btn btnPrimary" onClick={downloadYaml} disabled={!yaml}>
                      Download YAML
                    </button>
                  </div>) : null}
              </div>
              {validate && !validate.ok ? (<div style={{ marginTop: 10 }}>
                  <div style={{ color: "rgba(255,93,93,0.95)", fontWeight: 600, fontSize: 13 }}>Validation errors</div>
                  <ul className="muted">
                    {validate.errors.map((e, i) => (<li key={i}>{e}</li>))}
                  </ul>
                </div>) : null}
              {validate && validate.ok ? (<div style={{ marginTop: 10 }}>
                  <span className="pill pillOk">Looks good</span>
                </div>) : null}
              {errText ? (<div style={{ marginTop: 10, color: "rgba(255,93,93,0.95)", fontSize: 12, whiteSpace: "pre-wrap" }}>
                  <div style={{ fontSize: 11, marginBottom: 4 }}>
                    Most recent attempt {lastErrorAt ? `• Failed at ${formatLocalTimestamp(lastErrorAt)}` : ""}
                  </div>
                  {errText}
                  {lastErrorDetails ? (<details style={{ marginTop: 6 }}>
                      <summary style={{ cursor: "pointer" }}>Show details</summary>
                      <div className="muted" style={{ marginTop: 4 }}>
                        {lastErrorDetails.status ? `HTTP ${lastErrorDetails.status}` : "HTTP error"}
                        {lastErrorDetails.url ? ` • ${lastErrorDetails.url}` : ""}
                      </div>
                      <div className="code" style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>
                        {typeof lastErrorDetails.detail === "string"
                            ? lastErrorDetails.detail
                            : JSON.stringify(lastErrorDetails.detail ?? {}, null, 2)}
                      </div>
                    </details>) : null}
                </div>) : null}

              <table className="table" style={{ marginTop: 12 }}>
                <thead>
                  <tr>
                    <th style={{ width: 180 }}>Field</th>
                    <th>Value</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.map((r) => (<tr key={r.label}>
                      <td style={{ color: "var(--muted)", fontWeight: 600 }}>{r.label}</td>
                      <td style={{ fontFamily: r.label === "Output root" ? "var(--mono)" : undefined }}>{r.value}</td>
                    </tr>))}
                </tbody>
              </table>

              {showAdvanced ? (<div style={{ marginTop: 14 }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>Advanced: generated run_config.yaml</div>
                  <div className="muted" style={{ marginTop: 6 }}>
                    This is the pipeline contract file (useful for debugging/reproducibility).
                  </div>
                  <div className="code" style={{ marginTop: 10 }}>
                    {yaml ||
                        "Start the backend (uvicorn) and set VITE_API_BASE_URL if needed to generate YAML here."}
                  </div>
                </div>) : null}
            </div>) : null}
            </>) : null}
        </div>
      </section>

      {runModalOpen ? (<div className="modalOverlay" role="dialog" aria-modal="true" aria-label="Run progress" onMouseDown={(e) => {
                if (e.target === e.currentTarget)
                    closeRunModal();
            }} style={{ alignItems: "center", justifyContent: "center" }}>
          <div className="runProgressLayout">
          <div className="modalDialog runProgressProgressPanel" onMouseDown={(e) => e.stopPropagation()} style={{ margin: 0 }}>
            <div className="modalHeader">
              <div>
                <div className="modalTitle">{runStatus === "done" ? "Run complete" : runStatus === "running" ? "Running…" : "Run"}</div>
                <div className="muted" style={{ marginTop: 2 }}>
                  {runInfo ? (<span>
                      run_id <span style={{ fontFamily: "var(--mono)" }}>{runInfo.run_id}</span>
                      {runStatus === "running" && (() => {
                    const eta = formatTimeRemaining(runState?.estimated_seconds_remaining);
                    return eta ? <><span style={{ marginLeft: 6 }}>·</span> <span>{eta}</span></> : null;
                })()}
                    </span>) : ("Preparing run folder…")}
                </div>
              </div>
              <div className="row" style={{ gap: 8 }}>
                {runStatus === "done" ? (<button className="btn btnPrimary" type="button" onClick={openResultsView}>
                    View results
                  </button>) : null}
                {(runStatus === "running" || runStatus === "error") ? (<button className="btn btnMini killBtnHover" type="button" onClick={() => setKillConfirmOpen(true)} disabled={killBusy} style={{ background: "rgba(255,93,93,0.95)", color: "#fff", borderColor: "rgba(255,93,93,0.95)", padding: "4px 8px", fontSize: 11 }}>
                    {killBusy ? "Cleaning up…" : isInitializing ? "Cancel" : "Kill"}
                  </button>) : null}
                <button className="btn btnGhost" type="button" onClick={closeRunModal} aria-label="Close progress modal">
                  ×
                </button>
              </div>
            </div>

            <div className="modalBody">
              <div style={{ fontWeight: 700, fontSize: 13 }}>Progress</div>
              <div className="muted" style={{ marginTop: 4 }}>
                Live progress from backend run state.
              </div>
              {errText ? (<div style={{ marginTop: 10, color: "rgba(255,93,93,0.95)", fontSize: 12, whiteSpace: "pre-wrap" }}>
                  <div style={{ fontSize: 11, marginBottom: 4 }}>
                    Most recent attempt {lastErrorAt ? `• Failed at ${formatLocalTimestamp(lastErrorAt)}` : ""}
                  </div>
                  {errText}
                  {lastErrorDetails ? (<details style={{ marginTop: 6 }}>
                      <summary style={{ cursor: "pointer" }}>Show details</summary>
                      <div className="muted" style={{ marginTop: 4 }}>
                        {lastErrorDetails.status ? `HTTP ${lastErrorDetails.status}` : "HTTP error"}
                        {lastErrorDetails.url ? ` • ${lastErrorDetails.url}` : ""}
                      </div>
                      <div className="code" style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>
                        {typeof lastErrorDetails.detail === "string"
                        ? lastErrorDetails.detail
                        : JSON.stringify(lastErrorDetails.detail ?? {}, null, 2)}
                      </div>
                    </details>) : null}
                </div>) : null}

              <div style={{ display: "grid", gap: 10, marginTop: 10 }}>
                {moduleProgress.map((m) => (<div key={m.key} style={{ border: "1px solid var(--stroke)", borderRadius: 12, padding: 12 }}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{m.label}</div>
                      <span className={[
                    "statusTag",
                    m.status === "pending" ? "statusTagPending" : "",
                    m.status === "running" ? "statusTagRunning" : "",
                    m.status === "done" ? "statusTagDone" : "",
                    m.status === "skipped" ? "statusTagSkipped" : "",
                    m.status === "error" ? "statusTagError" : "",
                ].join(" ")}>
                        {m.status}
                      </span>
                    </div>
                    <div className="progressTrack" style={{ marginTop: 10 }}>
                      <div className="progressFill" style={{ width: `${m.pct}%` }}/>
                    </div>
                    <div className="muted" style={{ marginTop: 6 }}>
                      {m.pct}%
                    </div>
                  </div>))}
                {moduleProgress.length === 0 ? <div className="muted">No modules enabled (enable at least one module).</div> : null}
              </div>
            </div>
          </div>
          <div className="runProgressRightColumn">
          <div className="modalDialog" onMouseDown={(e) => e.stopPropagation()} style={{
                width: "100%",
                margin: 0,
                maxHeight: "min(80vh, 560px)",
                overflow: "auto",
            }}>
            <div className="modalBody" style={{ padding: 12 }}>
              {containerStats.length > 0 ? (<>
                  <div style={{ fontWeight: 600, fontSize: 12, marginBottom: 8 }}>Live Docker containers</div>
                  <div style={{ overflowX: "auto" }}>
                    <table style={{ width: "100%", fontSize: 11, borderCollapse: "collapse", tableLayout: "fixed" }}>
                      <colgroup>
                        <col style={{ width: "auto" }}/>
                        <col style={{ width: "6em" }}/>
                        <col style={{ width: "8em" }}/>
                        <col style={{ width: "9em" }}/>
                      </colgroup>
                      <thead>
                        <tr style={{ borderBottom: "1px solid var(--stroke)" }}>
                          <th style={{ textAlign: "left", padding: "4px 8px" }}>Name</th>
                          <th style={{ textAlign: "right", padding: "4px 14px" }}>CPU</th>
                          <th style={{ textAlign: "right", padding: "4px 14px" }}>Mem</th>
                          <th style={{ textAlign: "right", padding: "4px 14px" }}>Uptime</th>
                        </tr>
                      </thead>
                      <tbody>
                        {[...containerStats]
                    .sort((a, b) => a.id.localeCompare(b.id))
                    .map((c) => (<tr key={c.id} style={{ borderBottom: "1px solid var(--stroke)" }}>
                              <td style={{ padding: "4px 8px", overflow: "hidden", textOverflow: "ellipsis" }} title={c.name || c.id}>{c.name || c.id.slice(0, 12)}</td>
                              <td style={{ textAlign: "right", padding: "4px 14px", fontVariantNumeric: "tabular-nums" }}>{c.cpu_percent}</td>
                              <td style={{ textAlign: "right", padding: "4px 14px", fontVariantNumeric: "tabular-nums" }}>{c.mem_usage}</td>
                              <td style={{ textAlign: "right", padding: "4px 14px", fontVariantNumeric: "tabular-nums" }}>{c.uptime || "—"}</td>
                            </tr>))}
                      </tbody>
                    </table>
                  </div>
                  {systemVitals && (<div style={{ marginTop: 10 }}>
                      <div style={{ fontWeight: 600, fontSize: 11, marginBottom: 6 }}>System Vitals</div>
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
                </>) : null}
              {runStatus === "running" && systemVitals && containerStats.length === 0 ? (<div>
                  <div style={{ fontWeight: 600, fontSize: 11, marginBottom: 6 }}>System Vitals</div>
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
                </div>) : null}
            </div>
          </div>
          <div className="modalDialog" onMouseDown={(e) => e.stopPropagation()} style={{ width: "100%", margin: 0, maxHeight: "min(60vh, 420px)", overflow: "auto" }}>
            <div className="modalBody" style={{ padding: 12 }}>
              <div style={{ fontWeight: 700, fontSize: 13 }}>Run logs</div>
              <div className="muted" style={{ marginTop: 4 }}>
                Frontend events and backend log tail.
              </div>
              <div className="code" style={{ marginTop: 8, maxHeight: 140 }}>
                {eventLog.length
                ? eventLog
                    .map((e) => `${formatLocalTimestamp(e.ts)} • ${e.event}${e.details ? ` • ${JSON.stringify(e.details)}` : ""}`)
                    .join("\n")
                : "No events yet."}
              </div>
              <div style={{ marginTop: 12 }}>
                <div style={{ fontWeight: 600, fontSize: 12 }}>Backend / pipeline log tail</div>
                <div className="row" style={{ marginTop: 6, justifyContent: "space-between" }}>
                  <div className="muted" style={{ fontSize: 11 }}>
                    Last updated: {logLastUpdated ? formatLocalTimestamp(logLastUpdated) : "—"}
                  </div>
                  <div className="row">
                    <div className="row">
                      <button className={["btn btnGhost btnMini", logView === "merged" ? "btnSecondary" : ""].join(" ")} type="button" onClick={() => {
                setLogView("merged");
                void refreshRunLogs(undefined, "merged");
            }}>
                        All logs
                      </button>
                      <button className={["btn btnGhost btnMini", logView === "file" ? "btnSecondary" : ""].join(" ")} type="button" onClick={() => {
                setLogView("file");
                void refreshRunLogs(selectedLog?.rel, "file");
            }}>
                        Single file
                      </button>
                    </div>
                    <select value={selectedLog?.rel || ""} style={{ display: logView === "file" ? "block" : "none", width: 220 }} onChange={(e) => {
                const rel = e.target.value;
                const sel = logSources.find((s) => s.rel === rel) || null;
                setSelectedLog(sel);
                void refreshRunLogs(rel || undefined, "file");
            }}>
                      <option value="">Select log…</option>
                      {logSources.map((s) => (<option key={s.rel} value={s.rel}>
                          {s.label}
                        </option>))}
                    </select>
                    <button className="btn btnGhost btnMini" type="button" onClick={() => navigator.clipboard?.writeText(logView === "merged" ? mergedTail || "" : logTail || "")} disabled={logView === "merged" ? !mergedTail : !logTail}>
                      Copy
                    </button>
                  </div>
                </div>
                {logHasNew ? (<div className="row" style={{ marginTop: 6, justifyContent: "space-between" }}>
                    <div className="muted" style={{ fontSize: 11 }}>
                      New logs available.
                    </div>
                    <button className="btn btnGhost btnMini" type="button" onClick={scrollLogsToBottom}>
                      Jump to latest
                    </button>
                  </div>) : null}
                {backendLastError ? (<div className="fieldError" style={{ marginTop: 6 }}>
                    {backendLastError.stage}: {backendLastError.message}
                  </div>) : null}
                <div className="muted" style={{ marginTop: 6, fontSize: 11 }}>
                  All logs shows tails of the most relevant files (errors first). Use Single file to drill in.
                </div>
                <div className="code" ref={logTailRef} onScroll={() => {
                const el = logTailRef.current;
                if (!el)
                    return;
                const nearBottom = isNearLogBottom(el);
                logStickRef.current = nearBottom;
                if (nearBottom)
                    setLogHasNew(false);
            }} style={{ marginTop: 6, maxHeight: 180, whiteSpace: "pre-wrap", overflowY: "auto" }}>
                  {logView === "merged" ? mergedTail || "No log data available yet." : logTail || "No log data available yet."}
                </div>
              </div>
            </div>
          </div>
          </div>
        </div>
        </div>) : null}

      {killConfirmOpen ? (<div className="modalOverlay" role="dialog" aria-modal="true" aria-label="Confirm delete run">
          <div className="modalDialog" onMouseDown={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div className="modalHeader">
              <div>
                <div className="modalTitle">Kill run?</div>
                <div className="muted" style={{ marginTop: 2 }}>
                  This will stop the run and permanently remove its folder.
                </div>
              </div>
              <div className="row">
                <button className="btn btnGhost" type="button" onClick={() => setKillConfirmOpen(false)} disabled={killBusy}>
                  Cancel
                </button>
                <button className="btn" type="button" onClick={handleKillRunConfirmed} disabled={killBusy} style={{ background: "rgba(255,93,93,0.95)", color: "#fff", borderColor: "rgba(255,93,93,0.95)" }}>
                  {killBusy ? "Killing…" : isInitializing ? "Cancel" : "Kill"}
                </button>
              </div>
            </div>
          </div>
        </div>) : null}

      {yamlModalOpen ? (<div className="modalOverlay" role="dialog" aria-modal="true" aria-label="run_config.yaml" onMouseDown={(e) => {
                if (e.target === e.currentTarget)
                    closeYamlModal();
            }}>
          <div className="modalDialog" onMouseDown={(e) => e.stopPropagation()}>
            <div className="modalHeader">
              <div>
                <div className="modalTitle">run_config.yaml</div>
                <div className="muted" style={{ marginTop: 2 }}>
                  {runInfo ? (<span>
                      Source: <span style={{ fontFamily: "var(--mono)" }}>{runInfo.run_dir}/run_config.yaml</span>
                    </span>) : ("Source: generated from current configuration")}
                </div>
              </div>
              <div className="row">
                <button className="btn" type="button" onClick={closeYamlModal}>
                  Close
                </button>
              </div>
            </div>
            <div className="modalBody">
              <div className="code" style={{ whiteSpace: "pre-wrap" }}>
                {yamlModalText || ""}
              </div>
            </div>
          </div>
        </div>) : null}

      {artifactModalOpen ? (<div className="modalOverlay" role="dialog" aria-modal="true" aria-label={artifactModalTitle} onMouseDown={(e) => {
                if (e.target === e.currentTarget)
                    closeArtifactModal();
            }}>
          <div className="modalDialog" onMouseDown={(e) => e.stopPropagation()}>
            <div className="modalHeader">
              <div>
                <div className="modalTitle">{artifactModalTitle}</div>
                <div className="muted" style={{ marginTop: 2 }}>
                  Source: <span style={{ fontFamily: "var(--mono)" }}>{runInfo?.run_dir ?? "(not set)"}</span>
                </div>
              </div>
              <div className="row">
                <button className="btn" type="button" onClick={closeArtifactModal}>
                  Close
                </button>
              </div>
            </div>
            <div className="modalBody">
              <div className="code" style={{ whiteSpace: "pre-wrap" }}>
                {artifactModalText || ""}
              </div>
            </div>
          </div>
        </div>) : null}
    </div>);
}
