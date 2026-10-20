# HiFi-Runner Documentation

HiFi-Runner is a local web application that automates the orchestration of PacBio HiFi whole-genome sequencing analyses. Users select sequencing files and a reference genome, record sample relationships, and choose analyses through a graphical interface. The backend handles command-line invocations, passes files between stages, and organizes outputs and logs under a recorded run configuration. This removes the manual coordination of separate tools and their input/output paths when analyzing different tissues or related animals.

The analysis modules run DeepVariant for small variants, pbsv for structural variants, HiFiCNV for copy-number variants, TRGT for tandem-repeat genotyping, HiPhase for phasing, and modkit for methylation analysis. Supporting tools include pbmm2 for aligning raw HiFi reads, samtools and mosdepth for alignment quality control, and Himito for mitochondrial analysis. HiFi-Runner also generates comparisons between tissues from the same mouse and tissue-matched pedigree comparisons, bringing the selected analyses and comparison reports into one configured workflow.

## Tested environment

HiFi-Runner was originally developed and tested on a shared Ubuntu 24.04 server at Western University.

Original deployment environment:
- OS: Ubuntu 24.04 LTS
- CPU: dual Intel Xeon Gold 6542Y processors
- Memory: 256 GB RAM
- GPU: NVIDIA RTX 6000 Ada, 48 GB VRAM
- Storage layout used during development:
  - `/data1/HiFiRunner`
  - `/data1/HiFiRunner_home`
  - `/data1/HiFiRunner_Data`

The software may run on other Linux systems, but paths, available RAM/CPU/GPU resources, Docker access, and reference/data locations may need to be adjusted.


IMPORTANT: Docker access is required to run the pipeline. On the original `kh-compute` deployment, users needed to be part of the Docker group.
Etiquette: this is currently a shared pipeline. If someone is running a run, you are technically able to stop or kill it, but do not do that unless you have checked with the group or there is a clear agreed reason. Until more restrictions and features are added, please treat the shared instance and active runs carefully, since your actions can affect others using it.

## One-time setup on a fresh machine OR a new user.

Do this once per machine or user.

1. Ensure base tools are available: `micromamba`, `node`, and `npm`.

Run:

```bash
which micromamba && micromamba --version
which node && node --version
which npm && npm --version
```

If all 3 print paths + versions, you're good.

If not, copy and paste (and run) the following one at a time:

a)

```bash
curl -Ls https://micro.mamba.pm/install.sh | bash
# then run this AFTER the above:
source ~/.bashrc
micromamba --version
```

b)

```bash
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
source ~/.bashrc
nvm install --lts
node --version
npm --version
```

2. Create the backend environment (if missing, which it likely is):

```bash
micromamba create -y -p ~/.micromamba/envs/hifirunner python=3.9 pip
micromamba run -p ~/.micromamba/envs/hifirunner pip install -r backend/requirements.txt
```

3. Install frontend dependencies:

If `frontend/node_modules` already exists from another environment and causes issues, remove it and reinstall dependencies:
```bash
rm -rf frontend/node_modules
cd frontend
npm install
cd ..
```

If the micromamba environment already exists and dependencies are installed, you can skip this section.

## Start and stop HiFi-Runner

From the repo root:

```bash
./dev_up.sh
```

On the shared server (`kh-compute`), `./dev_up.sh` is used as a **shared instance status + connection helper**.

- If the shared HiFiRunner instance is **not running**, only an approved maintainer can start it.
- If the shared HiFiRunner instance is **already running**, `./dev_up.sh` should **not** start a second copy. Instead, it will print the connection details you need, including the SSH tunnel command and the browser URL.

If `./dev_up.sh` reports that HiFiRunner is already running, just follow the printed instructions and connect to the existing shared instance.

Optional:

- `./dev_up.sh --reload` starts the backend with auto-reload (only use this if you are an approved maintainer making code changes).
- `./dev_up.sh --noreload` starts the backend without reload (default).

**On the shared server (`kh-compute`):**

- HiFiRunner runs as **one shared instance** on the server. Everyone connects to that same running copy.
- You may run `./dev_up.sh` yourself on the server to check whether HiFiRunner is already up and to print the connection instructions.
- After running `./dev_up.sh`, use the printed SSH tunnel command on your own computer, then open **http://127.0.0.1:5173** in your browser.
- Do **not** try to start a separate second HiFiRunner instance from another checkout or duplicate copy of the project on the same server. Multiple copies on the same server can conflict and break the shared setup for everyone.
- Only approved maintainers should start or stop the shared instance.

To stop the shared instance:

```bash
./dev_down.sh
```

Only approved maintainers should run `./dev_down.sh`.

`./dev_up.sh` prints the frontend/backend URLs and, when relevant, SSH tunneling instructions.

## Data locations used in the original server deployment

The original deployment used these canonical locations:

- `HIFIRUNNER_HOME`: `/data1/HiFiRunner_home`
- Input/reference data root: `/data1/HiFiRunner_Data`

HiFiRunner_Data Info:

- `/data1/HiFiRunner_Data/bam` for aligned and raw BAM/BAI inputs
- `/data1/HiFiRunner_Data/references` for FASTA and indexes 
- `/data1/HiFiRunner_home` for projects, runs, logs, and `roots.json`

## Configure Browse roots (`roots.json`)

This is only required if you want to add more directories from the server to browse when using HiFi-Runner.

The file browser only allows paths listed in:

- `/data1/HiFiRunner_home/roots.json`

Example:

```json
{
  "browse_roots": [
    { "name": "HiFi BAM", "path": "/data1/HiFiRunner_Data/bam" },
    { "name": "References", "path": "/data1/HiFiRunner_Data/references" },
    { "name": "Runs", "path": "/data1/HiFiRunner_home/projects" }
  ]
}
```

Notes:

- Paths must exist and be readable by the user.
- Invalid JSON or invalid paths break browse behavior.
- Restart backend after editing `roots.json` (`./dev_down.sh` then `./dev_up.sh`).

## Example run: single mouse with two within-mouse samples

1. Create a new project, or open an existing project and click **New Run**.
2. In the first stage, set the run name and mode. For this example, keep the default **single_mouse** mode.
3. Enter a reference ID. Then click **Browse** and select the reference FASTA at `HiFiRunner_Data/references/mm39/mm39_genomic.fa`.
4. Click **Browse** to choose the BAM folder:
  - For a small test BAM, use `HiFiRunner_Data/bam/aligned`
  - For full BAMs, use `hifijoey/sorted_align`
5. Add a sample and fill in the input fields. For `bam_path`, select the BAM for the mouse sample to use.
6. Repeat step 5 to add a second sample.
7. For **within_mouse** comparison to work, both samples must have the same `mouse_id`.
8. In stage 3, nothing is required for this example, so continue to the next stage.
9. In stage 4, enable the modules needed for the run. For **within_mouse** comparison, turn on the **Comparison/Interpretation** module.
10. Continue and start the run.

## Example run: pedigree

This is mostly the same as the single-mouse run.

- In step 2, select **cohort** mode instead of **single_mouse**.
- When adding samples, add three samples. It is helpful (not required) to label them as **mother**, **father**, and **child**.
- In stage 3 of the run builder, add the pedigree relationship.
- In the module selection stage, turn on the **Comparison/Interpretation** module.
- Set `within_mouse = true` only if one of the mice has two samples.
- Turn `pedigree_classify` on.

**Important eligibility rule**

- At least one matched-tissue trio must exist across the selected samples: **child + mother + father** must all be present for the **same** tissue name.

## Outputs and run folder layout

Run folders are located in /data1/HiFiRunner_home/projects/runs.

When you create a run folder, HiFiRunner writes:

- `run_config.yaml` (user-selected config)
- `run_manifest.json` (run metadata)
- `run_state.json` (current execution state)
- standardized `logs`, `data`, `reports`, and `provenance` subdirectories

Compare outputs are written under:

- `data/cohort/compare/within_mouse`
- `data/cohort/compare/pedigree`

## Troubleshooting

- **Backend does not start:** verify micromamba env exists and has `backend/requirements.txt` installed.
- **Frontend does not start:** run `npm install` in `frontend` and retry.
- **Browse shows nothing:** verify `/data1/HiFiRunner_home/roots.json` paths and filesystem permissions.
- **Pedigree compare blocked:** verify relationship IDs match sample `mouse_id` values and that at least one shared tissue trio exists.
- **Path/env changes not reflected:** fully restart services with `./dev_down.sh` then `./dev_up.sh`.

## Notes

- If `npm install` reports vulnerabilities, review them before running `npm audit fix`, since automatic fixes can change dependency versions.
- When doing a run, once the run directory has been prepared and things are actually running, your browser can be closed or restarted. Your computer can be turned off too. HiFi-Runner will persist on the server. The only thing that may fail is your ssh connection to the server, if that happens just run the ssh command you copied from `./dev_up.sh` and restart browser.
