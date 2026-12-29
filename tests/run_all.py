"""yf-design v5.28.0 全量并发与按依赖路由测试调度器。"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO / "tests"
RAN_RE = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+([\d.]+)s")
SKIP_RE = re.compile(r"skipped=(\d+)")


def _probe(py_exe: str, mods: tuple[str, ...]) -> set[str]:
    code = (
        "import importlib.util, json; "
        f"print(json.dumps([m for m in {list(mods)!r} if importlib.util.find_spec(m) is not None]))"
    )
    try:
        proc = subprocess.run([py_exe, "-c", code], capture_output=True, encoding="utf-8", timeout=10)
        if proc.returncode == 0 and proc.stdout.strip():
            return set(json.loads(proc.stdout.strip()))
    except Exception:
        pass
    return set()


def _discover_runtime(explicit: str | None) -> str | None:
    if explicit:
        return explicit if Path(explicit).is_file() else None
    for env_key in ("YF_DESIGN_RUNTIME_PY", "YF_IMAGE_RUNTIME_PY"):
        env_p = os.environ.get(env_key)
        if env_p and Path(env_p).is_file():
            return env_p
    for base in (REPO, REPO.parent):
        for rel in (
            ".yf-design-runtime/Scripts/python.exe",
            ".yf-design-runtime/bin/python",
        ):
            cand = base / rel
            if cand.is_file():
                return str(cand)
    return None


def _run_job(label: str, cmd: list[str]) -> dict:
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(REPO), capture_output=True, encoding="utf-8", errors="replace", timeout=360)
    dt = time.perf_counter() - t0
    combined = (proc.stderr or "") + "\n" + (proc.stdout or "")
    ran = int(m.group(1)) if (m := RAN_RE.search(combined)) else 0
    skipped = int(ms.group(1)) if (ms := SKIP_RE.search(combined)) else 0
    return {
        "label": label, "ok": proc.returncode == 0, "returncode": proc.returncode,
        "seconds": round(dt, 2), "ran": ran, "skipped": skipped,
        "output": combined.strip() if proc.returncode != 0 else "",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-python", help="具备 Playwright + psd-tools + Office 依赖的 .yf-design-runtime Python 路径")
    parser.add_argument("--workers", type=int, default=min(6, max(2, os.cpu_count() or 4)))
    parser.add_argument("--serial", action="store_true")
    parser.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args(argv)

    main_py = sys.executable
    rt_py = _discover_runtime(args.runtime_python)
    all_mods = ("playwright", "psd_tools", "cv2", "docx", "openpyxl", "pymupdf", "matplotlib", "scipy")
    mods_main = _probe(main_py, all_mods)
    mods_rt = _probe(rt_py, all_mods) if rt_py else set()

    def pick_py(required: set[str]) -> str:
        if rt_py and required <= mods_rt:
            return rt_py
        if required <= mods_main:
            return main_py
        return rt_py if (rt_py and len(required & mods_rt) > len(required & mods_main)) else main_py

    req_map = {
        "test_poster.py": {"playwright", "psd_tools"},
        "test_image_to_psd.py": {"psd_tools", "cv2"},
        "test_v200_aesthetics_and_2k.py": {"playwright", "psd_tools"},
        "test_setup_runtime.py": set(),
        "test_ui_aesthetic.py": set(),
        "test_brand_and_figures.py": {"matplotlib"},
        "test_docx_and_tables.py": {"docx", "openpyxl"},
        "test_pdf_and_latex.py": {"playwright", "pymupdf"},
        "test_v330_full_suite.py": {"playwright", "docx", "openpyxl", "pymupdf", "matplotlib"},
        "test_v340_doc_pdf.py": {"playwright", "docx", "pymupdf"},
        "test_v340_latex_viz_brand.py": {"matplotlib", "pymupdf"},
        "test_v350_paper_pipeline.py": {"playwright", "docx", "pymupdf", "matplotlib"},
        "test_v350_table_ui_doctor.py": {"playwright", "openpyxl"},
        "test_v360_xref_footnotes_layout.py": {"playwright", "docx", "pymupdf", "matplotlib"},
        "test_v360_qr_svg.py": {"cv2"},
        "test_v370_docx_comments_template.py": {"docx", "pymupdf"},
        "test_v370_poster_factory_hygiene.py": {"playwright", "psd_tools"},
        "test_v380_roundtrip_blocks_crossrun.py": {"playwright", "docx", "pymupdf", "matplotlib"},
        "test_v380_qr_v10_review_board.py": {"playwright", "cv2"},
        "test_v400_audit_fixes_docs.py": {"playwright", "docx", "openpyxl", "pymupdf", "matplotlib"},
        "test_v400_cli_showcase_hardening.py": {"playwright", "docx", "openpyxl", "pymupdf", "matplotlib", "cv2"},
        "test_v410_thesis_gbt7714.py": {"docx", "pymupdf"},
        "test_v410_stats_figures.py": {"matplotlib", "scipy"},
        "test_v410_poster_studio.py": {"playwright", "psd_tools"},
        "test_v420_figure_composer.py": {"matplotlib", "pymupdf", "scipy"},
        "test_v420_thesis_audit.py": {"playwright", "docx", "pymupdf", "matplotlib"},
        "test_v420_longtable_showcase.py": {"playwright", "docx", "openpyxl", "pymupdf", "matplotlib", "scipy", "cv2"},
        "test_v430_advanced_figures.py": {"matplotlib", "scipy"},
        "test_v430_diagram_composer.py": {"matplotlib", "pymupdf", "scipy"},
        "test_v440_university_presets.py": {"playwright", "docx", "pymupdf", "matplotlib"},
        "test_v440_thesis_fixer.py": {"playwright", "docx", "pymupdf"},
        "test_v450_academic_poster.py": {"playwright", "pymupdf", "matplotlib", "scipy"},
        "test_v460_brand_guidelines.py": {"playwright", "docx", "openpyxl", "pymupdf", "matplotlib", "scipy", "cv2"},
        "test_v470_clinical_omics.py": {"matplotlib", "pymupdf", "scipy"},
        "test_v480_bundle_and_polish.py": {"playwright", "docx", "openpyxl", "pymupdf", "matplotlib", "scipy", "cv2"},
        "test_v500_flagship_integration.py": {"playwright", "docx", "openpyxl", "pymupdf", "matplotlib", "scipy", "cv2"},
        "test_v510_ui_kit.py": {"playwright", "matplotlib", "cv2"},
        "test_v520_image_cards_cutout.py": {"playwright", "psd_tools", "cv2", "pymupdf"},
        "test_v530_editorial_charts.py": {"playwright", "pymupdf"},
        "test_v530_data_to_chart.py": {"playwright", "docx", "openpyxl", "matplotlib", "scipy"},
        "test_v540_editorial_storyboard.py": {"playwright", "pymupdf"},
        "test_v540_pgfplots_xlsx_upgrade.py": {"playwright", "openpyxl", "pymupdf"},
        "test_v550_ui_refiner_react.py": {"playwright"},
        "test_v560_cutout_psd_prepress.py": {"playwright", "psd_tools", "cv2", "pymupdf"},
        "test_v560_product_flow_and_embedded_charts.py": {"playwright", "psd_tools", "cv2", "pymupdf"},
        "test_v570_brand_collateral.py": {"playwright", "docx", "pymupdf"},
        "test_v570_bundle_review_v2.py": {"playwright", "docx", "pymupdf"},
        "test_v580_arch_diagram.py": {"playwright", "pymupdf"},
        "test_v580_viz18_upset.py": {"playwright", "matplotlib", "scipy", "pymupdf"},
        "test_v590_apca_refiner.py": {"playwright"},
        "test_v590_vue_tokens_docs.py": {"playwright"},
        "test_v5100_smartcrop_grading_tac.py": {"playwright", "cv2", "psd_tools"},
        "test_v5100_campaign_pipeline.py": {"playwright", "cv2", "psd_tools", "pymupdf"},
        "test_v5110_visual_diff_review_v3.py": {"playwright", "cv2"},
        "test_v5110_deck_preflight.py": {"playwright", "docx", "pymupdf"},
        "test_v5120_cvd_a11y.py": {"playwright"},
        "test_v5120_docs_cvd_wc.py": {"playwright"},
        "test_v5130_mockup_dieline_barcode.py": {"playwright", "cv2", "pymupdf"},
        "test_v5140_prisma_forest.py": {"matplotlib", "pymupdf", "scipy"},
        "test_v5140_intl_latex_distill.py": {"playwright", "pymupdf"},
        "test_v5150_qrh_vdiff_suite.py": {"playwright", "cv2", "pymupdf"},
        "test_v5150_brand_portal.py": {"playwright", "cv2", "docx", "pymupdf"},
        "test_v5160_seed_and_css_health.py": set(),
        "test_v5160_fluid_email.py": {"playwright"},
        "test_v5170_vectorize_dieline_impose.py": {"playwright", "cv2", "pymupdf"},
        "test_v5180_table1_circos_nsfc_cv.py": {"playwright", "docx", "openpyxl", "matplotlib", "scipy", "pymupdf"},
        "test_v5190_pdf_diff_review_v4_brand_motion.py": {"playwright", "cv2", "docx", "pymupdf"},
        "test_v5200_native_onnx_cutout.py": {"psd_tools", "cv2"},
        "test_v5210_focus_a11y_style_dict.py": {"playwright"},
        "test_v5220_curved_mockup_halftone_preflight.py": {"cv2", "pymupdf"},
        "test_v5230_sc_rcs_nomogram_rebuttal_blind.py": {"playwright", "docx", "matplotlib", "scipy", "pymupdf"},
        "test_v5240_icon_pipeline_vdiff_history_touchpoints.py": {"playwright", "cv2", "docx", "pymupdf"},
        "test_v5250_token_drift_playground.py": {"playwright"},
        "test_v5260_vdp_harmonize_pattern.py": {"playwright", "cv2", "psd_tools", "pymupdf"},
        "test_v5270_omics34_beamer_bibconvert.py": {"playwright", "matplotlib", "scipy", "pymupdf"},
        "test_v5280_compliance_stresstest_vdiff_mask.py": {"playwright", "cv2", "docx", "pymupdf"},
        "test_v5290_p0_audit_trust.py": {"playwright", "cv2", "docx", "pymupdf"},
        "test_v5300_p1_p2_robustness.py": {"playwright", "cv2", "psd_tools"},
        "test_v5310_brief_site_and_signoff.py": {"playwright", "cv2", "docx", "pymupdf"},
        "test_v5320_negative_gates.py": {"playwright", "cv2", "docx", "pymupdf", "psd_tools"},
        "test_release_prune.py": set(),
    }
    split_targets = {
        "test_poster.py": [
            ("test_poster.batch", "tests.test_poster.PosterTests.test_batch_exports_each_size_and_matches_single_render"),
            ("test_poster.psd_clip", "tests.test_poster.PosterTests.test_psd_clips_safe_layers_and_preserves_effect_overflow"),
            ("test_poster.psd_core", "tests.test_poster.PosterTests.test_psd_preserves_chinese_names_and_the_composed_image"),
            ("test_poster.psd_preview", "tests.test_poster.PosterTests.test_psd_uses_validated_preview_without_recomposing_on_save"),
            ("test_poster.json_cli", "tests.test_poster.PosterTests.test_json_keeps_canvas_issue_details_and_cli_exit_status"),
            ("test_poster.unit", "tests.test_poster.PosterTests.test_embeds_images_and_keeps_chinese_text_when_rebuilt"),
            ("test_poster.local", "tests.test_poster.PosterTests.test_keeps_project_assets_local"),
            ("test_poster.csp", "tests.test_poster.PosterTests.test_disallows_arbitrary_scripts_and_remote_css"),
            ("test_poster.once", "tests.test_poster.PosterTests.test_batch_compilation_reads_each_asset_once"),
        ],
    }
    jobs: list[tuple[str, list[str]]] = []
    for path in sorted(TESTS_DIR.glob("test_*.py")):
        chosen = pick_py(req_map.get(path.name, set()))
        if path.name in split_targets and not args.serial:
            for lbl, target in split_targets[path.name]:
                jobs.append((lbl, [chosen, "-X", "utf8", "-B", "-m", "unittest", target]))
        else:
            jobs.append((path.stem, [chosen, "-X", "utf8", "-B", "-m", "unittest", f"tests.{path.stem}"]))

    heavy_priority = {
        "test_v460_brand_guidelines": 0, "test_v500_flagship_integration": 0, "test_v560_product_flow_and_embedded_charts": 0, "test_v570_brand_collateral": 0, "test_v570_bundle_review_v2": 0, "test_v580_arch_diagram": 0, "test_v580_viz18_upset": 0, "test_v590_apca_refiner": 0, "test_v590_vue_tokens_docs": 0, "test_v5100_campaign_pipeline": 0, "test_v5110_deck_preflight": 0, "test_v5120_docs_cvd_wc": 0, "test_v5130_mockup_dieline_barcode": 0, "test_v5140_intl_latex_distill": 0, "test_v5150_brand_portal": 0, "test_v5150_qrh_vdiff_suite": 0, "test_v5160_fluid_email": 0, "test_v5170_vectorize_dieline_impose": 0, "test_v5180_table1_circos_nsfc_cv": 0, "test_v5190_pdf_diff_review_v4_brand_motion": 0, "test_v5210_focus_a11y_style_dict": 0, "test_v5220_curved_mockup_halftone_preflight": 0, "test_v5230_sc_rcs_nomogram_rebuttal_blind": 0, "test_v5240_icon_pipeline_vdiff_history_touchpoints": 0, "test_v5250_token_drift_playground": 1, "test_v5260_vdp_harmonize_pattern": 1, "test_v5270_omics34_beamer_bibconvert": 0, "test_v5280_compliance_stresstest_vdiff_mask": 1, "test_v5200_native_onnx_cutout": 1, "test_v5140_prisma_forest": 1, "test_v5120_cvd_a11y": 1, "test_v5110_visual_diff_review_v3": 1, "test_v5100_smartcrop_grading_tac": 1, "test_v510_ui_kit": 1, "test_v520_image_cards_cutout": 1, "test_v530_data_to_chart": 1, "test_v530_editorial_charts": 1, "test_v540_editorial_storyboard": 1, "test_v540_pgfplots_xlsx_upgrade": 1, "test_v550_ui_refiner_react": 1, "test_v560_cutout_psd_prepress": 1, "test_v480_bundle_and_polish": 1, "test_v470_clinical_omics": 1, "test_v450_academic_poster": 2, "test_v440_university_presets": 3,
        "test_v440_thesis_fixer": 3, "test_v420_longtable_showcase": 4, "test_v430_diagram_composer": 5, "test_v430_advanced_figures": 6,
        "test_v420_thesis_audit": 5, "test_v420_figure_composer": 6,
        "test_v410_thesis_gbt7714": 3, "test_v410_poster_studio": 4, "test_v400_cli_showcase_hardening": 5,
        "test_v400_audit_fixes_docs": 6, "test_v410_stats_figures": 7,
        "test_v200_aesthetics_and_2k": 8, "test_v380_roundtrip_blocks_crossrun": 9,
        "test_v370_poster_factory_hygiene": 10, "test_v380_qr_v10_review_board": 11,
        "test_v360_xref_footnotes_layout": 12, "test_v350_paper_pipeline": 13,
        "test_v340_latex_viz_brand": 14, "test_pdf_and_latex": 15, "test_v340_doc_pdf": 16,
        "test_v350_table_ui_doctor": 17, "test_poster.psd_clip": 18, "test_poster.batch": 19,
        "test_poster.psd_core": 20, "test_poster.psd_preview": 21, "test_poster.json_cli": 22,
        "test_image_to_psd": 23,
    }
    if not args.serial:
        jobs.sort(key=lambda item: (heavy_priority.get(item[0], 50), item[0]))

    t0 = time.perf_counter()
    results: list[dict] = []
    workers = 1 if args.serial else max(1, min(args.workers, len(jobs)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_run_job, lbl, cmd) for lbl, cmd in jobs]
        for fut in as_completed(futs):
            results.append(fut.result())
    wall = round(time.perf_counter() - t0, 2)
    results.sort(key=lambda r: -r["seconds"])
    failed = [r for r in results if not r["ok"]]
    summary = {
        "ok": not failed, "wall_seconds": wall, "workers": workers,
        "total_tests": sum(r["ran"] for r in results),
        "total_skipped": sum(r["skipped"] for r in results),
        "jobs": [{"label": r["label"], "s": r["seconds"], "ran": r["ran"], "ok": r["ok"]} for r in results],
        "failures": [{"label": r["label"], "rc": r["returncode"], "output": r["output"][-1200:]} for r in failed],
    }
    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        status = "PASS" if summary["ok"] else "FAIL"
        print(f"[yf-design tests] {status} | {summary['total_tests']} tests ({summary['total_skipped']} skipped) | "
              f"{len(jobs)} jobs x {workers}w | wall={wall:.2f}s")
        for r in results:
            print(f"  {r['seconds']:5.2f}s  [{'OK' if r['ok'] else 'FAIL':4s}] {r['label']} ({r['ran']} tests)")
        for f in failed:
            print(f"\n--- FAILED: {f['label']} (rc={f['returncode']}) ---\n{f['output']}\n")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
