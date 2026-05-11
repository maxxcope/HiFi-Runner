from __future__ import annotations

import unittest
from typing import Any, Dict

from backend.app.engine.resource_policy import resolve_task_resources, SNV_CALL_VARIANTS_CPU_THREADS


class TestTaskResourcePolicyDefaults(unittest.TestCase):

    def _run_cfg(self) -> Dict[str, Any]:
                                                                   
        return {"threads_per_task": 4, "mem_gb": 16}

    def test_kh_compute_thread_defaults(self) -> None:
        run_cfg = self._run_cfg()
        module_cfg: Dict[str, Any] = {}

        align = resolve_task_resources("align", run_cfg, module_cfg, {})
        self.assertEqual(align["threads"], 24)

        qc = resolve_task_resources("qc", run_cfg, module_cfg, {})
        self.assertEqual(qc["threads"], 8)

        make = resolve_task_resources("snv_make_examples", run_cfg, {"enabled": True}, {})
        self.assertEqual(make["threads"], 64)

        post = resolve_task_resources("snv_postprocess", run_cfg, {"enabled": True}, {})
        self.assertEqual(post["threads"], 8)

        tr = resolve_task_resources("tr", run_cfg, {"enabled": True}, {})
        self.assertEqual(tr["threads"], 16)

        cnv = resolve_task_resources("cnv", run_cfg, {"enabled": True}, {})
        self.assertEqual(cnv["threads"], 16)

        phasing = resolve_task_resources("phasing", run_cfg, {"enabled": True}, {})
        self.assertEqual(phasing["threads"], 16)

        methyl = resolve_task_resources("methylation", run_cfg, {"enabled": True}, {})
        self.assertEqual(methyl["threads"], 16)

        mtdna_extract = resolve_task_resources("mtdna_extract", run_cfg, {"enabled": True}, {})
        self.assertEqual(mtdna_extract["threads"], 4)

        mtdna = resolve_task_resources("mtdna", run_cfg, {"enabled": True}, {})
        self.assertEqual(mtdna["threads"], 8)

        compare = resolve_task_resources("compare", run_cfg, {"enabled": True}, {})
        self.assertEqual(compare["threads"], 8)

        stage = resolve_task_resources("validate_inputs", run_cfg, {}, {})
        self.assertEqual(stage["threads"], 1)

    def test_snv_call_variants_gpu_vs_cpu(self) -> None:
        run_cfg = self._run_cfg()
        module_cfg = {"enabled": True, "use_gpu": True}

                  
        gpu_resources = resolve_task_resources(
            "snv_call_variants",
            run_cfg,
            module_cfg,
            {"use_gpu": True},
        )
        self.assertEqual(gpu_resources["gpu"], 1)
        self.assertEqual(gpu_resources["threads"], 8)

                  
        cpu_resources = resolve_task_resources(
            "snv_call_variants",
            run_cfg,
            {"enabled": True, "use_gpu": False},
            {"use_gpu": False},
        )
        self.assertEqual(cpu_resources["gpu"], 0)
        self.assertEqual(cpu_resources["threads"], SNV_CALL_VARIANTS_CPU_THREADS)


if __name__ == "__main__":
    unittest.main()

