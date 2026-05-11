from __future__ import annotations

import gzip
import tempfile
import unittest
from pathlib import Path

from backend.app.engine.compare_runtime.scopes.pedigree import run_scope
from backend.app.engine.compare_runtime.types import CompareContext


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_gz_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(text)


class TestPedigreeCompareScopeFast(unittest.TestCase):
    def _manifest(self, *, module_overrides: dict | None = None) -> dict:
        modules = {
            "compare": {"enabled": True, "within_mouse": True, "pedigree_classify": True},
            "snv": {"enabled": True},
            "sv": {"enabled": True},
            "cnv": {"enabled": True},
            "tr": {"enabled": True},
            "methylation": {"enabled": True},
            "mtdna": {"enabled": True},
        }
        if module_overrides:
            modules.update(module_overrides)
        return {
            "run": {"run_id": "R1", "mode": "cohort"},
            "modules": modules,
            "cohort": {
                "pedigree": {
                    "enabled": True,
                    "relationships": [{"child": "child", "mother": "mother", "father": "father"}],
                }
            },
            "samples": [
                {"sample_id": "child_heart", "mouse_id": "child", "tissue": "heart"},
                {"sample_id": "child_liver", "mouse_id": "child", "tissue": "liver"},
                {"sample_id": "mother_heart", "mouse_id": "mother", "tissue": "heart"},
                {"sample_id": "mother_liver", "mouse_id": "mother", "tissue": "liver"},
                {"sample_id": "father_heart", "mouse_id": "father", "tissue": "heart"},
            ],
        }

    def _write_trio_artifacts(self, run_dir: Path) -> None:
             
        snv_header = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS\n"
        _write_gz_text(
            run_dir / "data/samples/child_heart/snv/deepvariant.vcf.gz",
            snv_header
            + "chr1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
            + "chr1\t20\t.\tC\tT\t.\tPASS\t.\tGT\t0/1\n"
            + "chr1\t21\t.\tG\tA\t.\tPASS\t.\tGT\t0/1\n"
            + "chr1\t22\t.\tT\tC\t.\tPASS\t.\tGT\t0/1\n",
        )
        _write_gz_text(
            run_dir / "data/samples/mother_heart/snv/deepvariant.vcf.gz",
            snv_header
            + "chr1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
            + "chr1\t20\t.\tC\tT\t.\tPASS\t.\tGT\t0/1\n"
            + "chr1\t22\t.\tT\tC\t.\tPASS\t.\tGT\t0/1\n",
        )
        _write_gz_text(
            run_dir / "data/samples/father_heart/snv/deepvariant.vcf.gz",
            snv_header
            + "chr1\t10\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\n"
            + "chr1\t21\t.\tG\tA\t.\tPASS\t.\tGT\t0/1\n",
        )

            
        sv_header = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS\n"
        _write_gz_text(
            run_dir / "data/samples/child_heart/sv/pbsv/child_heart.sv.vcf.gz",
            sv_header
            + "chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL\tGT\t0/1\n"
            + "chr1\t110\t.\tN\t<INS>\t.\tPASS\tSVTYPE=INS\tGT\t0/1\n"
            + "chr1\t120\t.\tN\t<INV>\t.\tPASS\tSVTYPE=INV\tGT\t0/1\n"
            + "chr1\t130\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP\tGT\t0/1\n",
        )
        _write_gz_text(
            run_dir / "data/samples/mother_heart/sv/pbsv/mother_heart.sv.vcf.gz",
            sv_header
            + "chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL\tGT\t0/1\n"
            + "chr1\t110\t.\tN\t<INS>\t.\tPASS\tSVTYPE=INS\tGT\t0/1\n",
        )
        _write_gz_text(
            run_dir / "data/samples/father_heart/sv/pbsv/father_heart.sv.vcf.gz",
            sv_header
            + "chr1\t100\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL\tGT\t0/1\n"
            + "chr1\t120\t.\tN\t<INV>\t.\tPASS\tSVTYPE=INV\tGT\t0/1\n",
        )

             
        cnv_header = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        _write_gz_text(
            run_dir / "data/samples/child_heart/cnv/hificnv.child_heart.vcf.gz",
            cnv_header
            + "chr1\t1000\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=1100;CN=3\n"
            + "chr1\t2000\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=2100;CN=1\n"
            + "chr1\t3000\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=3100;CN=3\n"
            + "chr1\t4000\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=4100;CN=1\n",
        )
        _write_gz_text(
            run_dir / "data/samples/mother_heart/cnv/hificnv.mother_heart.vcf.gz",
            cnv_header
            + "chr1\t1000\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=1100;CN=3\n"
            + "chr1\t2000\t.\tN\t<DEL>\t.\tPASS\tSVTYPE=DEL;END=2100;CN=1\n",
        )
        _write_gz_text(
            run_dir / "data/samples/father_heart/cnv/hificnv.father_heart.vcf.gz",
            cnv_header
            + "chr1\t1000\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=1100;CN=3\n"
            + "chr1\t3000\t.\tN\t<DUP>\t.\tPASS\tSVTYPE=DUP;END=3100;CN=3\n",
        )

            
        tr_header = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS\n"
        _write_gz_text(
            run_dir / "data/samples/child_heart/tr/trgt.vcf.gz",
            tr_header
            + "chr1\t500\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:12\n"
            + "chr1\t510\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:14\n"
            + "chr1\t520\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:16\n"
            + "chr1\t530\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:18\n"
            + "chr1\t540\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:20\n",
        )
        _write_gz_text(
            run_dir / "data/samples/mother_heart/tr/trgt.vcf.gz",
            tr_header
            + "chr1\t500\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:12\n"
            + "chr1\t510\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:14\n"
            + "chr1\t520\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:99\n"
            + "chr1\t530\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:18\n",
        )
        _write_gz_text(
            run_dir / "data/samples/father_heart/tr/trgt.vcf.gz",
            tr_header
            + "chr1\t500\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:12\n"
            + "chr1\t510\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:99\n"
            + "chr1\t520\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:16\n"
            + "chr1\t530\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:17\n"
            + "chr1\t540\t.\tA\t<STR>\t.\t.\tRL=10\tGT:AL\t0/1:20\n",
        )

                     
        _write_text(
            run_dir / "data/samples/child_heart/methyl/child_heart_methylation.bed",
            "chr1\t100\t101\t.\t40\nchr1\t110\t111\t.\t80\nchr1\t120\t121\t.\t50\nchr1\t130\t131\t.\t60\n",
        )
        _write_text(
            run_dir / "data/samples/mother_heart/methyl/mother_heart_methylation.bed",
            "chr1\t100\t101\t.\t35\nchr1\t110\t111\t.\t10\nchr1\t120\t121\t.\t52\n",
        )
        _write_text(
            run_dir / "data/samples/father_heart/methyl/father_heart_methylation.bed",
            "chr1\t100\t101\t.\t42\nchr1\t110\t111\t.\t75\nchr1\t120\t121\t.\t20\nchr1\t140\t141\t.\t44\n",
        )

               
        mt_header = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        _write_gz_text(
            run_dir / "data/samples/child_heart/mt/variants.vcf.gz",
            mt_header
            + "chrM\t42\t.\tA\tG\t.\tPASS\t.\n"
            + "chrM\t43\t.\tC\tT\t.\tPASS\t.\n"
            + "chrM\t44\t.\tG\tA\t.\tPASS\t.\n"
            + "chrM\t45\t.\tT\tC\t.\tPASS\t.\n",
        )
        _write_gz_text(
            run_dir / "data/samples/mother_heart/mt/variants.vcf.gz",
            mt_header + "chrM\t42\t.\tA\tG\t.\tPASS\t.\nchrM\t43\t.\tC\tT\t.\tPASS\t.\n",
        )
        _write_gz_text(
            run_dir / "data/samples/father_heart/mt/variants.vcf.gz",
            mt_header + "chrM\t42\t.\tA\tG\t.\tPASS\t.\nchrM\t44\t.\tG\tA\t.\tPASS\t.\n",
        )

    def test_derives_only_matched_trio_tissue_units_and_canonical_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest()
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            self.assertEqual(out["status"], "ok")
            units = out.get("units") or {}
            self.assertEqual(len(units), 1, "only heart should be derived as matched trio tissue")
            unit = next(iter(units.values()))
            self.assertEqual(unit.get("scope"), "pedigree")
            self.assertEqual(unit.get("unit_type"), "child_mother_father")
            self.assertEqual(unit.get("tissue"), "heart")
            self.assertEqual(unit.get("child_mouse_id"), "child")
            self.assertEqual(unit.get("mother_mouse_id"), "mother")
            self.assertEqual(unit.get("father_mouse_id"), "father")
            self.assertEqual(unit.get("child_sample_id"), "child_heart")
            self.assertEqual((unit.get("modules") or {}).get("snv", {}).get("status"), "ok")

    def test_duplicate_mouse_tissue_is_reported_and_not_silently_used(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest()
            manifest["samples"].append({"sample_id": "child_heart_dup", "mouse_id": "child", "tissue": "heart"})
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            self.assertEqual(out["status"], "not_configured")
            self.assertEqual(out["reason_code"], "no_eligible_units")
            issues = out.get("issues") or []
            self.assertTrue(any(i.startswith("ambiguous_trio_sample:") for i in issues), issues)

    def test_module_status_partial_for_missing_parent_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"sv": {"enabled": False}, "cnv": {"enabled": False}, "tr": {"enabled": False}, "methylation": {"enabled": False}, "mtdna": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            (run_dir / "data/samples/father_heart/snv/deepvariant.vcf.gz").unlink()
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            unit = next(iter((out.get("units") or {}).values()))
            snv = (unit.get("modules") or {}).get("snv") or {}
            self.assertEqual(snv.get("status"), "partial")
            metrics = snv.get("metrics") or {}
            self.assertEqual(sorted(metrics.get("missing_artifact_roles") or []), ["father"])

    def test_only_enabled_modules_are_emitted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(
                module_overrides={
                    "snv": {"enabled": False},
                    "sv": {"enabled": False},
                    "cnv": {"enabled": False},
                    "methylation": {"enabled": False},
                    "mtdna": {"enabled": False},
                }
            )
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            unit = next(iter((out.get("units") or {}).values()))
            self.assertEqual(set((unit.get("modules") or {}).keys()), {"tr"})

    def test_snv_partition_reconciles_to_child_basis_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"sv": {"enabled": False}, "cnv": {"enabled": False}, "tr": {"enabled": False}, "methylation": {"enabled": False}, "mtdna": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            snv_metrics = next(iter((out.get("units") or {}).values()))["modules"]["snv"]["metrics"]
            partition_sum = (
                snv_metrics["present_in_both_parents"]
                + snv_metrics["present_in_mother_only"]
                + snv_metrics["present_in_father_only"]
                + snv_metrics["absent_in_parents"]
            )
            self.assertEqual(partition_sum, snv_metrics["child_basis_total"])

    def test_sv_partition_reconciles_to_child_basis_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"snv": {"enabled": False}, "cnv": {"enabled": False}, "tr": {"enabled": False}, "methylation": {"enabled": False}, "mtdna": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            sv_metrics = next(iter((out.get("units") or {}).values()))["modules"]["sv"]["metrics"]
            partition_sum = (
                sv_metrics["shared_with_both_parents"]
                + sv_metrics["shared_with_mother_only"]
                + sv_metrics["shared_with_father_only"]
                + sv_metrics["child_only"]
            )
            self.assertEqual(partition_sum, sv_metrics["child_basis_total"])

    def test_mtdna_partition_reconciles_to_child_basis_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"snv": {"enabled": False}, "sv": {"enabled": False}, "cnv": {"enabled": False}, "tr": {"enabled": False}, "methylation": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            mtdna_metrics = next(iter((out.get("units") or {}).values()))["modules"]["mtdna"]["metrics"]
            partition_sum = (
                mtdna_metrics["shared_with_both_parents"]
                + mtdna_metrics["shared_with_mother_only"]
                + mtdna_metrics["shared_with_father_only"]
                + mtdna_metrics["child_only"]
            )
            self.assertEqual(partition_sum, mtdna_metrics["child_basis_total"])

    def test_tr_summary_shape_and_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"snv": {"enabled": False}, "sv": {"enabled": False}, "cnv": {"enabled": False}, "methylation": {"enabled": False}, "mtdna": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            tr = next(iter((out.get("units") or {}).values()))["modules"]["tr"]
            self.assertEqual(tr.get("status"), "ok")
            self.assertEqual(tr.get("summary_type"), "trgt_callable_locus_comparison")
            metrics = tr.get("metrics") or {}
            self.assertEqual(metrics.get("trio_comparable_loci"), 4)
            self.assertEqual(metrics.get("child_matches_both"), 1)
            self.assertEqual(metrics.get("child_matches_mother_only"), 2)
            self.assertEqual(metrics.get("child_matches_father_only"), 1)
            self.assertEqual(metrics.get("child_differs_from_both"), 0)
            self.assertEqual(metrics.get("callable_union_loci"), 5)
            self.assertEqual(metrics.get("noncomparable_or_partial"), 1)
            self.assertEqual(metrics.get("trio_comparable_loci") + metrics.get("noncomparable_or_partial"), metrics.get("callable_union_loci"))
            notes = tr.get("notes") or []
            self.assertTrue(any("intersection" in str(n) for n in notes), notes)
            self.assertTrue(any("union" in str(n) for n in notes), notes)

    def test_methylation_summary_shape_and_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"snv": {"enabled": False}, "sv": {"enabled": False}, "cnv": {"enabled": False}, "tr": {"enabled": False}, "mtdna": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            meth = next(iter((out.get("units") or {}).values()))["modules"]["methylation"]
            self.assertEqual(meth.get("status"), "ok")
            self.assertEqual(meth.get("summary_type"), "shared_callability_differential")
            metrics = meth.get("metrics") or {}
            self.assertEqual(metrics.get("shared_callable_sites"), 3)
            self.assertEqual(metrics.get("callable_union_sites"), 5)
            self.assertEqual(metrics.get("child_vs_mother_differential_sites"), 1)
            self.assertEqual(metrics.get("child_vs_father_differential_sites"), 1)
            self.assertEqual(metrics.get("incomplete_or_nonshared_callability"), 2)
            self.assertEqual(metrics.get("shared_callable_sites") + metrics.get("incomplete_or_nonshared_callability"), metrics.get("callable_union_sites"))
            notes = meth.get("notes") or []
            self.assertTrue(any("intersection" in str(n) for n in notes), notes)
            self.assertTrue(any("union" in str(n) for n in notes), notes)

    def test_cnv_partition_reconciles_to_child_basis_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"snv": {"enabled": False}, "sv": {"enabled": False}, "tr": {"enabled": False}, "methylation": {"enabled": False}, "mtdna": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            cnv = next(iter((out.get("units") or {}).values()))["modules"]["cnv"]
            self.assertEqual(cnv.get("status"), "ok")
            self.assertEqual(cnv.get("summary_type"), "child_parent_presence_partition")
            metrics = cnv.get("metrics") or {}
            partition_sum = (
                metrics["shared_with_both_parents"]
                + metrics["shared_with_mother_only"]
                + metrics["shared_with_father_only"]
                + metrics["child_only"]
            )
            self.assertEqual(partition_sum, metrics["child_basis_total"])
            notes = cnv.get("notes") or []
            self.assertTrue(any("exact segment+state matching" in str(n) for n in notes), notes)

    def test_cnv_missing_artifact_status_partial(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest(module_overrides={"snv": {"enabled": False}, "sv": {"enabled": False}, "tr": {"enabled": False}, "methylation": {"enabled": False}, "mtdna": {"enabled": False}})
            self._write_trio_artifacts(run_dir)
            (run_dir / "data/samples/father_heart/cnv/hificnv.father_heart.vcf.gz").unlink()
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            cnv = next(iter((out.get("units") or {}).values()))["modules"]["cnv"]
            self.assertEqual(cnv.get("status"), "partial")
            metrics = cnv.get("metrics") or {}
            self.assertEqual(sorted(metrics.get("missing_artifact_roles") or []), ["father"])

    def test_invalid_relationship_yields_no_units(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            manifest = self._manifest()
            manifest["cohort"]["pedigree"]["relationships"] = [{"child": "child", "mother": "mother", "father": "missing"}]
            out = run_scope(CompareContext(manifest=manifest, run_dir=run_dir, backend="none"))
            self.assertEqual(out["status"], "not_configured")
            self.assertEqual(out["reason_code"], "no_eligible_units")
            self.assertEqual(out.get("units"), {})


if __name__ == "__main__":
    unittest.main()
