# HiFiRunner Pipeline Construction Documentation

## Summary

HiFiRunner is a local web application and execution engine for configuring, launching, monitoring, and reviewing PacBio HiFi analysis runs. It accepts either pre-aligned BAM/BAI inputs or raw HiFi BAM inputs, builds a validated run configuration, freezes that configuration into a reproducible manifest, expands the manifest into a deterministic task graph, and executes the resulting tasks with Docker, Apptainer/Singularity, or selected native Python/host commands.

The pipeline is built around a few core ideas:

- The user-facing run form creates a structured `RunConfig`.
- The backend validates that config against typed Pydantic models and additional biological/workflow rules.
- A run directory is created under the selected output root.
- The config is "frozen" into `run_manifest.json`, which records input paths, reference signatures, module settings, resource choices, hashes, staged reference files, and sample metadata.
- The frozen manifest and YAML module/artifact specs are expanded into a deterministic directed acyclic graph of `TaskDef` nodes.
- Each task is rendered into a concrete `RunnerSpec`, which contains the backend, image, command, mounts, environment, workdir, and runtime labels.
- The executor schedules tasks according to graph dependencies plus CPU, RAM, GPU, and IO budgets.
- State is persisted continuously in `run_state.json`; logs, per-task metadata, resource usage, performance data, reports, plots, and provenance are written inside the run directory.

In practical terms, HiFiRunner is not a single monolithic shell script. It is a web-driven orchestration layer that converts a user's biological analysis request into a reproducible on-disk run package and then launches individual tools as graph tasks. The major tools currently represented include `pbmm2`, `samtools`, `mosdepth`, DeepVariant, `pbsv`, HiFiCNV, TRGT, HiPhase, Modkit, Himito, custom comparison code, and custom report/plot generation.

## System Shape

The repository is split into a backend, frontend, and declarative documentation/spec layer.

Important directories:

- `backend/app`: FastAPI backend, Pydantic models, project/file browsing, run creation, run launch, state APIs, log APIs, artifact APIs.
- `backend/app/engine`: Pipeline construction and execution engine.
- `documentation`: YAML contracts for modules and artifacts.
- `frontend/src`: React application that guides users through project/run setup, calls backend APIs, and displays run state, logs, artifacts, plots, and summaries.
- Runtime output root, usually under `/data1/HiFiRunner_home/projects/runs`: persistent run directories containing configs, manifests, logs, data, reports, provenance, and internal task metadata.

HiFiRunner expects shared server usage. `HIFIRUNNER_HOME` is normally `/data1/HiFiRunner_home`, and input/reference data is normally under `/data1/HiFiRunner_Data`. The backend can fall back to a repo-local home, but it warns because Docker bind mounts may not work correctly in that mode.

## High-Level Run Lifecycle

1. User opens the frontend and creates or opens a project.
2. User creates a new run and fills in run metadata, input mode, reference paths, samples, cohort/pedigree information, and module choices.
3. Frontend sends the config to backend validation through `/api/validate`.
4. Frontend launches the run through `/api/run/launch`, or freezes first through `/api/run/freeze` and later launches from the frozen run directory.
5. Backend validates the config again.
6. Backend checks the global active-run lock so only one run executes at a time on the shared instance.
7. Backend creates a run directory scaffold with `run_config.yaml`, placeholder `run_manifest.json`, placeholder `run_state.json`, `logs`, `data`, `reports`, `provenance`, and `_internal` directories.
8. Backend loads the YAML module/artifact specs from `documentation/`.
9. Backend freezes the manifest:
   - validates input BAM/BAI paths;
   - stages or links/copies reference files;
   - computes BAM header signatures and reference header signatures;
   - detects MM/ML methylation tags;
   - materializes resource settings;
   - stages auxiliary module files such as TR catalog, mtDNA reference, and CNV BEDs;
   - writes `run_manifest.json` and provenance JSON.
10. Backend builds a deterministic task graph from manifest plus specs.
11. Backend computes task signatures and writes `_internal/task_graph.json` and `_internal/task_signatures.json`.
12. Backend initializes `run_state.json` with all tasks pending.
13. Backend starts execution in a background thread.
14. Executor preflights required container images, input paths, output directories, and mount coverage.
15. Executor schedules runnable tasks when dependencies are satisfied and resource budgets permit.
16. Each launched task writes stdout, stderr, task metadata, performance entries, and state transitions.
17. On completion, report aggregation and module metric aggregation run, then final state becomes `DONE`, `ERROR`, `CANCELLED`, `SOFT_FAIL`, or a mixture of task states with run-level status.

## User-Facing Configuration Model

The canonical backend schema is `RunConfig` in `backend/app/models.py`.

Top-level fields:

- `schema_version`: currently must be `1`.
- `run`: run name, output root, mode, dry-run flag, worker count, default threads/memory, and fail-fast behavior.
- `reference`: reference ID, FASTA path, optional FAI path, optional sequence dictionary.
- `inputs`: entry mode, input roots, optional samples manifest, and samples.
- `cohort`: mouse/tissue definitions plus optional pedigree relationships.
- `modules`: per-module options and enablement flags.
- `containers`: backend selection, native allowance, and image metadata.
- `reporting`: currently a placeholder section.

Supported entry modes:

- `aligned_bam`: samples already point at aligned BAMs and BAIs. `align` must be disabled.
- `raw_hifi`: samples point at raw HiFi reads. `align` must be enabled and a reference FASTA is required.

Supported run modes:

- `single_mouse`: usually one mouse, optionally multiple tissues/samples.
- `cohort`: multiple mice and optional pedigree classification.

Validation enforces:

- output root exists;
- run worker/thread/memory values are positive;
- reference ID is present;
- at least one module is enabled;
- raw HiFi mode has `hifiraw_root`, reference FASTA, and alignment enabled;
- aligned BAM mode has alignment disabled;
- SNV, SV, and TR have reference FASTA when enabled;
- TR has a catalog path when enabled;
- mtDNA has an mtDNA reference FASTA when enabled;
- compare has at least one usable upstream module and at least one comparison mode;
- within-mouse compare has at least one mouse with two or more samples;
- pedigree compare has `cohort.pedigree.enabled`, relationship entries, and at least one child/mother/father matched tissue trio;
- sample IDs are unique and each sample has mouse, tissue, and BAM path.

## Frontend Role

The frontend is a React application. Its default configuration is defined in `frontend/src/domain/defaults.ts`. By default it starts with:

- `aligned_bam` entry mode;
- `qc`, `snv`, and `sv` enabled;
- Docker backend;
- DeepVariant and pbsv image labels in the default config;
- compare disabled in the frontend defaults, even though the YAML spec declares compare as enabled by default.

The frontend API wrapper in `frontend/src/domain/api.ts` maps UI actions to backend endpoints:

- `validateConfig` calls `/api/validate`.
- `exportYaml` calls `/api/export/yaml`.
- `createRun` calls `/api/run/launch`.
- `freezeRun` calls `/api/run/freeze`.
- `launchRunFromDir` calls `/api/run/launch` with a frozen `run_dir`.
- `readRunState` polls `/api/run/state`.
- `readRunLogs` reads `/api/run/logs`.
- `readRunManifest` and `readTaskGraph` expose frozen construction artifacts.
- artifact and bundle helpers call `/api/run/artifact`, `/api/run/artifact-list`, and `/api/run/artifact-bundle`.
- system vitals and container stats come from `/api/system/vitals` and `/api/run/container-stats`.

The frontend does not execute pipeline tools. It builds configuration, calls the backend, and renders persisted backend state.

## Backend API Surfaces

The FastAPI app is in `backend/app/main.py`.

Core run endpoints:

- `GET /api/health`: simple liveness probe.
- `GET /api/run/active`: reports active shared run lock status.
- `POST /api/validate`: validates a submitted config.
- `POST /api/export/yaml`: normalizes and returns config YAML.
- `POST /api/run/create`: creates a run directory and initial metadata only.
- `POST /api/run/freeze`: creates a run directory, freezes manifest, builds task graph, computes signatures, and initializes state.
- `POST /api/run/launch`: validates, prepares or loads a frozen run, acquires active-run lock, and starts background execution.
- `GET /api/run/config/yaml`: reads `run_config.yaml`.
- `GET /api/run/manifest`: reads `run_manifest.json`.
- `GET /api/run/task_graph`: reads `_internal/task_graph.json`.
- `GET /api/run/state`: reads `run_state.json`.
- `GET /api/run/logs`: tails merged or selected task logs.
- `GET /api/run/summary`: reads `reports/summary.json`.
- `POST /api/run/plots/generate`: creates plots after summary exists.
- `GET /api/run/artifact`: returns one artifact file.
- `GET /api/run/artifact-list`: lists module artifacts using the spec.
- `GET /api/run/artifact-bundle`: zips selected artifacts.
- `GET /api/run/container-stats`: reads Docker runtime stats by run label.
- `GET /api/system/vitals`: returns CPU, RAM, optional GPU, and IO wait vitals.
- `GET /api/runs`: lists run folders under an output root.
- `POST /api/run/delete`: kills run containers if needed and deletes/quarantines a run directory.

The API also exposes project and filesystem browsing endpoints. Those support the UI but are outside the execution engine itself.

## Active Run Lock

HiFiRunner is designed as a shared instance, so it allows only one active run at a time. The lock is implemented in `backend/app/active_run.py`.

Files:

- `active_run.json`: records the active run ID, run directory, owner PID, acquisition time, and backend instance ID.
- `.active_run.guard.lock`: file-lock guard used with `fcntl.flock` to serialize lock updates.

The lock reconciliation logic:

- removes invalid lock records;
- clears locks for terminal run states `DONE`, `ERROR`, or `CANCELLED`;
- treats a `RUNNING` lock as healthy if the owner PID is alive or the state heartbeat is recent;
- treats `NOT_STARTED` or unknown states as stale if owner PID is gone and the record/state has aged past the stale threshold;
- returns conflict status to `/api/run/freeze` and `/api/run/launch` if another run is active.

Default stale threshold is 180 seconds.

## Run Directory Construction

Run directories are created by `create_run_folder` in `backend/app/run_layout.py`.

Run IDs are timestamped and slugged:

```text
YYYY-MM-DDTHH-MM-SSZ_hifirunner_<safe_run_name>
```

The initial scaffold contains:

- `run_config.yaml`: user-selected run config.
- `run_manifest.json`: placeholder metadata, later replaced by frozen manifest.
- `run_state.json`: initial run state, later replaced by task-level state.
- `logs/engine.log`: engine lifecycle log.
- `logs/tasks/`: task stdout/stderr/meta logs.
- `provenance/software_versions.json`: placeholder software metadata.
- `provenance/commands.tsv`: command provenance header.
- `data/samples/`: sample-level outputs.
- `data/cohort/compare/within_mouse/`: within-mouse comparison outputs.
- `data/cohort/compare/pedigree/`: pedigree comparison outputs.
- `data/cohort/compare/reports/`: comparison reports.
- `reports/summary.json`: placeholder summary, later rewritten by report task and aggregators.
- `reports/plots/`: generated plot images and indexes.
- `_internal/task_graph.json`: task graph written during freeze.
- `_internal/task_signatures.json`: task cache signatures.
- `_internal/done/`: per-task done sentinels for cache reuse.

## Declarative Specs

The spec layer lives in `documentation/modules.yaml` and `documentation/artifacts.yaml`.

`modules.yaml` declares:

- module order;
- module scope (`sample` or `cohort`);
- description;
- default enablement;
- forced behavior rules;
- required upstream modules;
- required artifacts;
- optional artifacts;
- produced artifacts;
- eligibility rules;
- default params.

Current module order:

1. `align`
2. `qc`
3. `toolcheck`
4. `snv`
5. `sv`
6. `cnv`
7. `tr`
8. `phasing`
9. `methylation`
10. `mtdna`
11. `compare`

`artifacts.yaml` declares:

- artifact keys;
- artifact kind;
- scope;
- run-root-relative paths, prefixes, globs, and indexes;
- aliases;
- virtual inputs;
- producing module;
- consuming modules;
- notes and optionality.

The spec loader validates:

- modules and artifact YAML parse into typed Pydantic models;
- `module_keys_order` matches mapping order;
- module artifact references point to known artifact keys, external inputs, or virtual inputs;
- artifact paths are run-root-relative, not absolute;
- artifact placeholders are limited to known tokens such as `{sample_id}`, `{cohort_id}`, and `{run_id}`.

The planner uses these specs for artifact path resolution, expected output lists, and module/task construction. The artifact list API also uses them to find completed output files for the UI.

## Manifest Freeze

The manifest freeze step is implemented in `backend/app/engine/manifest.py`. It turns an editable user config into the stable, reproducible `run_manifest.json` that all later stages consume.

Freeze responsibilities:

- ensure the run directory exists;
- require `samtools` for BAM/reference signature work;
- stage the reference FASTA into `reference/reference.fasta`;
- resolve or generate `reference/reference.fasta.fai`;
- optionally stage `reference/reference.dict`;
- compute reference header signature from the FAI;
- compute reference FASTA MD5;
- validate sample BAM paths;
- normalize or infer BAI paths;
- require BAI files for `aligned_bam` mode;
- compute BAM header signatures;
- detect MM/ML tags for methylation eligibility;
- record BAM/BAI file sizes in `workload_meta`;
- reject mixed sample reference signatures;
- reject BAM/reference mismatch when a source FAI is available and entry mode is not `raw_hifi`;
- sort samples, mice, tissues, and pedigree relationships for deterministic output;
- materialize per-module thread settings through the resource policy layer;
- stage TR catalog as `reference/tr_catalog.bed`;
- stage mtDNA reference as `reference/mito_reference.fa`;
- stage CNV exclude/expected-copy-number BEDs as `reference/exclude.bed` and `reference/expected_cn.bed`;
- compute config hash and spec hash;
- write provenance files.

The frozen manifest includes:

- `schema_version`;
- `workload_meta`;
- `run` block with run ID, output root, mode, entry mode, fail-fast, max workers, default threads, and memory;
- `reference` block with source paths, staged FAI path, MD5, and header signature;
- `inputs` block with root paths and entry mode;
- `cohort` block;
- materialized `modules` block;
- `containers` block;
- sorted `samples` list with tags and signatures;
- spec version metadata;
- hashes.

This file is the source of truth for execution. After freeze, the executor does not consult the mutable UI state except when launch is called with a fresh config to create a new frozen run.

## Task Graph Construction

Task graph construction is implemented in `backend/app/engine/planner.py`.

The planner emits:

- `TaskDef` nodes;
- dependency edges;
- a determinism hash over sorted nodes and sorted edges.

Each `TaskDef` contains:

- `task_id`;
- `module_name`;
- `scope_key`;
- `inputs`;
- `outputs`;
- `params`;
- `resources`;
- `runner_key`.

Task IDs are built as:

```text
<kind>__<scope_key>
```

Examples:

- `validate_inputs__sampleA`
- `qc__sampleA`
- `snv_make_examples__sampleA`
- `snv_call_variants__sampleA`
- `snv_postprocess__sampleA`
- `sv_pbsv_discover__sampleA__0000_chr1_...`
- `sv_call__cohort`
- `compare__cohort`
- `report__cohort`

The planner always creates `validate_inputs` tasks for every sample. For `raw_hifi`, alignment tasks are inserted and downstream analysis uses the run-local aligned BAM/BAI. For `aligned_bam`, downstream analysis uses the external BAM/BAI paths recorded on the samples.

Reference indexing is added when a reference FASTA exists but no FAI path is available.

Important dependency patterns:

- sample validation precedes all sample tasks;
- alignment precedes all analysis tasks in raw mode;
- QC can gate SNV, SV, CNV, TR, methylation, mtDNA, and report;
- SNV is a three-task chain: make examples, call variants, postprocess;
- phasing depends on SNV outputs;
- CNV optionally consumes SNV VCFs when SNV is enabled;
- SV discover tasks precede sample-level and cohort-level pbsv call tasks;
- SV call precedes SV index;
- compare depends on available variant modules;
- report depends on QC and enabled output modules.

The graph is written to `_internal/task_graph.json`.

## Module Construction Details

### Alignment

Module key: `align`

Runner key: `align`

Tool: `pbmm2`

Input mode: required only for `raw_hifi`.

The renderer builds a `pbmm2 align` command against staged `reference/reference.fasta`. It uses PacBio CCS preset, sorting, sample naming, and the task thread count. Output is written under:

```text
data/samples/{sample_id}/align/{sample_id}.sorted.bam
data/samples/{sample_id}/align/{sample_id}.sorted.bam.bai
```

### QC

Module key: `qc`

Runner key: `qc`

Tools: `samtools` and `mosdepth`

QC can run natively or through Docker. In Docker mode the renderer creates a prebuilt shell command that may launch separate pinned containers for `samtools` and `mosdepth`. Outputs include flagstat, idxstats, samtools stats, mosdepth files, and engine-generated `qc_sanity.json`.

After a successful QC task, the executor calls `write_qc_sanity`. If configured thresholds fail, the task is converted to `ERROR`, downstream tasks are cancelled, and run state is updated.

### Toolcheck

Module key: `toolcheck`

Runner key: `toolcheck`

Tool: `samtools idxstats`

This is a lightweight diagnostic module that writes:

```text
data/samples/{sample_id}/toolcheck/idxstats.txt
```

It is rendered as a native command.

### SNV

Module key: `snv`

Runner keys:

- `snv_make_examples`
- `snv_call_variants`
- `snv_postprocess`

Tool: DeepVariant `1.6.1`

SNV uses a three-stage plan per sample:

1. `make_examples` creates sharded examples and gVCF TFRecords.
2. `call_variants` creates call variant TFRecord output. It may use GPU if `use_gpu` is enabled.
3. `postprocess_variants` creates final VCF and gVCF files.

Important outputs:

```text
data/samples/{sample_id}/snv/intermediate/make_examples.tfrecord-*-of-*.gz
data/samples/{sample_id}/snv/intermediate/gvcf.tfrecord-*-of-*.gz
data/samples/{sample_id}/snv/intermediate/call_variants_output.tfrecord.gz
data/samples/{sample_id}/snv/deepvariant.vcf.gz
data/samples/{sample_id}/snv/deepvariant.vcf.gz.tbi
data/samples/{sample_id}/snv/deepvariant.g.vcf.gz
data/samples/{sample_id}/snv/deepvariant.g.vcf.gz.tbi
```

The planner sets make_examples shard count from the resolved thread count. The executor has special scheduling behavior to keep GPU calling prioritized and to avoid letting too many completed make_examples tasks pile up before call_variants can consume them.

### SV

Module key: `sv`

Runner keys:

- `sv_discover`
- `sv_call`
- `sv_index`

Tooling: `pbsv`, `bcftools`, `tabix`

The current active caller path is pbsv.

SV planning first derives discover regions. Region sources are attempted in order:

1. manifest FAI path;
2. staged `reference/reference.fasta.fai`;
3. input BAM headers, optionally ordered by FASTA contig order;
4. FASTA contig names only.

Large contigs are windowed:

- large contig threshold: `150,000,000` bp;
- window size: `25,000,000` bp.

The region plan is written to:

```text
logs/sv_discover_region_plan.json
```

For every sample and every region, the planner emits a `pbsv discover` task that writes a region `.svsig.gz` file. It then emits:

- sample-level `pbsv call`;
- sample-level VCF bgzip/tabix;
- cohort-level `pbsv call`;
- cohort-level VCF bgzip/tabix.

Important outputs:

```text
data/samples/{sample_id}/sv/pbsv/regions/*.svsig.gz
data/samples/{sample_id}/sv/pbsv/{sample_id}.sv.vcf
data/samples/{sample_id}/sv/pbsv/{sample_id}.sv.vcf.gz
data/samples/{sample_id}/sv/pbsv/{sample_id}.sv.vcf.gz.tbi
data/cohort/sv/pbsv/pbsv.sv.vcf
data/cohort/sv/pbsv/pbsv.sv.vcf.gz
data/cohort/sv/pbsv/pbsv.sv.vcf.gz.tbi
```

SV renderers add structured `hifirunner_*` stderr lines and executor footers to make memory, signal, region, and pbsv failure diagnosis easier.

### CNV

Module key: `cnv`

Runner key: `cnv`

Tool: HiFiCNV

CNV runs per sample from aligned BAM input. If SNV is enabled, the SNV VCF is passed as MAF input. Optional staged reference files can include:

- `reference/exclude.bed`;
- `reference/expected_cn.bed`.

CNV can soft-fail when the tool reports no usable bins for haploid depth estimation. In that case the executor records `SOFT_FAIL` instead of treating the entire run as a hard failure.

### Tandem Repeats

Module key: `tr`

Runner key: `tr`

Tool: TRGT

TR requires a reference FASTA and a TR catalog path. The catalog is staged as:

```text
reference/tr_catalog.bed
```

Before rendering the command, the code calls coordinate normalization logic so catalog contig naming can match the reference when possible.

TR can soft-fail on coordinate naming mismatch. The executor records a clear failure reason instead of a generic task error.

### Phasing

Module key: `phasing`

Runner key: `phasing`

Tool: HiPhase

Phasing depends on SNV outputs and aligned BAM/BAI. It writes phased VCF, tabix index, block data, and summary data under:

```text
data/samples/{sample_id}/phasing/
```

At run finalization, phasing metrics are aggregated into the run summary when available.

### Methylation

Module key: `methylation`

Runner key: `methylation`

Tool: Modkit plus native Python orchestration.

Methylation eligibility is determined during manifest freeze by detecting MM/ML tags in each BAM. If methylation is requested and a sample has no MM/ML tags:

- with fail-fast enabled, planning raises an error;
- otherwise the sample is skipped.

The renderer runs native Python code that calls `run_methylation`. That function:

- discovers MM codes from the BAM using `pysam` or a `samtools view` fallback;
- writes `tag_count.txt`;
- writes `discovered_mod_groups.tsv`;
- runs an unfiltered Modkit pileup;
- computes CpG sites from staged `reference/reference.fasta`;
- filters pileup rows to CpG positions;
- writes `{sample_id}_methylation.bed`;
- writes `global_metrics.json`;
- writes `methylation_run_status.json`;
- preserves Modkit logs.

If no MM/ML tags are found, it writes empty/nullable metrics and exits successfully.

### mtDNA

Module key: `mtdna`

Runner keys:

- `mtdna_extract`
- `mtdna`

Tools: `samtools`, Himito

mtDNA requires a separate mtDNA reference FASTA, staged as:

```text
reference/mito_reference.fa
```

The extract task scans `samtools idxstats` for common mitochondrial contig names and selected `NC_*` patterns. If no mitochondrial contig is found, extraction emits a soft-fail marker. The executor converts both extract and downstream mtDNA call to `SOFT_FAIL` and writes `mtdna_soft_skip.json`.

If extraction succeeds, Himito builds and calls variants, then a Python summary script writes:

```text
data/samples/{sample_id}/mt/variants.vcf.gz
data/samples/{sample_id}/mt/variants.vcf.gz.tbi
data/samples/{sample_id}/mt/heteroplasmy.tsv.gz
data/samples/{sample_id}/mt/summary.json
```

### Compare

Module key: `compare`

Runner key: `compare`

Compare is native Python, not a containerized tool. It calls `app.engine.compare.run_compare`.

Supported comparison modes:

- within-mouse cross-sample/cross-tissue comparisons;
- pedigree classification when child/mother/father matched tissue trios exist.

The compare task gathers outputs from enabled variant modules. It includes defensive checks that disable SNV or SV comparison when expected upstream artifacts are absent.

Outputs are written under:

```text
data/cohort/compare/within_mouse/
data/cohort/compare/pedigree/
data/cohort/compare/reports/
```

### Report

Runner key: `report`

Report generation is native Python. It calls `write_report_summary` and then attempts plot generation. Plot failures are non-fatal.

Important outputs:

```text
reports/summary.json
reports/summary.md
reports/plots/
```

After executor shutdown, several module-specific aggregators also attempt to merge metrics into the run summary:

- phasing;
- methylation;
- mtDNA;
- CNV.

## Resource Model

Resource defaults live in `backend/app/engine/resource_utils.py`.

Global budgets:

- CPU reserve: 8 logical cores left unused.
- RAM budget: 240 GiB.
- GPU budget: 1.
- IO budget: 4.
- recommended max workers: 64.
- maximum completed SNV make_examples tasks ahead of call_variants: 2.

Task resource profiles are keyed by runner key. Examples:

- `align`: 24 threads, 64 GiB, 0 GPU, 1 IO.
- `snv_make_examples`: 32 threads, 64 GiB, 0 GPU, 1 IO.
- `snv_call_variants`: 8 threads, 64 GiB, 1 GPU, 0 IO.
- `snv_postprocess`: 8 threads, 96 GiB, 0 GPU, 0 IO.
- `sv_discover`: 16 threads, 100 GiB, 0 GPU, 0 IO.
- `sv_call`: 16 threads, 224 GiB, 0 GPU, 0 IO.
- `cnv`: 16 threads, 32 GiB, 0 GPU, 0 IO.
- `phasing`: 16 threads, 96 GiB, 0 GPU, 0 IO.
- `methylation`: 16 threads, 64 GiB, 0 GPU, 1 IO.

The planner resolves each task's resource request through the resource policy layer. During execution, the scheduler sums currently running task resource requests and only admits a ready task when it fits within available CPU, memory, GPU, and IO budgets.

Docker tasks receive a memory limit based on the task's `mem_gb`.

## Runtime Path Mapping

Container path mapping is built in `backend/app/engine/path_mapping.py`.

Every task gets run-local roots:

- host `run_dir/data` maps to container `/data`;
- host `run_dir/reference` maps to container `/reference`.

External inputs are mounted read-only under generated paths:

```text
/external/input0
/external/input1
...
```

When possible, external roots are chosen from `manifest.inputs.aligned_root` or `manifest.inputs.hifiraw_root`; otherwise the parent directory of each external input is mounted. Roots are ordered most-specific first so path translation is deterministic.

The executor validates Docker mount coverage before launching a task. If a task input is not covered by any Docker mount, the task fails during preflight with a clear message.

## Runner Specs and Commands

Task rendering happens in `backend/app/engine/renderers.py`. Each task runner key maps to one renderer in the `RENDERERS` table.

A renderer returns a `RunnerSpec`:

- `backend`: `docker`, `apptainer`, `singularity`, or `none`;
- `image`: container image when needed;
- `command`: argv or shell command;
- `mounts`: host/container mount list;
- `workdir`;
- `env`;
- optional Docker GPU arguments;
- optional required image list;
- optional Docker memory limit;
- run/task labels used for Docker cleanup and stats.

`backend/app/engine/runner.py` converts `RunnerSpec` into actual commands:

- `none`: direct host command.
- `docker`: `docker run --rm`, current UID/GID, run label, generated container name, optional GPU args, optional memory limit, mounts, workdir, env, image, command.
- `apptainer`/`singularity`: `exec --cleanenv`, bind mounts, env, workdir, and `docker://` image references when needed.

The executor uses `subprocess.Popen` for task processes so stdout/stderr can be streamed to files and state can be updated while tasks run.

## Executor Scheduling

Execution is implemented in `backend/app/engine/executor.py`.

At startup, `execute_run`:

- initializes `RunState` as `RUNNING`;
- computes initial ETA;
- writes run state;
- ensures `data` and `reference` roots exist;
- preflights container images when using a container backend;
- builds predecessor/successor maps from graph edges;
- initializes ready and running task collections;
- starts progress observer and heartbeat threads;
- starts module resource usage logging.

The main scheduling loop:

- periodically enforces launch invariants;
- periodically updates ETA;
- samples resource usage;
- exits on abort;
- calculates running CPU/RAM/GPU/IO usage;
- prioritizes GPU `snv_call_variants` when a GPU is free;
- prioritizes `snv_make_examples` while not too far ahead of call_variants;
- enforces module exclusivity for heavy `snv` and `sv` work;
- applies a CPU headroom guard for pending SNV make_examples tasks;
- skips cached tasks if signatures and outputs match;
- handles mtDNA soft-skip propagation;
- supports dry-run task materialization;
- submits real tasks to a `ThreadPoolExecutor`;
- advances downstream tasks when predecessors finish.

Task states used by the executor include:

- `PENDING`;
- `READY`;
- `LAUNCHING`;
- `RUNNING`;
- `DONE`;
- `ERROR`;
- `CANCELLED`;
- `SOFT_FAIL`;
- `SKIPPED_CACHED`.

## Caching and Signatures

Task signatures are implemented in `backend/app/engine/signatures.py`.

The system computes:

- manifest SHA over the full frozen manifest;
- per-task SHA over module name, runner key, params, resources, inputs, outputs, reference header signature, image, rendered command, and spec versions.

Signatures are written to:

```text
_internal/task_signatures.json
```

When a task completes successfully, the executor writes:

```text
_internal/done/{task_id}.json
```

The done sentinel stores the task ID, signature, outputs, and timestamp. On later scheduling passes, a task can be marked `SKIPPED_CACHED` if:

- caching is not disabled with `HIFIRUNNER_DISABLE_CACHE`;
- a matching done sentinel exists;
- the signature matches;
- all outputs still exist;
- special DeepVariant call_variants output resolution succeeds when applicable.

Because run IDs are unique, caching primarily supports resumed/frozen run directories rather than cross-run global cache reuse.

## State, Logs, and Observability

`run_state.json` is the main monitor file. It is written atomically by `write_run_state` and includes:

- run ID;
- created and updated timestamps;
- overall state;
- abort flags;
- task map;
- per-task status, timestamps, exit code, error, failure reason, and progress percent;
- estimated seconds remaining.

Logs:

- `logs/engine.log`: executor lifecycle, preflight, command launches, queue/block reasons, errors, cache skips, and other engine messages.
- `logs/tasks/{task_id}.stdout.log`: task stdout.
- `logs/tasks/{task_id}.stderr.log`: sanitized task stderr.
- `logs/tasks/{task_id}.meta.json`: task metadata, command, resources, image, backend, timing, exit code, status, and failure reason.
- `logs/performance.csv`: task runtime records.
- `logs/resource_usage/module_resource_timeline.jsonl`: launch/start/sample/finish resource timeline.
- `logs/resource_usage/module_resource_summary.json`: per-task requested resources and observed peaks/averages.
- `logs/sv_discover_region_plan.json`: SV sharding metadata.

Progress observer:

- estimates progress by output size for alignment;
- counts DeepVariant make_examples shards;
- scans QC output files;
- estimates SV discover progress by output/input size;
- increments zone-based progress for SNV call/postprocess and SV call/index.

Heartbeat thread:

- writes state every few seconds while running;
- refreshes ETA;
- keeps active-run lock reconciliation informed that the run is still alive.

Resource usage logger:

- records task launches and finishes;
- samples Docker stats when a container name is known;
- falls back to process stats through `psutil` for native tasks;
- records host available RAM, IO wait, and disk IO counters when available.

## Error Handling

The executor distinguishes hard failures from expected biological or data-condition skips.

Hard failures:

- missing container image;
- missing input path;
- missing mount coverage;
- command construction error;
- tool non-zero exit without a recognized soft-fail marker;
- QC sanity threshold failure;
- reference mismatch;
- mixed sample header signatures.

Soft failures:

- CNV no usable bins for haploid depth estimation;
- TRGT coordinate naming mismatch;
- mtDNA extract could not find a mitochondrial contig;
- downstream mtDNA call skipped because extract soft-failed.

SV failure summaries are enriched with:

- signal-based hints for common exit codes such as 137, 143, 139, 130, and 132;
- OOM-related stderr matching;
- pbsv executor footer data;
- task memory and Docker memory limit.

`fail_fast` behavior:

- if enabled, the first hard failure cancels pending tasks;
- downstream tasks are cancelled after their dependency fails;
- state records the task that triggered abort.

Manual/active run abort:

- `kill_run` sets abort flags;
- requests an abort marker;
- stops observers;
- kills Docker containers labeled with the run ID.

## Containers and Images

Pinned images are mostly declared in renderer code:

- `pbmm2`: `quay.io/biocontainers/pbmm2:1.13.0--h9ee0642_0`
- `samtools`: `quay.io/biocontainers/samtools:1.20--h50ea8bc_0`
- `mosdepth`: `quay.io/biocontainers/mosdepth:0.3.12--h0ec343a_0`
- `pbsv`: `quay.io/biocontainers/pbsv:2.11.0--h9ee0642_0`
- `bcftools`: `quay.io/biocontainers/bcftools:1.19--h8b25389_1`
- `sawfish`: `quay.io/biocontainers/sawfish:0.12.3--h9ee0642_0`
- `hiphase`: `quay.io/biocontainers/hiphase:1.5.0--h9ee0642_0`
- `ont-modkit`: `quay.io/biocontainers/ont-modkit:0.6.0--hcdda2d0_0`
- `himito`: `hangsuunc/himito:v2`
- `trgt`: `quay.io/biocontainers/trgt:1.2.0--h9ee0642_0`
- `hificnv`: `quay.io/biocontainers/hificnv:1.0.0--h9ee0642_0`
- DeepVariant CPU: `google/deepvariant:1.6.1`
- DeepVariant GPU: `google/deepvariant:1.6.1-gpu`

Container image preflight checks local Docker image availability before the first task starts. Missing images cause an immediate run error with suggested `docker pull` commands.

Docker containers are labeled:

```text
hifirunner_run_id=<run_id>
```

That label powers container stats, cleanup, and kill behavior.

## Artifact Discovery and Downloads

The artifact list logic is in `backend/app/engine/artifact_list.py`.

Given a module, sample ID, cohort ID, and scope, it:

- normalizes module aliases such as `alignment` to `align` and `trgt` to `tr`;
- scans artifacts declared as produced by that module;
- resolves sample/cohort placeholders;
- includes expected files that exist;
- scans relevant output directories for additional files;
- returns sorted `{path, name}` entries.

The backend can also stream a selected artifact or create a zip bundle of allowed artifact paths. Path traversal is blocked by run-directory-safe path resolution.

## Reports and Plots

The report task writes run-level summaries. Additional post-run aggregators enrich the same summary file with module-specific metrics when they can parse outputs.

Plot generation can run:

- during the report task;
- later through `/api/run/plots/generate`.

The plots endpoint requires `reports/summary.json`. It reads the manifest and summary, then writes plot files and per-sample/module plot indexes under:

```text
reports/plots/{sample_id}/{module_key}/index.json
```

Plot generation failures are generally treated as non-fatal to avoid failing an otherwise complete analysis run.

## Project and Filesystem Browsing Support

HiFiRunner projects live under `HIFIRUNNER_HOME`. Browse roots are controlled by `roots.json`, normally:

```text
/data1/HiFiRunner_home/roots.json
```

The file browser only permits paths under allowed roots. This is important because users select reference files, BAMs, and output roots from the web UI. Invalid JSON, unreadable paths, or missing roots break browse behavior until fixed and backend is restarted.

## Environment and Deployment Notes

Expected base tools:

- `micromamba`;
- Python 3.9 backend environment;
- `node` and `npm`;
- Docker access for container execution;
- `samtools` on host for manifest freeze and some native fallback paths.

Shared server conventions:

- `HIFIRUNNER_HOME=/data1/HiFiRunner_home`
- input/reference data root `/data1/HiFiRunner_Data`
- BAMs under `/data1/HiFiRunner_Data/bam`
- references under `/data1/HiFiRunner_Data/references`

Startup:

```bash
./dev_up.sh
```

Shutdown:

```bash
./dev_down.sh
```

On the shared server, only approved maintainers should start or stop the shared instance. Other users should connect to the existing instance using the instructions printed by `dev_up.sh`.

## Important Files for Engineers

Core backend:

- `backend/app/main.py`: API endpoints and run launch orchestration.
- `backend/app/models.py`: run config schema and validation rules.
- `backend/app/run_layout.py`: run directory creation.
- `backend/app/active_run.py`: shared active-run lock.

Engine:

- `backend/app/engine/manifest.py`: freeze config into manifest.
- `backend/app/engine/planner.py`: build task graph.
- `backend/app/engine/renderers.py`: convert tasks into commands.
- `backend/app/engine/runner.py`: build container/native command lines.
- `backend/app/engine/executor.py`: schedule and execute tasks.
- `backend/app/engine/state.py`: run state model and atomic writes.
- `backend/app/engine/signatures.py`: task signatures and cache sentinels.
- `backend/app/engine/path_mapping.py`: host/container path mapping.
- `backend/app/engine/resource_utils.py`: resource budgets and default profiles.
- `backend/app/engine/module_resource_usage.py`: runtime resource logging.
- `backend/app/engine/artifact_list.py`: artifact discovery for UI/API.
- `backend/app/engine/methylation_runner.py`: methylation module internals.

Specs:

- `documentation/modules.yaml`: module contract.
- `documentation/artifacts.yaml`: artifact contract.

Frontend:

- `frontend/src/domain/defaults.ts`: default run form config.
- `frontend/src/domain/api.ts`: API client functions.
- `frontend/src/ui/panes/CreateRunPane.tsx`: run creation UI.
- `frontend/src/ui/pages/RunResultPage.tsx`: run result/monitor UI.

## How to Add or Modify a Module

An engineer adding a new module typically needs to update several layers.

1. Add the module to `documentation/modules.yaml`.

Include:

- module order entry;
- scope;
- description;
- default enablement;
- required modules/artifacts;
- produced artifacts;
- params.

2. Add produced outputs to `documentation/artifacts.yaml`.

Use run-root-relative paths and only allowed placeholders. Define indexes and aliases when needed.

3. Extend backend config validation if the module has required user inputs.

Edit `RunConfig.validate_spec_rules` in `backend/app/models.py`.

4. Extend manifest freeze if the module needs staged reference files, metadata, eligibility probes, or workload metadata.

Edit `backend/app/engine/manifest.py`.

5. Extend the planner.

Add tasks, dependencies, inputs, outputs, params, resources, and runner keys in `build_task_graph`.

6. Add resource defaults.

Add a runner-key entry to `TASK_RESOURCE_PROFILES` in `resource_utils.py` if the task needs meaningful scheduling resources.

7. Add a renderer.

Create `render_<runner_key>` in `renderers.py` and add it to the `RENDERERS` map. The renderer must return a complete `RunnerSpec`.

8. Add metric aggregation/reporting if the module should appear in `reports/summary.json`.

This may require changes to report, plot, API typing, and frontend display components.

9. Add tests.

At minimum, test manifest freeze and task graph construction. For higher-risk modules, add executor dry-run or targeted unit tests around path rendering and artifact discovery.

## Operational Troubleshooting

Common failure areas:

- Backend starts with repo-local home instead of `/data1/HiFiRunner_home`.
- User is not in Docker group.
- Required Docker images are missing locally.
- `roots.json` is invalid or points at unreadable directories.
- BAM path exists but BAI is missing for `aligned_bam`.
- BAM header signatures differ across samples.
- Reference FAI/header signature does not match BAMs.
- Docker mount coverage fails because input roots are not represented correctly.
- SV `pbsv call` exceeds memory and exits 137.
- TR catalog contig names do not match reference contig names.
- Methylation selected for samples without MM/ML tags.
- mtDNA selected for BAMs with no recognizable mitochondrial contig.
- Compare selected without eligible within-mouse or pedigree sample structures.

Where to inspect first:

1. `run_state.json`
2. `logs/engine.log`
3. `logs/tasks/{task_id}.stderr.log`
4. `logs/tasks/{task_id}.meta.json`
5. `logs/resource_usage/module_resource_summary.json`
6. `_internal/task_graph.json`
7. `run_manifest.json`

## Mental Model for Engineers

The safest way to reason about HiFiRunner is in layers:

1. User config is editable intent.
2. Frozen manifest is immutable execution truth.
3. Task graph is the planned work.
4. Runner specs are concrete commands.
5. Executor state is runtime truth.
6. Artifacts and reports are products of completed tasks.

Most bugs land at layer boundaries:

- config accepted but manifest freeze rejects data;
- manifest contains paths that the planner treats differently;
- graph task inputs do not match renderer paths;
- renderer creates a command whose Docker mounts do not cover its inputs;
- executor state says a task launched but no process actually started;
- artifacts exist but are not declared or listed by the spec;
- report code expects output shapes that tool versions do not produce.

When debugging or extending the pipeline, follow the run in this order:

```text
RunConfig -> run_config.yaml -> run_manifest.json -> task_graph.json -> RunnerSpec -> logs/tasks -> reports/summary.json
```

That sequence mirrors how the system is constructed and usually reveals which layer introduced the problem.
