from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class MountSpec:
    host_path: str
    container_path: str
    readonly: bool = False


@dataclass
class RunnerSpec:
    backend: str
    image: str | None
    command: list[str]
    mounts: list[MountSpec]
    workdir: str
    env: dict[str, str]
    docker_extra_args: list[str] | None = None
    required_images: list[str] | None = None
    run_root: str | None = None
    prebuilt_command: bool = False
    task_id: str | None = None
    runner_key: str | None = None
                                                                                   
    memory_limit_gb: int | None = None


CONTAINER_ROOT = "/data"

                                                                                      
RUNNER_KEY_LABELS: dict[str, str] = {
    "align": "aligner",
    "ref_index": "ref_index",
    "validate_inputs": "validate_inputs",
    "qc": "QC",
    "toolcheck": "toolcheck",
    "snv_make_examples": "DeepVariant_make_examples",
    "snv_call_variants": "DeepVariant_call_variants",
    "snv_postprocess": "DeepVariant_postprocess",
    "sv_discover": "pbsv_discover",
    "sv_call": "pbsv_call",
    "sv_index": "bcftools_sv",
    "sv_sawfish": "Sawfish",
    "cnv": "HiFiCNV",
    "tr": "TRGT",
    "phasing": "HiPhase",
    "methylation": "Methylation",
    "mtdna_extract": "Himito_extract",
    "mtdna": "Himito",
    "compare": "compare",
    "report": "report",
}


                                         
                                                                 
                                                        
# Validate that a required container image already exists locally.
def check_container_image_present(image: str) -> None:
    if shutil.which("docker") is None:
        raise RuntimeError("Docker not found on PATH; container runner requires docker.")
    proc = subprocess.run(
        ["docker", "image", "inspect", image],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Container image not found locally: {image}\n"
            f"Fix: docker pull {image}"
        )


                                            
                                    
                                                     
# Return the subset of required images that are not available locally.
def collect_missing_container_images(images: list[str]) -> list[str]:
    if shutil.which("docker") is None:
        raise RuntimeError("Docker not found on PATH; container runner requires docker.")
    missing: list[str] = []
    for image in images:
        proc = subprocess.run(
            ["docker", "image", "inspect", image],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if proc.returncode != 0:
            missing.append(image)
    return missing


                                        
                               
                                                                         
# Ensure host-side mount source directories exist for docker execution.
def _ensure_docker_mount_sources(spec: RunnerSpec) -> None:
    if not spec.run_root:
        return
    run_root = Path(spec.run_root).expanduser()
    try:
        run_root_resolved = run_root.resolve()
    except Exception:
        run_root_resolved = run_root
    for mount in spec.mounts:
        host_path = Path(mount.host_path).expanduser()
        try:
            resolved = host_path.resolve()
        except Exception:
            resolved = host_path
        try:
            resolved.relative_to(run_root_resolved)
        except Exception:
            continue
        try:
                                                               
            os.makedirs(str(resolved), exist_ok=True)
        except Exception as exc:
            raise RuntimeError(
                f"Cannot create docker mount source directory: {resolved} ({exc})"
            ) from exc


                                
                        
                                     
# Create mount source directories for backends that require them.
def ensure_mount_sources(spec: RunnerSpec) -> None:
    if spec.backend != "docker":
        return
    _ensure_docker_mount_sources(spec)


                                
                        
                                      
# Build the concrete command line for the selected runtime backend.
def build_runner_command(spec: RunnerSpec) -> list[str]:
    if spec.backend == "none":
        return list(spec.command)
    if spec.backend == "docker":
        if spec.prebuilt_command:
            return list(spec.command)
        cmd = [
            "docker",
            "run",
            "--rm",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
        ]
        if spec.run_root:
            run_id = Path(spec.run_root).name
            if run_id:
                cmd.extend(["--label", f"hifirunner_run_id={run_id}"])
        if spec.run_root and spec.task_id:
            run_id = Path(spec.run_root).name or ""
            label = RUNNER_KEY_LABELS.get(spec.runner_key or "", (spec.runner_key or "task").replace(" ", "_"))
            label_safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in label)
                                                                              
            h = hashlib.sha256(f"{run_id}_{spec.task_id}".encode()).hexdigest()[:6]
            name = f"{label_safe}_{h}"[:63]
            cmd.extend(["--name", name])
        if spec.docker_extra_args:
            cmd.extend(spec.docker_extra_args)
        if spec.memory_limit_gb is not None and spec.memory_limit_gb > 0:
            cmd.extend(["--memory", f"{spec.memory_limit_gb}g"])
        for m in spec.mounts:
            ro = ":ro" if m.readonly else ""
            cmd.extend(["-v", f"{m.host_path}:{m.container_path}{ro}"])
        if spec.workdir:
            cmd.extend(["-w", spec.workdir])
        for k, v in spec.env.items():
            cmd.extend(["-e", f"{k}={v}"])
        cmd.extend(["-e", "TMPDIR=/tmp"])
        if spec.image is None:
            raise RuntimeError("RunnerSpec.image required for docker backend.")
        cmd.append(spec.image)
        cmd.extend(spec.command)
        return cmd
    if spec.backend in ("apptainer", "singularity"):
        runtime = "apptainer" if spec.backend == "apptainer" else "singularity"
        cmd = [runtime, "exec", "--cleanenv"]
        if spec.workdir:
            cmd.extend(["--pwd", spec.workdir])
        for m in spec.mounts:
            bind_flag = "--bind" if runtime == "apptainer" else "-B"
            ro = ":ro" if m.readonly else ""
            cmd.extend([bind_flag, f"{m.host_path}:{m.container_path}{ro}"])
        for k, v in spec.env.items():
            cmd.extend(["--env", f"{k}={v}"])
        if spec.image is None:
            raise RuntimeError("RunnerSpec.image required for apptainer/singularity backend.")
        image_ref = spec.image if "://" in spec.image else f"docker://{spec.image}"
        cmd.append(image_ref)
        cmd.extend(spec.command)
        return cmd
    raise RuntimeError(f"Unsupported runner backend: {spec.backend}")


                           
                   
                                                      
# Execute one runner spec and write sanitized process output logs.
def run_runner_spec(spec: RunnerSpec, stdout_path: Path, stderr_path: Path) -> int:
    from .log_sanitize import sanitize_stderr

    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(spec.env)
    if spec.backend == "docker":
        _ensure_docker_mount_sources(spec)
    cmd = build_runner_command(spec)
    cwd = spec.workdir if spec.backend == "none" else None
    with stdout_path.open("w", encoding="utf-8") as stdout:
        proc = subprocess.run(
            cmd, cwd=cwd, stdout=stdout, stderr=subprocess.PIPE, text=True, env=env
        )
    stderr_path.write_text(sanitize_stderr(proc.stderr or ""), encoding="utf-8")
    return proc.returncode


                           
                                                   
                             
# Return the docker --user argument for the current host uid/gid.
def docker_user_arg() -> str:
    return f"--user {os.getuid()}:{os.getgid()}"


                                    
                                                            
                                                      
# Build a no-op runner used by the stage-inputs placeholder path.
def stage_inputs_noop_runner(run_dir: Path) -> RunnerSpec:
    return RunnerSpec(
        backend="none",
        image=None,
        command=["/bin/true"],
        mounts=[
            MountSpec(host_path=str(run_dir / "data"), container_path="/data"),
            MountSpec(host_path=str(run_dir / "reference"), container_path="/reference"),
        ],
        workdir=str(run_dir / "data"),
        env={},
        run_root=str(run_dir),
    )
