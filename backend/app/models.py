from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


EntryMode = Literal["aligned_bam", "raw_hifi"]
RunMode = Literal["single_mouse", "cohort"]
ContainerBackend = Literal["docker", "apptainer", "none"]


class Sample(BaseModel):
    sample_id: str
    mouse_id: str
    tissue: str
    bam_path: str
    bai_path: str | None = None
    reference_id: str | None = None
    replicate: str | None = None
    notes: str | None = None

                                   
                                                           
                                    
    def normalized_bai_path(self) -> str:
        if self.bai_path and self.bai_path.strip():
            return self.bai_path.strip()
        return self.bam_path.strip() + ".bai"


class PedigreeRelationship(BaseModel):
    child: str
    mother: str
    father: str


class RunSection(BaseModel):
    name: str = "my_run"
    description: str | None = ""
    output_root: str
    mode: RunMode = "single_mouse"
    dry_run: bool = False
    max_workers: int = 8
    threads_per_task: int = 4
    mem_gb: int = 16
    fail_fast: bool = True


class ReferenceSection(BaseModel):
    reference_id: str
    fasta_path: str | None = None
    fai_path: str | None = None
    dict_path: str | None = None


class InputsSection(BaseModel):
    entry_mode: EntryMode = "aligned_bam"
    samples_manifest: str | None = None
    hifiraw_root: str | None = None
    aligned_root: str | None = None
    samples: list[Sample] = Field(default_factory=list)


class CohortMouse(BaseModel):
    mouse_id: str
    tissues: list[str]


class PedigreeSection(BaseModel):
    enabled: bool = False
    relationships: list[PedigreeRelationship] = Field(default_factory=list)


class CohortSection(BaseModel):
    mice: list[CohortMouse] = Field(default_factory=list)
    pedigree: PedigreeSection = Field(default_factory=PedigreeSection)


class ContainersSection(BaseModel):
    backend: ContainerBackend = "docker"
    allow_native: bool = True
    images: dict[str, str] = Field(default_factory=dict)


class ReportingSection(BaseModel):
    pass


class RunConfig(BaseModel):
    schema_version: int = 1
    run: RunSection
    reference: ReferenceSection
    inputs: InputsSection
    cohort: CohortSection
    modules: dict[str, Any] = Field(default_factory=dict)
    containers: ContainersSection = Field(default_factory=ContainersSection)
    reporting: ReportingSection = Field(default_factory=ReportingSection)

                                       
                                                              
                                                                                    
    @staticmethod
    def _compare_module_enabled(modules: dict[str, Any], module_key: str) -> bool:
        return bool((modules.get(module_key) or {}).get("enabled"))

                                                  
                                           
                                                                                                  
    @staticmethod
    def _has_within_mouse_eligible_samples(samples: list[Sample]) -> bool:
        by_mouse: dict[str, int] = {}
        for sample in samples:
            mouse_id = (sample.mouse_id or "").strip()
            if not mouse_id:
                continue
            by_mouse[mouse_id] = by_mouse.get(mouse_id, 0) + 1
        return any(count >= 2 for count in by_mouse.values())

                                            
                                     
                                                                                                  
    @staticmethod
    def _has_pedigree_eligible_units(samples: list[Sample], relationships: list[PedigreeRelationship]) -> bool:
        by_mouse_tissue: dict[tuple[str, str], bool] = {}
        for sample in samples:
            mouse_id = (sample.mouse_id or "").strip()
            tissue = (sample.tissue or "").strip()
            if not mouse_id or not tissue:
                continue
            by_mouse_tissue[(mouse_id, tissue)] = True
        for rel in relationships:
            child = (rel.child or "").strip()
            mother = (rel.mother or "").strip()
            father = (rel.father or "").strip()
            if not child or not mother or not father:
                continue
            child_tissues = {t for (m, t) in by_mouse_tissue.keys() if m == child}
            mother_tissues = {t for (m, t) in by_mouse_tissue.keys() if m == mother}
            father_tissues = {t for (m, t) in by_mouse_tissue.keys() if m == father}
            if child_tissues & mother_tissues & father_tissues:
                return True
        return False

                                   
                           
                                             
    def validate_spec_rules(self) -> list[str]:
        errs: list[str] = []
        if self.schema_version != 1:
            errs.append("schema_version must be 1.")

                         
        out_root = (self.run.output_root or "").strip()
        if not out_root:
            errs.append("run.output_root is required.")
        else:
            p = Path(out_root).expanduser()
            if not p.exists():
                errs.append("run.output_root does not exist (create it or pick another folder).")

                             
        if int(self.run.max_workers) <= 0:
            errs.append("run.max_workers must be > 0.")
        if int(self.run.threads_per_task) <= 0:
            errs.append("run.threads_per_task must be > 0.")
        if int(self.run.mem_gb) <= 0:
            errs.append("run.mem_gb must be > 0.")

                                
        if not (self.reference.reference_id or "").strip():
            errs.append("reference.reference_id is required (no global default).")

                                     
        enabled_modules = []
        for k, v in self.modules.items():
            if isinstance(v, dict) and v.get("enabled"):
                enabled_modules.append(k)
        if not enabled_modules:
            errs.append("At least one module must be enabled.")

                                    
        if self.inputs.entry_mode == "raw_hifi":
            if not (self.inputs.hifiraw_root or "").strip():
                errs.append("inputs.hifiraw_root is required when entry_mode=raw_hifi.")
            if not (self.reference.fasta_path or "").strip():
                errs.append("reference.fasta_path is required when entry_mode=raw_hifi.")
            if not bool((self.modules.get("align") or {}).get("enabled")):
                errs.append("modules.align.enabled must be true when entry_mode=raw_hifi.")

        if self.inputs.entry_mode == "aligned_bam":
            if bool((self.modules.get("align") or {}).get("enabled")):
                errs.append("modules.align.enabled must be false when entry_mode=aligned_bam.")

                                 
        if bool((self.modules.get("compare") or {}).get("enabled")):
            compare_module_keys = ("snv", "sv", "tr", "methylation", "mtdna")
            has_compare_module = any(self._compare_module_enabled(self.modules, k) for k in compare_module_keys)
            if not has_compare_module:
                errs.append("compare.enabled requires at least one compare module (snv/sv/tr/methylation/mtdna).")

            compare_cfg = self.modules.get("compare") or {}
            within_selected = bool(compare_cfg.get("within_mouse"))
            pedigree_selected = bool(compare_cfg.get("pedigree_classify"))
            if not within_selected and not pedigree_selected:
                errs.append("compare.enabled requires at least one compare mode (within_mouse or pedigree_classify).")

            if within_selected and not self._has_within_mouse_eligible_samples(self.inputs.samples):
                errs.append("compare.within_mouse requires at least one mouse with two or more samples.")

            if pedigree_selected and not self._has_pedigree_eligible_units(self.inputs.samples, self.cohort.pedigree.relationships):
                errs.append("compare.pedigree_classify requires at least one matched child/mother/father tissue trio.")
        if bool((self.modules.get("compare") or {}).get("pedigree_classify")):
            if not self.cohort.pedigree.enabled:
                errs.append("compare.pedigree_classify requires cohort.pedigree.enabled=true.")
            if not self.cohort.pedigree.relationships:
                errs.append("compare.pedigree_classify requires cohort.pedigree.relationships.")

                                                    
        if bool((self.modules.get("snv") or {}).get("enabled")) and not (self.reference.fasta_path or "").strip():
            errs.append("snv.enabled requires reference.fasta_path.")
        if bool((self.modules.get("sv") or {}).get("enabled")) and not (self.reference.fasta_path or "").strip():
            errs.append("sv.enabled requires reference.fasta_path.")
        if bool((self.modules.get("tr") or {}).get("enabled")):
            if not (self.reference.fasta_path or "").strip():
                errs.append("tr.enabled requires reference.fasta_path.")
            tr_catalog = (self.modules.get("tr") or {}).get("catalog_path")
            if not (tr_catalog or "").strip():
                errs.append("tr.enabled requires modules.tr.catalog_path.")
        if bool((self.modules.get("mtdna") or {}).get("enabled")):
            mtdna_ref = (self.modules.get("mtdna") or {}).get("reference_fa_path")
            if not (mtdna_ref or "").strip():
                errs.append("mtdna.enabled requires modules.mtdna.reference_fa_path.")

                      
        if not self.cohort.mice:
            errs.append("cohort.mice must include ≥ 1 mouse_id and ≥ 1 tissue per mouse.")
        else:
            for m in self.cohort.mice:
                if not (m.mouse_id or "").strip():
                    errs.append("cohort.mice contains an empty mouse_id.")
                if not m.tissues:
                    errs.append(f"cohort mouse {m.mouse_id} must include ≥ 1 tissue.")

                                                                                          
        seen = set()
        for s in self.inputs.samples:
            sid = (s.sample_id or "").strip()
            if not sid:
                errs.append("A sample is missing sample_id.")
                continue
            if sid in seen:
                errs.append(f"Duplicate sample_id: {sid}")
            seen.add(sid)
            if not (s.mouse_id or "").strip():
                errs.append(f"{sid}: missing mouse_id")
            if not (s.tissue or "").strip():
                errs.append(f"{sid}: missing tissue")
            if not (s.bam_path or "").strip():
                errs.append(f"{sid}: missing bam_path")
            else:
                bp = Path(s.bam_path).expanduser()
                if not bp.exists():
                    errs.append(f"{sid}: BAM not found: {s.bam_path}")
                                                                                             

        return errs

