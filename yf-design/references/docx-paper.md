# 学术/学位论文 DOCX 排版、审计与修复

## 核心排版、导入与审稿闭环

- **单源与三端反向导入（`scripts/paper_ingest.py`）**：`init` 建脚手架；`import-docx`/`import-pdf`/`import-latex` 抽取正文、表格、图片与公式（`_omml_to_latex.py` 还原 OMML/2 列与 3 列公式表/MathType `\[...\]`）；`compile --targets docx,latex,pdf --math-mode omml|mathtype-tex`。
- **交叉引用与 OMML 公式（`scripts/docx_builder.py`）**：支持 `@eq:`/`@fig:`/`@tab:`/`@thm:`/`@lem:`/`@alg:`/`@note:`、`[^1]`、`:::theorem`/`:::subfigures`、`header_groups`；对称三列表 `[1272, 6528, 1272]` 真居中 OMML（`Cambria Math`，保护 `$5 - $10`），显式写 `w:eastAsia` + `w:ascii` 与 `<w:tblHeader/>`/`<w:cantSplit/>`/`widow_control`。
- **双栏与 11 套高校预设（`scripts/thesis_presets.py`）**：`columns: 2` 连续双栏；内置 `cn-thesis`/`tsinghua`/`pku`/`zju`/`fudan`/`sjtu`/`ustc`/`nju`/`hit`/`xjtu`/`whu`。
- **参考文献（`scripts/gbt7714.py`）**：三端共享 GB/T 7714 `numerical`/`author-year`、`lint`、`cross-check`、`convert`/`dedupe`。
- **母版、批注与原生修订**：`inspect-template`/`--template-docx`、`comment`/`revise`（跨 Run 副本写入）、`extract`、`docx_builder.py diff`（原生 OOXML 修订并保 OMML）。
- **审查、脱敏、科研诚信与无损修复（`scripts/thesis_audit.py` / `scripts/thesis_fixer.py`）**：12 条形式门禁（拦截 `MATH_RAW_LATEX_LEAK`）、`blind-audit`/`anonymize`、`statcheck`、`checklist`（CONSORT/PRISMA/ARRIVE/TRIPOD+AI）、`math-check`（公式符号与缩写审计）、`pre-review`（5 维审稿预演雷达）；`thesis_fixer.py` 副本自愈版式、`--fix-cjk`（`heti`/`pangu`）与裸露公式→OMML（`--no-fix-math` 可关）。
- **投稿打包与附件（v5.51.0 / v5.58.0，`scripts/paper_ingest.py`）**：`submit-pack` 9 大顶刊门禁与 SARIF；`credit` 14 角色；`cover-letter`（7 刊/会 `.md/.tex/.docx`）；`star-methods`（Cell STAR Methods KRT `.md/.tex/.docx/.xlsx`）；`citation-cff`（`CITATION.cff` v1.2.0 + ORCID 校验 + `REPRODUCIBILITY.md` + `manifest.sha256`）。

```powershell
python -X utf8 "<技能目录>/scripts/paper_ingest.py" compile paper/manuscript.md --out-dir dist --targets docx,latex,pdf --math-mode omml
python -X utf8 "<技能目录>/scripts/thesis_audit.py" pre-review dist/paper.docx --out-dir dist/prereview --sarif dist/prereview.sarif.json
python -X utf8 "<技能目录>/scripts/paper_ingest.py" submit-pack dist/paper.docx --venue nature --out-dir dist/submit --strict
```
