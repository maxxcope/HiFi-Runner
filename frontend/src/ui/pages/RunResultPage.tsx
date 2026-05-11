import React, { useEffect, useMemo, useState } from "react";
import type { Sample } from "../../domain/types";
import type { PedigreeCompareModuleSummary, PedigreeCompareUnitSummary, ReadRunSummaryResult, } from "../../domain/api";
import { getRunArtifactUrl, readRunManifest, readRunPlotsIndex, readRunState, readRunSummary, readTaskGraph, } from "../../domain/api";
import { ModuleArtifactFiles } from "../components/ModuleArtifactFiles";
import { useProjectHeaderOverride } from "../components/ProjectShell";
type RunSummary = ReadRunSummaryResult["summary"];
type SampleMetrics = {
    align?: {
        mapped_pct: number;
        mean_depth: number;
    };
    qc?: {
        mean_cov: number | null;
        pct_20x: number | null;
        reads_m: number | null;
        pct_q20: number | null;
        dup_pct: number | null;
        mean_read_kb: number | null;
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
        switch_err_pct?: number | null;
        n50?: number;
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
type PedigreeModuleKey = "snv" | "sv" | "cnv" | "tr" | "methylation" | "mtdna";
const PEDIGREE_MODULE_ORDER: PedigreeModuleKey[] = ["snv", "sv", "cnv", "tr", "methylation", "mtdna"];
const PEDIGREE_MODULE_TITLES: Record<PedigreeModuleKey, string> = {
    snv: "SNV",
    sv: "SV",
    cnv: "CNV",
    tr: "TRGT",
    methylation: "Methylation",
    mtdna: "mtDNA",
};
const PEDIGREE_MODULE_SUBTITLES: Partial<Record<PedigreeModuleKey, string>> = {
    snv: "Child variant partition across parents",
    sv: "Child structural variant partition across parents",
    cnv: "Child CNV partition across parents",
    tr: "Trio callable-locus comparison",
    methylation: "Shared callable CpG sites and child-parent differences",
    mtdna: "Child mtDNA variant partition across parents",
};
const PEDIGREE_STATUS_LABELS: Record<string, string> = {
    ok: "OK",
    partial: "Partial",
    no_artifacts: "No artifacts",
    unsupported: "Unsupported",
};
type PedigreeMetricSpec = {
    key: string;
    label: string;
};
const PEDIGREE_METRIC_SPECS: Record<PedigreeModuleKey, PedigreeMetricSpec[]> = {
    snv: [
        { key: "child_basis_total", label: "Child basis total" },
        { key: "present_in_both_parents", label: "Present in both parents" },
        { key: "present_in_mother_only", label: "Present in mother only" },
        { key: "present_in_father_only", label: "Present in father only" },
        { key: "absent_in_parents", label: "Absent in parent callsets" },
    ],
    sv: [
        { key: "child_basis_total", label: "Child basis total" },
        { key: "shared_with_both_parents", label: "Shared with both parents" },
        { key: "shared_with_mother_only", label: "Shared with mother only" },
        { key: "shared_with_father_only", label: "Shared with father only" },
        { key: "child_only", label: "Child-only under compare rule" },
    ],
    cnv: [
        { key: "child_basis_total", label: "Child basis total" },
        { key: "shared_with_both_parents", label: "Shared with both parents" },
        { key: "shared_with_mother_only", label: "Shared with mother only" },
        { key: "shared_with_father_only", label: "Shared with father only" },
        { key: "child_only", label: "Child-only under compare rule" },
    ],
    tr: [
        { key: "child_matches_both", label: "Child matches both parents" },
        { key: "child_matches_mother_only", label: "Child matches mother only" },
        { key: "child_matches_father_only", label: "Child matches father only" },
        { key: "child_differs_from_both", label: "Child differs from both" },
        { key: "trio_comparable_loci", label: "Trio-comparable callable loci" },
        { key: "callable_union_loci", label: "Callable loci in union across trio" },
        { key: "noncomparable_or_partial", label: "Not comparable across trio" },
    ],
    methylation: [
        { key: "shared_callable_sites", label: "Shared callable sites" },
        { key: "child_vs_mother_differential_sites", label: "Differential: child vs mother" },
        { key: "child_vs_father_differential_sites", label: "Differential: child vs father" },
        { key: "callable_union_sites", label: "Callable CpG sites in union across trio" },
        { key: "incomplete_or_nonshared_callability", label: "Not jointly callable across trio" },
    ],
    mtdna: [
        { key: "child_basis_total", label: "Child basis total" },
        { key: "shared_with_both_parents", label: "Shared with both parents" },
        { key: "shared_with_mother_only", label: "Shared with mother only" },
        { key: "shared_with_father_only", label: "Shared with father only" },
        { key: "child_only", label: "Child-only" },
    ],
};
const PEDIGREE_MODULE_CONTEXT_CALLOUTS: Partial<Record<PedigreeModuleKey, string>> = {
    tr: "Trio matching outcomes use callable loci present in all three samples (trio intersection). Not comparable across trio is based on callable-locus union minus trio intersection, and that union can exceed any one sample when callable sets differ.",
    methylation: "Shared callable and differential counts use CpG sites jointly callable across child, mother, and father (trio intersection). Not jointly callable across trio reflects callable-site union minus shared callable sites and is not on the same denominator as single-sample CpG totals.",
};
const ZERO_SAMPLE_METRICS: SampleMetrics = {
    align: { mapped_pct: 0, mean_depth: 0 },
    qc: { mean_cov: null, pct_20x: null, reads_m: null, pct_q20: null, dup_pct: null, mean_read_kb: null },
    snv: { snvs: 0, indels: 0, ts_tv: 0, het: 0, hom: 0, gq50: 0 },
    sv: { del: 0, ins: 0, inv: 0, dup: 0, bnd: 0 },
    cnv: { segments: 0, gains: 0, losses: 0, mb_affected: 0 },
    tr: { loci: 0, expansions: 0, contractions: 0 },
    methylation: { cpg_methylation_pct: null, cpg_sites_m: null },
    mtdna: { het_variants: 0, max_het_pct: 0, mean_depth: 0 },
    phasing: { phased_pct: 0, n_blocks: 0, switch_err_pct: null },
};
function fmtPct(x: number): string {
    return `${Math.round(x * 100)}%`;
}
function fmtPctOrDash(x: number | null | undefined): string {
    return typeof x === "number" ? fmtPct(x) : "—";
}
function fmtNumOrDash(x: number | null | undefined): string | number {
    return typeof x === "number" ? x : "—";
}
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
                mean_cov: sm.qc.mean_cov ?? null,
                pct_20x: sm.qc.pct_20x ?? null,
                reads_m: sm.qc.reads_m ?? null,
                pct_q20: sm.qc.pct_q20 ?? null,
                dup_pct: sm.qc.dup_pct ?? null,
                mean_read_kb: sm.qc.mean_read_kb ?? null,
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
function displayFromManifest(manifest: any): {
    samples: Sample[];
    mice: {
        mouse_id: string;
        tissues: string[];
    }[];
    enabledModuleKeys: string[];
    runMode: string;
    entryMode: string;
    runDescription: string;
    outputRoot: string;
    referenceId: string;
    compareEnabled: boolean;
    compareWithinMouse: boolean;
    comparePedigree: boolean;
    snvCaller: string;
} {
    const samplesRaw = manifest?.samples ?? [];
    const samples: Sample[] = samplesRaw.map((s: any) => ({
        sample_id: s.sample_id ?? "",
        mouse_id: s.mouse_id ?? "",
        tissue: s.tissue ?? "",
        bam_path: s.bam_path ?? "",
        bai_path: s.bai_path,
    }));
    const cohort = manifest?.cohort ?? {};
    let mice = (cohort.mice ?? []).map((m: any) => ({
        mouse_id: m.mouse_id ?? "",
        tissues: Array.isArray(m.tissues) ? m.tissues : [],
    }));
    if (mice.length === 0 && samples.length > 0) {
        const byMouse = new Map<string, Set<string>>();
        for (const s of samples) {
            const mid = (s.mouse_id || "").trim() || "(missing mouse_id)";
            if (!byMouse.has(mid))
                byMouse.set(mid, new Set());
            if (s.tissue)
                byMouse.get(mid)!.add(s.tissue);
        }
        mice = [...byMouse.entries()].map(([mouse_id, t]) => ({
            mouse_id,
            tissues: [...t].sort(),
        })).sort((a, b) => a.mouse_id.localeCompare(b.mouse_id));
    }
    const modules = manifest?.modules ?? {};
    const enabledModuleKeys = Object.keys(modules).filter((k) => (modules[k] && (modules[k] as any).enabled));
    const run = manifest?.run ?? {};
    const runMode = run.mode ?? "";
    const entryMode = run.entry_mode ?? "";
    const runDescription = String(run.description ?? "").trim();
    const outputRoot = run.output_root ?? "";
    const reference = manifest?.reference ?? {};
    const referenceId = reference.reference_id ?? "";
    const compareMod = modules?.compare;
    const compareEnabled = Boolean(compareMod?.enabled);
    const compareWithinMouse = Boolean(compareMod?.within_mouse);
    const comparePedigree = Boolean(compareMod?.pedigree_classify);
    const snvCaller = (modules?.snv as any)?.caller ?? "deepvariant";
    return {
        samples,
        mice,
        enabledModuleKeys,
        runMode,
        entryMode,
        runDescription,
        outputRoot,
        referenceId,
        compareEnabled,
        compareWithinMouse,
        comparePedigree,
        snvCaller,
    };
}
function asNum(v: unknown): number | null {
    return typeof v === "number" && Number.isFinite(v) ? v : null;
}
function fmtInt(v: number | null): string {
    return v == null ? "—" : v.toLocaleString();
}
function isPedigreeModuleKey(v: string): v is PedigreeModuleKey {
    return PEDIGREE_MODULE_ORDER.includes(v as PedigreeModuleKey);
}
function normalizePedigreeModuleStatus(status: unknown): "ok" | "partial" | "no_artifacts" | "unsupported" {
    if (status === "ok" || status === "partial" || status === "no_artifacts" || status === "unsupported")
        return status;
    return "unsupported";
}
function pathLeafStem(path: string): string {
    const leaf = path.trim().split("/").pop() || "";
    return leaf.replace(/\.(bam|cram|sam)$/i, "");
}
function buildPedigreeIdentity(sample: Sample | undefined, fallbackSampleId: string, fallbackMouseId: string): {
    primary: string;
    secondary: string;
} {
    const sampleId = String(sample?.sample_id || fallbackSampleId || "").trim();
    const mouseId = String(sample?.mouse_id || fallbackMouseId || "").trim();
    const fromPath = sample?.bam_path ? pathLeafStem(sample.bam_path) : "";
    const primary = fromPath || sampleId || (mouseId ? `mouse ${mouseId}` : "—");
    const parts: string[] = [];
    if (sampleId && sampleId !== primary)
        parts.push(`sample ${sampleId}`);
    if (mouseId && mouseId !== primary)
        parts.push(`mouse ${mouseId}`);
    return { primary, secondary: parts.join(" · ") };
}
function normalizePedigreeUnitForRender(unit: unknown): PedigreeCompareUnitSummary {
    const u = (unit ?? {}) as Record<string, unknown>;
    const rawModules = u.modules;
    const existingModules = rawModules != null && typeof rawModules === "object" && !Array.isArray(rawModules)
        ? (rawModules as Record<string, unknown>)
        : {};
    const hasCanonicalModules = Object.keys(existingModules).length > 0;
    if (hasCanonicalModules) {
        return u as PedigreeCompareUnitSummary;
    }
    const merged: Record<string, unknown> = { ...existingModules };
    for (const key of PEDIGREE_MODULE_ORDER) {
        const block = u[key];
        if (block != null && typeof block === "object" && !Array.isArray(block)) {
            merged[key] = block;
        }
    }
    if (Object.keys(merged).length === 0) {
        return u as PedigreeCompareUnitSummary;
    }
    const out: Record<string, unknown> = { ...u, modules: merged as PedigreeCompareUnitSummary["modules"] };
    for (const key of PEDIGREE_MODULE_ORDER) {
        delete out[key];
    }
    return out as PedigreeCompareUnitSummary;
}
function pedigreeUnitsFromSummary(runSummary: RunSummary | null): Array<{
    unitId: string;
    unit: PedigreeCompareUnitSummary;
}> {
    const scoped = runSummary?.compare_metrics?.scopes?.pedigree?.units as Record<string, unknown> | undefined;
    if (scoped && typeof scoped === "object" && Object.keys(scoped).length > 0) {
        return Object.entries(scoped).map(([unitId, unit]) => ({
            unitId,
            unit: normalizePedigreeUnitForRender(unit),
        }));
    }
    const direct = runSummary?.compare_metrics?.pedigree;
    if (direct && typeof direct === "object" && Object.keys(direct).length > 0) {
        return Object.entries(direct).map(([unitId, unit]) => ({
            unitId,
            unit: normalizePedigreeUnitForRender(unit),
        }));
    }
    return [];
}
function pedigreeIssueMessagesFromSummary(runSummary: RunSummary | null): string[] {
    const issues = (runSummary?.compare_metrics?.scopes as any)?.pedigree?.issues;
    if (!Array.isArray(issues))
        return [];
    const out: string[] = [];
    for (const raw of issues) {
        const issue = String(raw ?? "").trim();
        if (!issue)
            continue;
        if (issue.startsWith("ambiguous_trio_sample:")) {
            const parts = issue.split(":");
            if (parts.length >= 9) {
                const tissue = parts[5] || "unknown_tissue";
                const roleCounts = parts.slice(6).map((x) => x.split("=")).filter((x) => x.length === 2);
                const offenders = roleCounts.filter(([, cnt]) => Number(cnt) > 1);
                if (offenders.length > 0) {
                    const [role, cnt] = offenders[0];
                    const mouseByRole: Record<string, string> = { child: parts[1], mother: parts[2], father: parts[3] };
                    const mouse = mouseByRole[role] || role;
                    out.push(`Pedigree comparison could not derive a trio for tissue '${tissue}' because ${role} mouse '${mouse}' has ${cnt} samples for that tissue. Pedigree requires exactly one sample per role per tissue.`);
                    continue;
                }
            }
        }
        out.push(issue);
    }
    return out;
}
export function RunResultPage(props: {
    runId: string;
    runDir: string;
    onBack?: () => void;
}) {
    const { runId, runDir, onBack } = props;
    const [runSummary, setRunSummary] = useState<RunSummary | null>(null);
    const [runState, setRunState] = useState<any | null>(null);
    const [manifest, setManifest] = useState<any | null>(null);
    const [loadErr, setLoadErr] = useState<string | null>(null);
    const [artifactModalOpen, setArtifactModalOpen] = useState(false);
    const [artifactModalTitle, setArtifactModalTitle] = useState("");
    const [artifactModalText, setArtifactModalText] = useState("");
    const [plotsRefreshKey] = useState(0);
    const [modulePlotsView, setModulePlotsView] = useState<{
        sampleId: string;
        moduleKey: string;
        moduleLabel: string;
        artifactScope: "all" | "sample" | "cohort" | "run";
    } | null>(null);
    const [hoveredCompareSample, setHoveredCompareSample] = useState<{
        mouseId: string;
        sampleId: string;
    } | null>(null);
    const [compareModal, setCompareModal] = useState<null | {
        mouseId: string;
        moduleKey: "snv" | "sv" | "tr" | "methylation" | "mtdna";
    }>(null);
    const setHeaderOverride = useProjectHeaderOverride()?.setHeaderOverride;
    function NoteIcon(props: {
        label: string;
        lines: string[];
        tone?: "info" | "warning";
        placement?: "above" | "below";
    }) {
        const tone = props.tone ?? "info";
        const placement = props.placement ?? "above";
        return (<span className={`hintWrap cmpNoteIconWrap cmpNoteIconWrap--${placement}`} style={{ marginLeft: 6 }}>
        <button type="button" className="hintBubble" aria-label={props.label} title={props.label} style={{
                borderColor: tone === "warning" ? "rgba(245, 158, 11, 0.35)" : undefined,
                color: tone === "warning" ? "rgba(180, 83, 9, 0.95)" : undefined,
            }}>
          i
        </button>
        <span className="hintText" role="note">
          {props.lines.map((l, idx) => (<span key={idx} style={{ display: "block", marginTop: idx ? 6 : 0 }}>
              {l}
            </span>))}
        </span>
      </span>);
    }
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
    useEffect(() => {
        if (!runDir)
            return;
        let cancelled = false;
        setLoadErr(null);
        Promise.all([
            readRunSummary(runDir),
            readRunManifest(runDir),
            readRunState(runDir),
        ])
            .then(([summaryRes, manifestRes, stateRes]) => {
            if (cancelled)
                return;
            setRunSummary(summaryRes.summary);
            setManifest(manifestRes.manifest);
            setRunState(stateRes.run_state);
        })
            .catch((e) => {
            if (!cancelled)
                setLoadErr(String(e?.message ?? e));
        });
        return () => {
            cancelled = true;
        };
    }, [runDir]);
    const display = useMemo(() => (manifest ? displayFromManifest(manifest) : null), [manifest]);
    async function openArtifactModal(kind: "manifest" | "task_graph") {
        const title = kind === "manifest" ? "run_manifest.json" : "task_graph.json";
        setArtifactModalTitle(title);
        setArtifactModalOpen(true);
        setArtifactModalText("Loading…");
        try {
            if (kind === "manifest") {
                const res = await readRunManifest(runDir);
                setArtifactModalText(JSON.stringify(res.manifest, null, 2));
            }
            else {
                const res = await readTaskGraph(runDir);
                setArtifactModalText(JSON.stringify(res.task_graph, null, 2));
            }
        }
        catch (e) {
            setArtifactModalText(String(e));
        }
    }
    if (loadErr) {
        return (<div className="panel">
        <div className="panelBody">
          <div style={{ color: "rgba(255,93,93,0.95)", marginBottom: 12 }}>{loadErr}</div>
          {onBack ? <button type="button" className="btn btnGhost" onClick={onBack}>Back</button> : null}
        </div>
      </div>);
    }
    if (!display) {
        return (<div className="panel">
        <div className="panelBody">
          <div className="muted">Loading run…</div>
        </div>
      </div>);
    }
    const { samples, mice, enabledModuleKeys, runMode, entryMode, runDescription, outputRoot, referenceId, compareEnabled, compareWithinMouse, comparePedigree, snvCaller, } = display;
    const enabled = new Set(enabledModuleKeys);
    const sampleById = new Map(samples.map((s) => [String(s.sample_id), s]));
    const samplesByMouse = new Map<string, Sample[]>();
    for (const s of samples) {
        const mid = (s.mouse_id || "").trim() || "(missing mouse_id)";
        if (!samplesByMouse.has(mid))
            samplesByMouse.set(mid, []);
        samplesByMouse.get(mid)!.push(s);
    }
    const miceSorted = [...mice].sort((a, b) => a.mouse_id.localeCompare(b.mouse_id));
    const tissuesTotal = miceSorted.reduce((acc, m) => acc + (m.tissues?.length ?? 0), 0);
    function TruncatedPath(props: {
        value: string;
        wrap?: boolean;
    }) {
        const value = props.value || "";
        const cls = props.wrap ? "pathText pathTextWrap" : "pathText";
        return <span className={cls} title={value}>{value}</span>;
    }
    function CopyButton(props: {
        value: string;
    }) {
        return (<button type="button" className="copyBtn" onClick={() => navigator.clipboard?.writeText(props.value)} title="Copy path" aria-label="Copy path">
        Copy
      </button>);
    }
    function ModuleTable(props: {
        title: string;
        subtitle?: string;
        rows: Array<Record<string, any>>;
        columns: Array<{
            key: string;
            label: string;
            mono?: boolean;
            kind?: "text" | "num" | "path";
        }>;
        card?: boolean;
        compact?: boolean;
    }) {
        const hasPath = props.columns.some((c) => c.kind === "path");
        const pathOnly = props.columns.every((c) => c.kind === "path");
        if (hasPath) {
            const pathCols = props.columns.filter((c) => c.kind === "path");
            return (<div className={props.card ? "resultCard resultCardTight" : ""}>
          <div className="resultCardHeader">
            <div className="resultCardTitle">{props.title}</div>
            {props.subtitle ? <div className="muted" style={{ marginTop: 2 }}>{props.subtitle}</div> : null}
          </div>
          <div className="metricsList" style={{ marginTop: 10 }}>
            {props.rows.map((r, idx) => (<div key={idx} className="inputRow">
                {!pathOnly && props.columns.filter((c) => c.kind !== "path").map((c) => (<span key={c.key} className="inputTag" style={{ fontFamily: c.mono ? "var(--mono)" : undefined }}>
                    {String(r[c.key] ?? "")}
                  </span>))}
                {pathCols.map((c) => (<div key={c.key} className="inputPathRow">
                    <TruncatedPath value={String(r[c.key] ?? "")}/>
                    {!pathOnly ? <CopyButton value={String(r[c.key] ?? "")}/> : null}
                  </div>))}
              </div>))}
            {props.rows.length === 0 ? <div className="muted">No data.</div> : null}
          </div>
        </div>);
        }
        const metricsCols = props.compact ? props.columns : props.columns.slice(1);
        const labelKey = props.compact ? null : props.columns[0]?.key;
        return (<div className={props.card ? "resultCard resultCardTight" : ""}>
        <div className="resultCardHeader">
          <div className="resultCardTitle">{props.title}</div>
          {props.subtitle ? <div className="muted" style={{ marginTop: 2 }}>{props.subtitle}</div> : null}
        </div>
        <div className="metricsList" style={{ marginTop: 10 }}>
          {props.rows.map((r, idx) => (<div key={idx} className="metricsRow">
              {!props.compact && labelKey ? <div className="metricsRowLabel">{String(r[labelKey] ?? "")}</div> : null}
              <div className="metricsRowValues">
                {metricsCols.map((c) => (<div key={c.key} className="metricPill">
                    <span className="metricKey">{c.label}</span>
                    <span className="metricVal" style={{ fontFamily: c.mono ? "var(--mono)" : undefined }}>
                      {String(r[c.key] ?? "")}
                    </span>
                  </div>))}
              </div>
            </div>))}
          {props.rows.length === 0 ? <div className="muted">No data.</div> : null}
        </div>
      </div>);
    }
    function ModulePlots(props: {
        runDir: string;
        sampleId: string;
        moduleKey: string;
        refreshKey?: number;
    }) {
        const [index, setIndex] = useState<import("../../domain/api").RunPlotsIndexResult | null | "loading">("loading");
        const [err, setErr] = useState<string | null>(null);
        useEffect(() => {
            if (!props.runDir || !props.sampleId || !props.moduleKey) {
                setIndex(null);
                return;
            }
            let cancelled = false;
            setIndex("loading");
            setErr(null);
            readRunPlotsIndex(props.runDir, props.sampleId, props.moduleKey)
                .then((v) => {
                if (!cancelled)
                    setIndex(v ?? null);
            })
                .catch((e) => {
                if (!cancelled) {
                    setIndex(null);
                    setErr(String(e?.message || e));
                }
            });
            return () => {
                cancelled = true;
            };
        }, [props.runDir, props.sampleId, props.moduleKey, props.refreshKey]);
        if (index === "loading") {
            return <div className="muted" style={{ padding: "12px 0" }}>Loading plots…</div>;
        }
        if (err) {
            return <div className="muted" style={{ padding: "12px 0" }}>Could not load plots.</div>;
        }
        if (!index || !index.plots || index.plots.length === 0) {
            return (<div className="muted" style={{ padding: "12px 0" }}>
          No plots available for this module and sample.
        </div>);
        }
        return (<div className="modulePlotsGrid" style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 16 }}>
        {index.plots.map((p) => (<div key={p.plot_id} className="modulePlotCard" style={{ border: "1px solid rgba(16,24,40,0.08)", borderRadius: 10, padding: 12, background: "rgba(255,255,255,0.9)" }}>
            <div className="resultCardTitle" style={{ marginBottom: 6 }}>{p.title}</div>
            {p.caption ? <div className="muted" style={{ fontSize: 12, marginBottom: 8 }}>{p.caption}</div> : null}
            <img src={getRunArtifactUrl(props.runDir, `reports/plots/${props.sampleId}/${props.moduleKey}/${p.filename}`)} alt={p.title} style={{ maxWidth: "100%", height: "auto", borderRadius: 6 }}/>
          </div>))}
      </div>);
    }
    function SectionTitle(props: {
        children: React.ReactNode;
    }) {
        return <div className="rrSectionTitle">{props.children}</div>;
    }
    function Chip(props: {
        children: React.ReactNode;
        strong?: boolean;
    }) {
        return <span className={["chip", props.strong ? "chipStrong" : ""].join(" ")}>{props.children}</span>;
    }
    function fmtBySampleCounts(m: Record<string, number> | undefined): string {
        if (!m)
            return "—";
        const items = Object.entries(m)
            .sort((a, b) => a[0].localeCompare(b[0]))
            .map(([k, v]) => `${k}: ${v}`);
        return items.length ? items.join(" · ") : "—";
    }
    function sampleModuleCards(sample: {
        sample_id?: string;
        tissue?: string;
    }, met: SampleMetrics, moduleFailReasons: Record<string, string>, moduleSoftWarnings: Record<string, string>, runDir: string, sampleId: string) {
        const cards: React.ReactNode[] = [];
        const wrapClickable = (
            key: string,
            backendKey: string,
            moduleLabel: string,
            card: React.ReactNode,
            artifactScope: "all" | "sample" | "cohort" | "run" = "sample",
        ) => {
            if (runDir && sampleId) {
                return (<div key={key} role="button" tabIndex={0} className="moduleCardClickable rrModCard" onClick={() => setModulePlotsView({ sampleId, moduleKey: backendKey, moduleLabel, artifactScope })} onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setModulePlotsView({ sampleId, moduleKey: backendKey, moduleLabel, artifactScope });
                        }
                    }}>
            {card}
          </div>);
            }
            return <div key={key} className="rrModCard">{card}</div>;
        };
        if (enabled.has("align")) {
            const card = (<ModuleTable key="align" card compact title="Alignment" columns={[
                    { key: "mapped", label: "mapped", kind: "num" },
                    { key: "depth", label: "mean depth", kind: "num" },
                ]} rows={[{ mapped: fmtPct(met.align!.mapped_pct), depth: met.align!.mean_depth }]}/>);
            cards.push(wrapClickable("align", "alignment", "Alignment", card));
        }
        if (enabled.has("qc")) {
            const card = (<ModuleTable key="qc" card compact title="QC" subtitle="samtools stats + mosdepth" columns={[
                    { key: "mean_cov", label: "mean cov", kind: "num" },
                    { key: "pct_20x", label: "≥20x", kind: "num" },
                    { key: "pct_q20", label: "Q20+", kind: "num" },
                    { key: "dup", label: "dup %", kind: "num" },
                    { key: "readkb", label: "mean read (kb)", kind: "num" },
                    { key: "reads_m", label: "reads (M)", kind: "num" },
                ]} rows={[{
                        mean_cov: fmtNumOrDash(met.qc!.mean_cov),
                        pct_20x: fmtPctOrDash(met.qc!.pct_20x),
                        pct_q20: fmtPctOrDash(met.qc!.pct_q20),
                        dup: fmtPctOrDash(met.qc!.dup_pct),
                        readkb: fmtNumOrDash(met.qc!.mean_read_kb),
                        reads_m: fmtNumOrDash(met.qc!.reads_m),
                    }]}/>);
            cards.push(wrapClickable("qc", "qc", "QC", card));
        }
        if (enabled.has("snv")) {
            const card = (<ModuleTable key="snv" card compact title="SNV/Indel" subtitle={`caller=${snvCaller}`} columns={[
                    { key: "snvs", label: "SNVs", kind: "num" },
                    { key: "indels", label: "indels", kind: "num" },
                    { key: "het", label: "het", kind: "num" },
                    { key: "hom", label: "hom", kind: "num" },
                    { key: "ts_tv", label: "Ts/Tv", kind: "num" },
                    { key: "gq50", label: "GQ50", kind: "num" },
                ]} rows={[{
                        snvs: met.snv!.snvs,
                        indels: met.snv!.indels,
                        het: met.snv!.het,
                        hom: met.snv!.hom,
                        ts_tv: met.snv!.ts_tv,
                        gq50: met.snv!.gq50,
                    }]}/>);
            cards.push(wrapClickable("snv", "snv", "SNV/Indel", card));
        }
        if (enabled.has("sv")) {
            const card = (<ModuleTable key="sv" card compact title="SV" columns={[
                    { key: "del", label: "DEL", kind: "num" },
                    { key: "ins", label: "INS", kind: "num" },
                    { key: "inv", label: "INV", kind: "num" },
                    { key: "dup", label: "DUP", kind: "num" },
                    { key: "bnd", label: "BND", kind: "num" },
                ]} rows={[{
                        del: met.sv!.del,
                        ins: met.sv!.ins,
                        inv: met.sv!.inv,
                        dup: met.sv!.dup,
                        bnd: met.sv!.bnd,
                    }]}/>);
            cards.push(wrapClickable("sv", "sv", "SV", card));
        }
        if (enabled.has("cnv")) {
            const cnvFail = moduleFailReasons["cnv"];
            const cnv = met.cnv;
            const card = (<ModuleTable key="cnv" card compact title="CNV" subtitle={cnvFail ? `Skipped: ${cnvFail}` : undefined} columns={[
                    { key: "segments", label: "segments", kind: "num" },
                    { key: "gains", label: "gains", kind: "num" },
                    { key: "losses", label: "losses", kind: "num" },
                    { key: "mb_affected", label: "Mb affected", kind: "num" },
                ]} rows={[{
                        segments: cnv ? cnv.segments : "-",
                        gains: cnv ? cnv.gains : "-",
                        losses: cnv ? cnv.losses : "-",
                        mb_affected: cnv ? cnv.mb_affected : "-",
                    }]}/>);
            cards.push(wrapClickable("cnv", "cnv", "CNV", card));
        }
        if (enabled.has("tr")) {
            const tr = met.tr!;
            const trParseError = "trParseError" in tr ? (tr as {
                trParseError?: string;
            }).trParseError : undefined;
            const lociVal = tr.loci != null ? tr.loci : "—";
            const expVal = tr.expansions != null ? tr.expansions : "N/A";
            const conVal = tr.contractions != null ? tr.contractions : "N/A";
            const card = (<ModuleTable key="tr" card compact title="Tandem repeats" subtitle={trParseError ? `Error: ${trParseError}` : undefined} columns={[
                    { key: "loci", label: "loci", kind: "num" },
                    { key: "exp", label: "expansions", kind: "num" },
                    { key: "con", label: "contractions", kind: "num" },
                ]} rows={[{ loci: lociVal, exp: expVal, con: conVal }]}/>);
            cards.push(wrapClickable("tr", "trgt", "Tandem repeats", card));
        }
        if (enabled.has("phasing")) {
            const ph = met.phasing;
            const phasingFail = moduleFailReasons["phasing"];
            const card = (<ModuleTable key="phasing" card compact title="Phasing" subtitle={phasingFail ? `Skipped: ${phasingFail}` : undefined} columns={[
                    { key: "phased", label: "phased", kind: "num" },
                    { key: "blocks", label: "blocks", kind: "num" },
                    { key: "n50", label: "N50", kind: "num" },
                    { key: "switch", label: "switch err", kind: "num" },
                ]} rows={[{
                        phased: ph ? fmtPct(ph.phased_pct) : "—",
                        blocks: ph ? ph.n_blocks : "—",
                        n50: ph?.n50 != null ? ph.n50 : "—",
                        switch: ph && ph.switch_err_pct != null ? `${ph.switch_err_pct.toFixed(1)}%` : "N/A",
                    }]}/>);
            cards.push(wrapClickable("phasing", "phasing", "Phasing", card));
        }
        if (enabled.has("methylation")) {
            const meth = met.methylation;
            const methylationFail = moduleFailReasons["methylation"];
            const card = (<ModuleTable key="methylation" card compact title="Methylation" subtitle={methylationFail ? `Skipped: ${methylationFail}` : undefined} columns={[
                    { key: "cpg_methylation", label: "CpG methylation (%)", kind: "num" },
                    { key: "cpg", label: "CpG sites (M)", kind: "num" },
                ]} rows={[{
                        cpg_methylation: meth?.cpg_methylation_pct != null ? `${meth.cpg_methylation_pct}%` : "—",
                        cpg: meth?.cpg_sites_m != null ? meth.cpg_sites_m : "—",
                    }]}/>);
            cards.push(wrapClickable("methylation", "methylation", "Methylation", card));
        }
        if (enabled.has("mtdna")) {
            const mt = met.mtdna;
            const mtdnaWarn = moduleSoftWarnings["mtdna"] || mt?.warning;
            const mtdnaFail = moduleFailReasons["mtdna"];
            const mtdnaSubtitle = mtdnaWarn ? `Warning: ${mtdnaWarn}` : mtdnaFail ? `Skipped: ${mtdnaFail}` : undefined;
            const card = (<ModuleTable key="mtdna" card compact title="mtDNA" subtitle={mtdnaSubtitle} columns={[
                    { key: "hets", label: "het variants", kind: "num" },
                    { key: "maxhet", label: "max het %", kind: "num" },
                    { key: "depth", label: "mean depth", kind: "num" },
                ]} rows={[{
                        hets: mt?.het_variants != null ? mt.het_variants : "—",
                        maxhet: mt != null && mt.max_het_pct != null ? `${mt.max_het_pct}%` : "—",
                        depth: mt?.mean_depth != null ? mt.mean_depth : "—",
                    }]}/>);
            cards.push(wrapClickable("mtdna", "mtdna", "mtDNA", card));
        }
        return cards;
    }
    if (modulePlotsView && runDir) {
        return (<div className="resultsPage">
        <div className="modulePlotsPage">
          <p className="muted">Sample: {modulePlotsView.sampleId}</p>
          <ModuleArtifactFiles runDir={runDir} moduleKey={modulePlotsView.moduleKey} sampleId={modulePlotsView.sampleId} artifactScope={modulePlotsView.artifactScope}/>
          <h3 className="modulePlotsSectionTitle">Plots</h3>
          <ModulePlots runDir={runDir} sampleId={modulePlotsView.sampleId} moduleKey={modulePlotsView.moduleKey} refreshKey={plotsRefreshKey}/>
        </div>
      </div>);
    }
    return (<div className="resultsPage">
      <div className="rrOverview">
        <div className="rrOverviewHead">
          <div className="rrOverviewHeadLeft">
            <div>
              <div className="rrOverviewTitle">Run Results</div>
              <div className="rrOverviewRunId">{runId}</div>
            </div>
          </div>
          <div className="rrOverviewActions">
            <button className="btn rrOverviewBtn" type="button" onClick={() => openArtifactModal("manifest")}>
              run_manifest.json
            </button>
            <button className="btn rrOverviewBtn" type="button" onClick={() => openArtifactModal("task_graph")}>
              task_graph.json
            </button>
          </div>
        </div>
        <div className="rrOverviewStats">
          <div className="rrOverviewStat rrOverviewStatHero">
            <div className="rrOverviewStatVal">{miceSorted.length}</div>
            <div className="rrOverviewStatLbl">Mice</div>
          </div>
          <div className="rrOverviewStat">
            <div className="rrOverviewStatVal">{samples.length}</div>
            <div className="rrOverviewStatLbl">Samples</div>
          </div>
          <div className="rrOverviewStat">
            <div className="rrOverviewStatVal">{tissuesTotal}</div>
            <div className="rrOverviewStatLbl">Tissues</div>
          </div>
          <div className="rrOverviewStat">
            <div className="rrOverviewStatVal">{enabledModuleKeys.length}</div>
            <div className="rrOverviewStatLbl">Modules</div>
          </div>
        </div>
        <div className="rrOverviewMeta">
          <span className="rrOverviewMetaTag">{runMode}</span>
          <span className="rrOverviewMetaTag">{entryMode}</span>
          {compareEnabled && <span className="rrOverviewMetaTag rrOverviewMetaTagAccent">compare</span>}
        </div>
        {runDescription ? (<div className="rrOverviewDesc">{runDescription}</div>) : null}
        <details className="rrOverviewDetails">
          <summary>Config & paths</summary>
          <div className="rrOverviewDetailsBody">
            <div className="rrOverviewDetailsRow">
              <span className="rrOverviewDetailsLbl">run_dir</span>
              <div className="rrOverviewDetailsVal">
                <TruncatedPath value={runDir} wrap/>
              </div>
            </div>
            <div className="rrOverviewDetailsRow">
              <span className="rrOverviewDetailsLbl">reference</span>
              <div className="rrOverviewDetailsVal">{referenceId || "(missing)"}</div>
            </div>
            <div className="rrOverviewDetailsRow">
              <span className="rrOverviewDetailsLbl">output_root</span>
              <div className="rrOverviewDetailsVal">
                <TruncatedPath value={outputRoot || "(missing)"} wrap/>
              </div>
            </div>
            <div className="rrOverviewDetailsRow">
              <span className="rrOverviewDetailsLbl">compare</span>
              <div className="rrOverviewDetailsVal">{compareEnabled ? "on" : "off"}</div>
            </div>
            {enabledModuleKeys.length ? (<div className="rrOverviewDetailsRow">
                <span className="rrOverviewDetailsLbl">modules</span>
                <div className="rrOverviewDetailsVal">{enabledModuleKeys.join(", ")}</div>
              </div>) : null}
          </div>
        </details>
      </div>

      <div className="resultsLayout resultsLayoutFull">
        <div className="resultsMain">
          <SectionTitle>Per-mouse summary</SectionTitle>
          <div className="resultsStack">
            {miceSorted.map((m) => {
            const ms = samplesByMouse.get(m.mouse_id) ?? [];
            const tissues = m.tissues ?? [];
            const crossTissue = tissues.length > 1;
            const rows = ms.map((s) => {
                const { met, moduleFailReasons, moduleSoftWarnings } = buildSampleMetricsForResults(runSummary, runState, s.sample_id);
                return { s, met, moduleFailReasons, moduleSoftWarnings };
            });
            const inputsCard = (<details className="rrInputsDetails">
                  <summary className="rrInputsSummary">
                    <span className="rrInputsTitle">
                      <span className="rrInputsChevron" aria-hidden="true"/> Inputs (per tissue sample)
                    </span>
                  </summary>
                  <div className="rrInputsBody">
                    <ModuleTable key="inputs" card title="Inputs (per tissue sample)" subtitle="One BAM per tissue sample (per construction spec)." columns={[{ key: "bam_path", label: "bam_path", mono: true, kind: "path" }]} rows={ms.map((s) => ({ bam_path: s.bam_path || "" }))}/>
                  </div>
                </details>);
            return (<details key={m.mouse_id} className="rrMouseCard" open>
                  <summary className="rrMouseSummary">
                    <div className="rrMouseSummaryLeft">
                      <div>
                        <div className="rrMouseTitle">{m.mouse_id}</div>
                        <div className="rrMouseMeta">
                          {ms.length} sample{ms.length !== 1 ? "s" : ""} · {tissues.length} tissue{tissues.length !== 1 ? "s" : ""}{crossTissue ? " · cross-tissue" : ""}
                        </div>
                      </div>
                    </div>
                    <div className="rrMouseSummaryRight">
                      <div className="rrMouseTissues">
                        {ms.map((s, i) => {
                    const sid = (s.sample_id ?? "").trim();
                    const tissueName = (s.tissue ?? "").trim();
                    const key = sid || `${tissueName}-${i}`;
                    return (<span key={key} className="cmpTissueChip">
                              <span className="cmpTissueChipId">{sid || "—"}</span>
                              {tissueName ? <span className="cmpTissueChipMeta">{tissueName}</span> : null}
                            </span>);
                })}
                        {!ms.length && <span className="cmpTissueChip" style={{ opacity: 0.5 }}>(no samples)</span>}
                      </div>
                      <div className="rrMouseChevron" aria-hidden="true"/>
                    </div>
                  </summary>
                  <div className="rrMouseBody">
                    <div className="rrInputsSection">{inputsCard}</div>
                    {rows.map(({ s, met, moduleFailReasons, moduleSoftWarnings }, idx) => (<div key={s.sample_id ?? idx} className="rrTissueBlock">
                        <div className="rrTissueHeader">
                          <span className="rrTissueName">{s.tissue || s.sample_id || "sample"}</span>
                        </div>
                        <div className="rrTissueModules">
                          {sampleModuleCards(s, met, moduleFailReasons, moduleSoftWarnings, runDir, s.sample_id ?? "")}
                        </div>
                      </div>))}
                  {compareEnabled && compareWithinMouse && crossTissue ? ((() => {
                    const wm = runSummary?.compare_metrics?.within_mouse?.[m.mouse_id];
                    const samplesList: string[] = wm?.samples ?? [];
                    const tissueCount = samplesList.length || tissues.length;
                    const highlightSampleId = hoveredCompareSample?.mouseId === m.mouse_id ? hoveredCompareSample.sampleId : null;
                    const tissueBySampleId = new Map<string, string>();
                    for (const s of ms) {
                        const sid = (s.sample_id ?? "").trim();
                        if (!sid)
                            continue;
                        if (!tissueBySampleId.has(sid))
                            tissueBySampleId.set(sid, (s.tissue ?? "").trim());
                    }
                    type CmpStatus = "ok" | "disabled" | "not_configured" | "not_implemented" | "error";
                    const resolveStatus = (mod: any): {
                        st: CmpStatus;
                        msg?: string;
                        warn?: string;
                    } => {
                        if (!mod || typeof mod !== "object")
                            return { st: "disabled", msg: "Not available" };
                        if (mod.status === "disabled")
                            return { st: "disabled", msg: "Disabled for this run" };
                        if (mod.status === "not_configured") {
                            if (mod.reason === "no_mtdna_calls")
                                return { st: "not_configured", msg: "No mtDNA calls — BAM may have insufficient coverage" };
                            return { st: "not_configured", msg: mod.reason || "Not configured" };
                        }
                        if (mod.status === "not_implemented")
                            return { st: "not_implemented", msg: "Not yet implemented" };
                        if (mod.status === "error")
                            return { st: "error", msg: mod.reason || "Error during comparison" };
                        if (mod.error) {
                            return {
                                st: "error",
                                msg: mod.error === "sanity_check_failed"
                                    ? "Sanity check failed — see diagnostics"
                                    : typeof mod.error === "string" ? mod.error : "Artifact issue",
                            };
                        }
                        let warn: string | undefined;
                        if (mod.reason === "low_coverage")
                            warn = "Low coverage — results may be limited";
                        return { st: "ok", warn };
                    };
                    const statusLabels: Record<CmpStatus, string> = {
                        ok: "OK", disabled: "Disabled", not_configured: "Not configured",
                        not_implemented: "Not implemented", error: "Error",
                    };
                    const moduleLabels: Record<string, string> = {
                        snv: "SNV", sv: "SV", tr: "TRGT", methylation: "Methylation", mtdna: "mtDNA",
                    };
                    const moduleDescs: Record<string, string> = {
                        snv: "Single nucleotide variants",
                        sv: "Structural variants",
                        tr: "Tandem repeat genotypes",
                        methylation: "CpG methylation",
                        mtdna: "Mitochondrial DNA",
                    };
                    const fmtNum = (v: number | string | null | undefined): string => v == null ? "—" : typeof v === "number" ? v.toLocaleString() : String(v);
                    const totalPairs = tissueCount >= 2 ? (tissueCount * (tissueCount - 1)) / 2 : 0;
                    const moduleKeys = ["snv", "sv", "tr", "methylation", "mtdna"] as const;
                    const compareModuleEnabled: Record<(typeof moduleKeys)[number], boolean> = {
                        snv: enabled.has("snv"),
                        sv: enabled.has("sv"),
                        tr: enabled.has("tr"),
                        methylation: enabled.has("methylation"),
                        mtdna: enabled.has("mtdna"),
                    };
                    const snvTotalsBySample = new Map<string, number>();
                    for (const sid of samplesList) {
                        const sm = (runSummary?.sample_metrics as Record<string, any> | undefined)?.[sid];
                        const snv = sm?.snv;
                        if (snv && typeof snv.snvs === "number" && typeof snv.indels === "number") {
                            snvTotalsBySample.set(sid, Math.max(0, (snv.snvs ?? 0) + (snv.indels ?? 0)));
                        }
                    }
                    const lowCoverageSamples = samplesList.filter((sid) => {
                        const sm = (runSummary?.sample_metrics as Record<string, any> | undefined)?.[sid];
                        const depth = sm?.align?.mean_depth ?? sm?.qc?.mean_cov;
                        return typeof depth === "number" && depth > 0 && depth < 10;
                    });
                    const renderStats = (stats: {
                        label: string;
                        value: string | number | null | undefined;
                        hero?: boolean;
                    }[]) => (<div className="cmpStats">
                          {stats.map((s) => (<div key={s.label} className={`cmpStatBlock${s.hero ? " cmpStatHero" : ""}`}>
                              <div className="cmpStatVal">{fmtNum(s.value)}</div>
                              <div className="cmpStatLbl">{s.label}</div>
                            </div>))}
                        </div>);
                    const renderPairwise = (pairs: any[]) => (<div className="cmpPairList">
                          {pairs.map((p: any, i: number) => {
                            const rowHighlight = highlightSampleId && (p.sample_a === highlightSampleId || p.sample_b === highlightSampleId);
                            return (<div key={i} className={`cmpPairRow${rowHighlight ? " cmpPairRowHighlight" : ""}`}>
                                <span className="cmpPairSample">{p.sample_a}</span>
                                <span className="cmpPairArrow" aria-hidden="true">↔</span>
                                <span className="cmpPairSample">{p.sample_b}</span>
                                <span className="cmpPairVal">{fmtNum(p.shared)} shared</span>
                              </div>);
                        })}
                        </div>);
                    const renderPerSample = (label: string, counts: Record<string, number> | undefined) => {
                        if (!counts)
                            return null;
                        const entries = Object.entries(counts).sort((a, b) => a[0].localeCompare(b[0]));
                        if (!entries.length)
                            return null;
                        return (<div className="cmpBreakdown">
                            <div className="cmpBreakdownLbl">{label}</div>
                            <div className="cmpBreakdownItems">
                              {entries.map(([sid, val]) => (<div key={sid} className={`cmpBreakdownItem${highlightSampleId === sid ? " cmpBreakdownItemHighlight" : ""}`}>
                                  <span className="cmpBreakdownId">{sid}</span>
                                  <span className="cmpBreakdownVal">{fmtNum(val)}</span>
                                </div>))}
                            </div>
                          </div>);
                    };
                    const renderModuleBody = (key: string, mod: any): React.ReactNode => {
                        if (!mod)
                            return null;
                        const showInlineNotes = !compareModal;
                        switch (key) {
                            case "snv": {
                                const snv: any = mod;
                                const hasPairwise = Array.isArray(snv.pairwise_shared) && snv.pairwise_shared.length > 0;
                                if (!hasPairwise)
                                    return <div className="cmpEmpty">No SNV compare data available</div>;
                                const snvContextTotals = samplesList.reduce<Record<string, number>>((acc, sid) => {
                                    if (snvTotalsBySample.has(sid))
                                        acc[sid] = snvTotalsBySample.get(sid)!;
                                    return acc;
                                }, {});
                                return (<>
                                {renderStats([{ label: "Pairwise comparisons", value: snv.pairwise_shared.length, hero: true }])}
                                <div className="cmpSection_">
                                  <div className="cmpSectionLbl">Shared calls by tissue pair</div>
                                  {renderPairwise(snv.pairwise_shared)}
                                </div>
                                {Object.keys(snvContextTotals).length > 0 && (<>
                                    {showInlineNotes ? (<div className="cmpInlineNoteRow">
                                        <span className="cmpInlineNoteLbl">Note</span>
                                        <NoteIcon label="SNV compare note" lines={[
                                                "SNV compare currently reports pairwise shared counts only.",
                                                "Totals below are sample-summary SNV+indel call counts for context.",
                                            ]}/>
                                      </div>) : null}
                                    {renderPerSample("Per-tissue SNV+indel totals (sample summary)", snvContextTotals)}
                                  </>)}
                              </>);
                            }
                            case "sv": {
                                const sv: any = mod;
                                const hasAgg = sv.shared != null || sv.private_total != null;
                                const hasPairwise = Array.isArray(sv.pairwise_shared) && sv.pairwise_shared.length > 0;
                                if (!hasAgg && !hasPairwise)
                                    return <div className="cmpEmpty">No SV compare data available</div>;
                                return (<>
                                {hasAgg && renderStats([
                                        { label: "Shared (all tissues)", value: sv.shared, hero: true },
                                        { label: "Private (total)", value: sv.private_total },
                                    ])}
                                {showInlineNotes ? (<div className="cmpInlineNoteRow">
                                    <span className="cmpInlineNoteLbl">Compare-basis</span>
                                    <NoteIcon label="SV compare-basis note" lines={[
                                            "Per-tissue totals in this compare card are compare-basis SV counts from compare inputs.",
                                            "They may differ from high-level sample cards.",
                                        ]}/>
                                  </div>) : null}
                                {sv.private_by_sample && renderPerSample("Private by tissue", sv.private_by_sample)}
                                {sv.per_sample_sv_counts && renderPerSample("Total compare-basis SVs per tissue", sv.per_sample_sv_counts)}
                                {hasPairwise && (<div className="cmpSection_">
                                    <div className="cmpSectionLbl">Pairwise shared SVs</div>
                                    {renderPairwise(sv.pairwise_shared)}
                                  </div>)}
                              </>);
                            }
                            case "tr": {
                                const tr: any = mod;
                                const trSamples: string[] = Array.isArray(tr.samples) ? tr.samples : samplesList;
                                const hasAnyTrSummary = tr.shared_loci != null || tr.private_total != null || tr.private_by_sample || tr.diff_loci != null || tr.diff_by_sample;
                                if (!hasAnyTrSummary)
                                    return <div className="cmpEmpty">No TR compare data available</div>;
                                const discordantLoci = tr.diff_loci != null
                                    ? tr.diff_loci
                                    : (tr.status === "ok" && (tr.shared_loci != null || tr.private_total != null) ? 0 : null);
                                const discordantBySample = tr.diff_by_sample
                                    ?? (discordantLoci === 0 && trSamples.length > 0
                                        ? trSamples.reduce<Record<string, number>>((acc, sid) => {
                                            acc[sid] = 0;
                                            return acc;
                                        }, {})
                                        : undefined);
                                const stats: {
                                    label: string;
                                    value: any;
                                    hero?: boolean;
                                }[] = [];
                                if (discordantLoci != null)
                                    stats.push({ label: "Discordant loci (shared & different)", value: discordantLoci, hero: true });
                                if (tr.shared_loci != null)
                                    stats.push({ label: "Shared callable loci (all tissues)", value: tr.shared_loci });
                                if (tr.private_total != null)
                                    stats.push({ label: "Callable in one tissue only", value: tr.private_total });
                                return (<>
                                {renderStats(stats)}
                                {showInlineNotes ? (<div className="cmpInlineNoteRow">
                                    <span className="cmpInlineNoteLbl">Method</span>
                                    <NoteIcon label="TR compare method note" lines={[
                                            "Compare is based on callable loci across tissues (non-missing genotype).",
                                            "Shared = callable in all tissues · Private = callable in one tissue only · Discordant = shared callable loci with differing allele lengths.",
                                            "Per-sample expansions/contractions are vs reference; TR compare discordance is vs the other tissues.",
                                        ]}/>
                                  </div>) : null}
                                {discordantBySample && renderPerSample("Discordant loci by tissue", discordantBySample)}
                                {tr.diff_loci == null && discordantLoci === 0 && (showInlineNotes ? (<div className="cmpInlineNoteRow">
                                      <span className="cmpInlineNoteLbl">Discordance</span>
                                      <NoteIcon label="TR discordance note" lines={["No discordant loci detected (fields omitted in compare payload when zero)."]}/>
                                    </div>) : null)}
                                {tr.private_by_sample && renderPerSample("Callable in one tissue only (by tissue)", tr.private_by_sample)}
                              </>);
                            }
                            case "methylation": {
                                const meth: any = mod;
                                const stats: {
                                    label: string;
                                    value: any;
                                    hero?: boolean;
                                }[] = [];
                                if (meth.shared_sites != null)
                                    stats.push({ label: "Shared callable sites", value: meth.shared_sites, hero: true });
                                if (meth.diff_sites != null)
                                    stats.push({ label: "Differential sites", value: meth.diff_sites, hero: true });
                                if (meth.private_total != null)
                                    stats.push({ label: "Callable in one tissue only", value: meth.private_total });
                                if (!stats.length && meth.reason)
                                    return <div className="cmpCallout cmpCallout--info">{meth.reason}</div>;
                                if (!stats.length)
                                    return <div className="cmpEmpty">No methylation compare data available</div>;
                                return (<>
                                {renderStats(stats)}
                                {showInlineNotes ? (<div className="cmpInlineNoteRow">
                                    <span className="cmpInlineNoteLbl">Context</span>
                                    <NoteIcon label="Methylation compare context" lines={[
                                            "\"Callable in one tissue only\" can reflect callability/coverage differences.",
                                            "It is shown as contextual rather than primary biology.",
                                            "“Differential sites” is a locus-level count: shared sites with ≥20% spread across tissues.",
                                            "Per-tissue values count how many of those differential sites each tissue deviates from the median (≥20%).",
                                        ]}/>
                                  </div>) : null}
                                {meth.diff_by_sample &&
                                        renderPerSample("Tissue-specific deviations (≥20% from median)", meth.diff_by_sample)}
                                {meth.private_by_sample && renderPerSample("Callable in one tissue only (by tissue)", meth.private_by_sample)}
                              </>);
                            }
                            case "mtdna": {
                                const mt: any = mod;
                                const stats: {
                                    label: string;
                                    value: any;
                                    hero?: boolean;
                                }[] = [];
                                if (mt.shared_variants != null)
                                    stats.push({ label: "Shared variants", value: mt.shared_variants, hero: true });
                                if (mt.private_total != null)
                                    stats.push({ label: "Private (total)", value: mt.private_total });
                                if (!stats.length)
                                    return <div className="cmpEmpty">No mtDNA compare data available</div>;
                                return (<>
                                {mt.mode === "presence_absence" && (showInlineNotes ? (<div className="cmpInlineNoteRow">
                                      <span className="cmpInlineNoteLbl">Note</span>
                                      <NoteIcon label="mtDNA compare note" lines={[
                                            "Presence / absence comparison only.",
                                            "Heteroplasmy-shift compare is not currently computed.",
                                        ]}/>
                                    </div>) : null)}
                                {renderStats(stats)}
                                {mt.private_by_sample && renderPerSample("Private variants by tissue", mt.private_by_sample)}
                              </>);
                            }
                            default:
                                return null;
                        }
                    };
                    if (!wm) {
                        return (<div className="cmpSection" style={{ margin: "16px 12px 12px" }}>
                          <div className="cmpHeader">
                            <div>
                              <div className="cmpTitle">Cross-Tissue Comparison</div>
                              <div className="cmpSubtitle">No compare summary found in <span style={{ fontFamily: "var(--mono)" }}>reports/summary.json</span></div>
                            </div>
                          </div>
                          </div>);
                    }
                    const activeModules = moduleKeys.filter((k) => compareModuleEnabled[k] || (wm as any)[k]);
                    const moduleCards = activeModules.map((key) => {
                        const mod = (wm as any)[key];
                        const fallbackMod = mod ?? (compareModuleEnabled[key]
                            ? { status: "not_configured", reason: "No compare summary available for this module in reports/summary.json." }
                            : { status: "disabled", reason: "Module disabled for this run." });
                        const { st, msg, warn } = resolveStatus(fallbackMod);
                        const inactive = st !== "ok";
                        return (<div key={key} className={`cmpModule cmpModule--${key}${inactive ? " cmpModuleInactive" : ""}${!inactive ? " cmpModuleClickable" : ""}`} role={!inactive ? "button" : undefined} tabIndex={!inactive ? 0 : undefined} aria-label={!inactive ? `Open ${moduleLabels[key]} compare details` : undefined} onClick={!inactive ? () => setCompareModal({ mouseId: m.mouse_id, moduleKey: key }) : undefined} onKeyDown={!inactive ? (e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                    e.preventDefault();
                                    setCompareModal({ mouseId: m.mouse_id, moduleKey: key });
                                }
                            } : undefined}>
                            <div className="cmpModuleHead">
                              <div className="cmpModuleNameRow">
                                <span className="cmpModuleName">{moduleLabels[key]}</span>
                                <span className="cmpModuleDesc">{moduleDescs[key]}</span>
                              </div>
                              <span className={`cmpBadge cmpBadge--${st}`}>{statusLabels[st]}</span>
                            </div>
                            {warn && <div className="cmpCallout cmpCallout--warning">{warn}</div>}
                            {inactive
                                ? (msg ? <div className="cmpInactiveMsg">{msg}</div> : null)
                                : <div className="cmpModuleBody">{renderModuleBody(key, fallbackMod)}</div>}
                          </div>);
                    });
                    const okModuleCount = moduleCards.length
                        ? activeModules.filter((key) => resolveStatus((wm as any)[key] ?? (compareModuleEnabled[key]
                            ? { status: "not_configured" }
                            : { status: "disabled" })).st === "ok").length
                        : 0;
                    return (<div className="cmpSection" style={{ margin: "16px 12px 12px" }}>
                          <div className="cmpHeader">
                            <div className="cmpHeaderMain">
                              <div className="cmpTitle">Cross-Tissue Comparison</div>
                              <div className="cmpSubtitle">
                                Within-mouse analysis · {tissueCount} tissue{tissueCount === 1 ? "" : "s"}
                              </div>
                            </div>
                            <div className="cmpHeaderStats">
                              <div className="cmpHeaderStat">
                                <span className="cmpHeaderStatVal">{tissueCount} tissue{tissueCount === 1 ? "" : "s"}</span>
                                <span className="cmpHeaderStatLbl">in this mouse</span>
                              </div>
                              <div className="cmpHeaderStat">
                                <span className="cmpHeaderStatVal">{totalPairs} pair{totalPairs === 1 ? "" : "s"}</span>
                                <span className="cmpHeaderStatLbl">pairwise comparisons</span>
                              </div>
                              <div className="cmpHeaderStat">
                                <span className="cmpHeaderStatVal">{okModuleCount}/{activeModules.length}</span>
                                <span className="cmpHeaderStatLbl">modules with compare data</span>
                              </div>
                            </div>
                          </div>
                          {samplesList.length > 0 && (<div className="cmpTissueBar">
                              {samplesList.map((sid) => ((() => {
                                const tissueName = tissueBySampleId.get(sid) || "";
                                return (<span key={sid} className="cmpTissueChip cmpTissueChipHoverable" onMouseEnter={() => setHoveredCompareSample({ mouseId: m.mouse_id, sampleId: sid })} onMouseLeave={() => setHoveredCompareSample(null)} role="button" tabIndex={0} aria-label={`Highlight results for sample ${sid}`}>
                                  <span className="cmpTissueChipId">{sid}</span>
                                  {tissueName ? <span className="cmpTissueChipMeta">{tissueName}</span> : null}
                                </span>);
                            })()))}
                            </div>)}
                          {lowCoverageSamples.length > 0 && (<div className="cmpCallout cmpCallout--warning" style={{ marginBottom: 12 }}>
                              Lower coverage detected in {lowCoverageSamples.length} tissue sample{lowCoverageSamples.length === 1 ? "" : "s"} ({lowCoverageSamples.join(", ")}). Compare outputs are still shown, but callable-site-sensitive modules may be affected.
                            </div>)}
                          {moduleCards.length > 0
                            ? <div className="cmpModuleGrid">{moduleCards}</div>
                            : <div className="cmpEmpty" style={{ padding: "8px 0" }}>No compare module summaries found.</div>}
                          <div className="cmpFooter">
                            Source: <span style={{ fontFamily: "var(--mono)" }}>reports/summary.json</span>
                          </div>
                        </div>);
                })()) : null}
                  </div>
                </details>);
        })}
            {miceSorted.length === 0 ? <div className="cmpEmpty" style={{ padding: "12px 0" }}>No cohort/mice configured.</div> : null}
          </div>

          {compareEnabled && runMode === "cohort" ? (<div style={{ marginTop: 18 }}>
              <SectionTitle>Pedigree comparison</SectionTitle>
              <div className="cmpSection" style={{ marginTop: 10 }}>
                <div className="cmpHeader">
                  <div>
                    <div className="cmpTitle">Pedigree (child / mother / father)</div>
                    <div className="cmpSubtitle">Matched-tissue trio compare units</div>
                  </div>
                </div>
                {!comparePedigree ? (<div className="cmpCallout cmpCallout--warning">
                    Enable <span style={{ fontFamily: "var(--mono)" }}>compare.pedigree_classify</span> to produce pedigree compare summaries.
                  </div>) : (() => {
                const unitEntries = pedigreeUnitsFromSummary(runSummary).sort((a, b) => a.unitId.localeCompare(b.unitId));
                const pedigreeIssues = pedigreeIssueMessagesFromSummary(runSummary);
                if (!unitEntries.length) {
                    return (<div>
                        <div className="cmpCallout cmpCallout--info">No pedigree compare units were produced for this run.</div>
                        {pedigreeIssues.length > 0 ? (<div className="cmpCallout cmpCallout--warning" style={{ marginTop: 8 }}>
                            {pedigreeIssues[0]}
                          </div>) : null}
                      </div>);
                }
                return (<div className="cmpPedigreeUnits">
                      {unitEntries.map(({ unitId, unit }) => {
                        const tissue = unit?.tissue || "unknown_tissue";
                        const childMouse = unit?.child_mouse_id || unit?.relationship?.child_mouse || "child";
                        const motherMouse = unit?.mother_mouse_id || unit?.relationship?.mother_mouse || "mother";
                        const fatherMouse = unit?.father_mouse_id || unit?.relationship?.father_mouse || "father";
                        const childSample = unit?.child_sample_id || unit?.samples?.child || "—";
                        const motherSample = unit?.mother_sample_id || unit?.samples?.mother || "—";
                        const fatherSample = unit?.father_sample_id || unit?.samples?.father || "—";
                        const childIdentity = buildPedigreeIdentity(sampleById.get(String(childSample)), String(childSample), String(childMouse));
                        const motherIdentity = buildPedigreeIdentity(sampleById.get(String(motherSample)), String(motherSample), String(motherMouse));
                        const fatherIdentity = buildPedigreeIdentity(sampleById.get(String(fatherSample)), String(fatherSample), String(fatherMouse));
                        const modulesMap = unit?.modules ?? {};
                        const emittedModuleKeys = Object.keys(modulesMap).filter(isPedigreeModuleKey);
                        return (<div key={unitId} className="cmpPedigreeUnit">
                            <div className="cmpPedigreeHeader">
                              <div className="cmpPedigreeHeaderLeft">
                                <div className="cmpTitle">Matched-tissue trio</div>
                                <div className="cmpSubtitle">Tissue: <span style={{ fontFamily: "var(--mono)" }}>{tissue}</span></div>
                              </div>
                            </div>
                            <div className="cmpPedigreePeople">
                              <div className="cmpPedigreePerson">
                                <div className="cmpPedigreeRole">Child</div>
                                <div className="cmpPedigreeMouse">{childIdentity.primary}</div>
                                {childIdentity.secondary ? <div className="cmpPedigreeSample">{childIdentity.secondary}</div> : null}
                              </div>
                              <div className="cmpPedigreePerson">
                                <div className="cmpPedigreeRole">Mother</div>
                                <div className="cmpPedigreeMouse">{motherIdentity.primary}</div>
                                {motherIdentity.secondary ? <div className="cmpPedigreeSample">{motherIdentity.secondary}</div> : null}
                              </div>
                              <div className="cmpPedigreePerson">
                                <div className="cmpPedigreeRole">Father</div>
                                <div className="cmpPedigreeMouse">{fatherIdentity.primary}</div>
                                {fatherIdentity.secondary ? <div className="cmpPedigreeSample">{fatherIdentity.secondary}</div> : null}
                              </div>
                            </div>
                            {emittedModuleKeys.length === 0 ? (<div className="cmpCallout cmpCallout--info">No pedigree modules emitted for this trio unit.</div>) : (<div className="cmpModuleGrid">
                                {emittedModuleKeys.map((moduleKey) => {
                                    const block = (modulesMap[moduleKey] ?? {}) as PedigreeCompareModuleSummary;
                                    const status = normalizePedigreeModuleStatus(block.status);
                                    const metrics = (block.metrics ?? {}) as Record<string, unknown>;
                                    const metricSpecs = PEDIGREE_METRIC_SPECS[moduleKey];
                                    const notes = Array.isArray(block.notes) ? block.notes.filter((n) => typeof n === "string" && n.trim()) : [];
                                    const hasAnyMetricValue = metricSpecs.some((spec) => asNum(metrics[spec.key]) != null);
                                    const subtitle = PEDIGREE_MODULE_SUBTITLES[moduleKey];
                                    const missingRoles = Array.isArray(metrics.missing_artifact_roles)
                                        ? (metrics.missing_artifact_roles as unknown[]).filter((x): x is string => typeof x === "string")
                                        : [];
                                    const presentRoles = Array.isArray(metrics.present_artifact_roles)
                                        ? (metrics.present_artifact_roles as unknown[]).filter((x): x is string => typeof x === "string")
                                        : [];
                                    return (<div key={moduleKey} className={`cmpModule cmpModule--${moduleKey}`}>
                                      <div className="cmpModuleHead">
                                        <div className="cmpModuleNameRow">
                                          <span className="cmpModuleName">{PEDIGREE_MODULE_TITLES[moduleKey]}</span>
                                          {subtitle ? <span className="cmpModuleDesc">{subtitle}</span> : null}
                                        </div>
                                        <span className={`cmpBadge cmpBadge--${status}`}>{PEDIGREE_STATUS_LABELS[status]}</span>
                                      </div>

                                      {status === "ok" || status === "partial" ? (<div className="cmpModuleBody">
                                          {hasAnyMetricValue ? (<div className="cmpPedigreeMetricList">
                                              {metricSpecs.map((spec) => (<div key={spec.key} className="cmpPedigreeMetricRow">
                                                  <span className="cmpPedigreeMetricLabel">{spec.label}</span>
                                                  <span className="cmpPedigreeMetricValue">{fmtInt(asNum(metrics[spec.key]))}</span>
                                                </div>))}
                                            </div>) : (<div className="cmpEmpty">No module metrics available.</div>)}
                                          {PEDIGREE_MODULE_CONTEXT_CALLOUTS[moduleKey] ? (<div className="cmpCallout cmpCallout--info">
                                              {PEDIGREE_MODULE_CONTEXT_CALLOUTS[moduleKey]}
                                            </div>) : null}
                                          {status === "partial" ? (<div className="cmpCallout cmpCallout--warning">
                                              Partial artifact coverage.
                                              {presentRoles.length ? ` Present: ${presentRoles.join(", ")}.` : ""}
                                              {missingRoles.length ? ` Missing: ${missingRoles.join(", ")}.` : ""}
                                            </div>) : null}
                                          {notes.length ? (<div className="cmpNote">
                                              {notes.map((note) => (<div key={note} className="cmpNoteLine">{note}</div>))}
                                            </div>) : null}
                                        </div>) : status === "no_artifacts" ? (<div className="cmpModuleBody">
                                          <div className="cmpCallout cmpCallout--info">
                                            No compare artifacts available for this module in this trio unit.
                                            {presentRoles.length ? ` Present roles: ${presentRoles.join(", ")}.` : ""}
                                            {missingRoles.length ? ` Missing roles: ${missingRoles.join(", ")}.` : ""}
                                          </div>
                                          {notes.length ? (<div className="cmpNote">
                                              {notes.map((note) => (<div key={note} className="cmpNoteLine">{note}</div>))}
                                            </div>) : null}
                                        </div>) : (<div className="cmpModuleBody">
                                          <div className="cmpCallout cmpCallout--info">
                                            This module summary is currently unsupported for this pedigree unit.
                                          </div>
                                          {notes.length ? (<div className="cmpNote">
                                              {notes.map((note) => (<div key={note} className="cmpNoteLine">{note}</div>))}
                                            </div>) : null}
                                        </div>)}
                                    </div>);
                                })}
                              </div>)}
                          </div>);
                    })}
                    </div>);
            })()}
              </div>
            </div>) : null}
        </div>
      </div>

      {artifactModalOpen ? (<div className="rrModalOverlay" role="dialog" aria-modal="true" aria-label={artifactModalTitle} onMouseDown={() => setArtifactModalOpen(false)}>
          <div className="rrModalDialog" onMouseDown={(e) => e.stopPropagation()}>
            <div className="rrModalHeader">
              <div className="rrModalTitle">{artifactModalTitle}</div>
              <button type="button" className="btn rrOverviewBtn" onClick={() => setArtifactModalOpen(false)} aria-label="Close">Close</button>
            </div>
            <div className="rrModalBody">
              <pre className="rrModalPre">{artifactModalText}</pre>
            </div>
          </div>
        </div>) : null}

      {compareModal ? (<div className="cmpModalOverlay" role="dialog" aria-modal="true" aria-label={`Compare: ${compareModal.moduleKey}`} onMouseDown={() => setCompareModal(null)}>
          <div className="cmpModalDialog" onMouseDown={(e) => e.stopPropagation()}>
            <div className="cmpModalHeader">
              <div className="cmpModalHeaderLeft">
                <div className="cmpModalTitle">Compare</div>
                <div className="cmpModalSubtitle">
                  Mouse <span style={{ fontFamily: "var(--mono)" }}>{compareModal.mouseId}</span> · Module{" "}
                  <span style={{ fontFamily: "var(--mono)" }}>{compareModal.moduleKey}</span>
                </div>
              </div>
              <button type="button" className="btn rrOverviewBtn" onClick={() => setCompareModal(null)} aria-label="Close compare modal">
                Close
              </button>
            </div>
            <div className="cmpModalBody">
              {(() => {
                const wm = runSummary?.compare_metrics?.within_mouse?.[compareModal.mouseId] as any;
                const key = compareModal.moduleKey;
                const mod = wm?.[key];
                if (!wm)
                    return <div className="cmpEmpty">No compare summary found.</div>;
                if (!mod)
                    return <div className="cmpEmpty">No compare data available for this module.</div>;
                const fake = { [key]: mod } as any;
                const renderKey = key as any;
                return (<div className="cmpModule cmpModule--modal">
                    <div className="cmpModuleBody">
                      
                      {(() => {
                        const fmtNum = (v: number | string | null | undefined): string => v == null ? "—" : typeof v === "number" ? v.toLocaleString() : String(v);
                        const renderStats = (stats: {
                            label: string;
                            value: string | number | null | undefined;
                            hero?: boolean;
                        }[]) => (<div className="cmpStats">
                            {stats.map((s) => (<div key={s.label} className={`cmpStatBlock${s.hero ? " cmpStatHero" : ""}`}>
                                <div className="cmpStatVal">{fmtNum(s.value)}</div>
                                <div className="cmpStatLbl">{s.label}</div>
                              </div>))}
                          </div>);
                        const highlightSampleId = null;
                        const renderPairwise = (pairs: any[]) => (<div className="cmpPairList">
                            {pairs.map((p: any, i: number) => {
                                const rowHighlight = highlightSampleId && (p.sample_a === highlightSampleId || p.sample_b === highlightSampleId);
                                return (<div key={i} className={`cmpPairRow${rowHighlight ? " cmpPairRowHighlight" : ""}`}>
                                  <span className="cmpPairSample">{p.sample_a}</span>
                                  <span className="cmpPairArrow" aria-hidden="true">↔</span>
                                  <span className="cmpPairSample">{p.sample_b}</span>
                                  <span className="cmpPairVal">{fmtNum(p.shared)} shared</span>
                                </div>);
                            })}
                          </div>);
                        const renderPerSample = (label: string, counts: Record<string, number> | undefined) => {
                            if (!counts)
                                return null;
                            const entries = Object.entries(counts).sort((a, b) => a[0].localeCompare(b[0]));
                            if (!entries.length)
                                return null;
                            return (<div className="cmpBreakdown">
                              <div className="cmpBreakdownLbl">{label}</div>
                              <div className="cmpBreakdownItems">
                                {entries.map(([sid, val]) => (<div key={sid} className="cmpBreakdownItem">
                                    <span className="cmpBreakdownId">{sid}</span>
                                    <span className="cmpBreakdownVal">{fmtNum(val)}</span>
                                  </div>))}
                              </div>
                            </div>);
                        };
                        const renderModuleBody = (k: string, m: any): React.ReactNode => {
                            if (!m)
                                return null;
                            switch (k) {
                                case "snv": {
                                    const snv: any = m;
                                    const hasPairwise = Array.isArray(snv.pairwise_shared) && snv.pairwise_shared.length > 0;
                                    if (!hasPairwise)
                                        return <div className="cmpEmpty">No SNV compare data available</div>;
                                    return (<>
                                  {renderStats([{ label: "Pairwise comparisons", value: snv.pairwise_shared.length, hero: true }])}
                                  <div className="cmpSection_">
                                    <div className="cmpSectionLbl">Shared calls by tissue pair</div>
                                    {renderPairwise(snv.pairwise_shared)}
                                  </div>
                                </>);
                                }
                                case "sv": {
                                    const sv: any = m;
                                    const hasAgg = sv.shared != null || sv.private_total != null;
                                    const hasPairwise = Array.isArray(sv.pairwise_shared) && sv.pairwise_shared.length > 0;
                                    if (!hasAgg && !hasPairwise)
                                        return <div className="cmpEmpty">No SV compare data available</div>;
                                    return (<>
                                  {hasAgg && renderStats([
                                            { label: "Shared (all tissues)", value: sv.shared, hero: true },
                                            { label: "Private (total)", value: sv.private_total },
                                        ])}
                                  <div className="cmpCallout cmpCallout--info">
                                    Per-tissue totals in this compare view are compare-basis SV counts from compare inputs, and may differ from high-level sample cards.
                                  </div>
                                  {sv.private_by_sample && renderPerSample("Private by tissue", sv.private_by_sample)}
                                  {sv.per_sample_sv_counts && renderPerSample("Total compare-basis SVs per tissue", sv.per_sample_sv_counts)}
                                  {hasPairwise && (<div className="cmpSection_">
                                      <div className="cmpSectionLbl">Pairwise shared SVs</div>
                                      {renderPairwise(sv.pairwise_shared)}
                                    </div>)}
                                </>);
                                }
                                case "tr": {
                                    const tr: any = m;
                                    const trSamples: string[] = Array.isArray(tr.samples) ? tr.samples : (wm?.samples ?? []);
                                    const hasAnyTrSummary = tr.shared_loci != null || tr.private_total != null || tr.private_by_sample || tr.diff_loci != null || tr.diff_by_sample;
                                    if (!hasAnyTrSummary)
                                        return <div className="cmpEmpty">No TR compare data available</div>;
                                    const discordantLoci = tr.diff_loci != null
                                        ? tr.diff_loci
                                        : (tr.status === "ok" && (tr.shared_loci != null || tr.private_total != null) ? 0 : null);
                                    const discordantBySample = tr.diff_by_sample
                                        ?? (discordantLoci === 0 && trSamples.length > 0
                                            ? trSamples.reduce<Record<string, number>>((acc, sid) => {
                                                acc[sid] = 0;
                                                return acc;
                                            }, {})
                                            : undefined);
                                    const stats: {
                                        label: string;
                                        value: any;
                                        hero?: boolean;
                                    }[] = [];
                                    if (discordantLoci != null)
                                        stats.push({ label: "Discordant loci (shared & different)", value: discordantLoci, hero: true });
                                    if (tr.shared_loci != null)
                                        stats.push({ label: "Shared callable loci (all tissues)", value: tr.shared_loci });
                                    if (tr.private_total != null)
                                        stats.push({ label: "Callable in one tissue only", value: tr.private_total });
                                    return (<>
                                  {renderStats(stats)}
                                  <div className="cmpCallout cmpCallout--info">
                                    TR compare is a cross-tissue analysis over callable loci (non-missing genotype). Shared means callable in all tissues; private means callable in exactly one tissue.
                                    Discordant loci are shared callable loci whose allele lengths differ across tissues. This differs from the per-sample TR card, where expansions/contractions are relative to the reference.
                                  </div>
                                  {discordantBySample && renderPerSample("Discordant loci by tissue", discordantBySample)}
                                  {tr.diff_loci == null && discordantLoci === 0 && (<div className="cmpCallout cmpCallout--info">
                                      No discordant loci detected (fields omitted in compare payload when zero).
                                    </div>)}
                                  {tr.private_by_sample && renderPerSample("Callable in one tissue only (by tissue)", tr.private_by_sample)}
                                </>);
                                }
                                case "methylation": {
                                    const meth: any = m;
                                    const stats: {
                                        label: string;
                                        value: any;
                                        hero?: boolean;
                                    }[] = [];
                                    if (meth.shared_sites != null)
                                        stats.push({ label: "Shared callable sites", value: meth.shared_sites, hero: true });
                                    if (meth.diff_sites != null)
                                        stats.push({ label: "Differential sites", value: meth.diff_sites, hero: true });
                                    if (meth.private_total != null)
                                        stats.push({ label: "Callable in one tissue only", value: meth.private_total });
                                    if (!stats.length && meth.reason)
                                        return <div className="cmpCallout cmpCallout--info">{meth.reason}</div>;
                                    if (!stats.length)
                                        return <div className="cmpEmpty">No methylation compare data available</div>;
                                    return (<>
                                  {renderStats(stats)}
                                  <div className="cmpCallout cmpCallout--info">
                                    "Callable in one tissue only" can reflect callability/coverage differences and is shown as contextual rather than primary biology.
                                  </div>
                                  {meth.diff_by_sample && renderPerSample("Differences by tissue", meth.diff_by_sample)}
                                  {meth.private_by_sample && renderPerSample("Callable in one tissue only (by tissue)", meth.private_by_sample)}
                                </>);
                                }
                                case "mtdna": {
                                    const mt: any = m;
                                    const stats: {
                                        label: string;
                                        value: any;
                                        hero?: boolean;
                                    }[] = [];
                                    if (mt.shared_variants != null)
                                        stats.push({ label: "Shared variants", value: mt.shared_variants, hero: true });
                                    if (mt.private_total != null)
                                        stats.push({ label: "Private (total)", value: mt.private_total });
                                    if (!stats.length)
                                        return <div className="cmpEmpty">No mtDNA compare data available</div>;
                                    return (<>
                                  {mt.mode === "presence_absence" && (<div className="cmpCallout cmpCallout--info">Presence / absence comparison only (heteroplasmy-shift compare is not currently computed)</div>)}
                                  {renderStats(stats)}
                                  {mt.private_by_sample && renderPerSample("Private variants by tissue", mt.private_by_sample)}
                                </>);
                                }
                                default:
                                    return null;
                            }
                        };
                        return <>{renderModuleBody(renderKey, fake[renderKey])}</>;
                    })()}
                    </div>
                  </div>);
            })()}
            </div>
          </div>
        </div>) : null}
    </div>);
}
