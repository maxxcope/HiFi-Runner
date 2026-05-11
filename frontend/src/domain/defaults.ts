import type { RunConfig } from "./types";

// Return the default run form state for new sessions.
export function defaultConfig(): RunConfig {
    return {
        schema_version: 1,
        run: {
            name: "my_run",
            description: "",
            output_root: "",
            mode: "single_mouse",
            dry_run: false,
            max_workers: 8,
            threads_per_task: 4,
            mem_gb: 16,
            fail_fast: true,
        },
        reference: {
            reference_id: "",
            fasta_path: "",
            fai_path: "",
            dict_path: "",
        },
        inputs: {
            entry_mode: "aligned_bam",
            samples_manifest: "",
            hifiraw_root: "",
            aligned_root: "",
            samples: [],
        },
        cohort: {
            mice: [],
            pedigree: { enabled: false, relationships: [] },
        },
        modules: {
            align: { enabled: false, aligner: "pbmm2", preset: "CCS", advanced_flags: "" },
            qc: { enabled: true, tools: ["samtools_stats", "mosdepth"], advanced_flags: "" },
            snv: { enabled: true, caller: "deepvariant", model: "PACBIO", use_gpu: false, advanced_flags: "" },
            sv: { enabled: true, callers: ["pbsv"], advanced_flags: "" },
            cnv: { enabled: false, caller: "hificnv", advanced_flags: "" },
            tr: { enabled: false, caller: "trgt", catalog_path: "", advanced_flags: "" },
            phasing: { enabled: false, tool: "hiphase", advanced_flags: "" },
            methylation: { enabled: false, tool: "modkit", advanced_flags: "" },
            mtdna: { enabled: false, tool: "mito", reference_fa_path: "", advanced_flags: "" },
            compare: { enabled: false, within_mouse: true, pedigree_classify: false, advanced_flags: "" },
        },
        containers: {
            backend: "docker",
            allow_native: true,
            images: {
                deepvariant: "google/deepvariant:1.6.1",
                pbsv: "quay.io/biocontainers/pbsv:2.11.0--h9ee0642_0",
            },
        },
        reporting: {},
    };
}
