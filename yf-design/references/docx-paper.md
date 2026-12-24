# 学术论文与专业文档 DOCX 排版规范

## 核心排版纪律

- **中英双字体显式绑定**：所有正文、标题、表格、页眉页脚与参考文献均在 OOXML `w:rFonts` 中显式写入 `w:eastAsia`（中文：`SimSun` 宋体 / `SimHei` 黑体 / `Microsoft YaHei` 微软雅黑）与 `w:ascii`/`w:hAnsi`（英文与数字：`Times New Roman` / `Segoe UI`），避免在 Word 或 WPS 打开时中文回退错乱。
- **中文论文规范（`template: "cn-paper"`）**：A4 页面（上下 2.54cm、左右 2.8cm）、正文五号宋体（10.5pt）1.5 倍行距、首行缩进 2 字符（21pt）、一级黑体 15pt / 二级 13pt / 三级 11.5pt 且启用 `keep_with_next` 防止标题孤立页尾。
- **学术三线表**：仅保留顶线（1.5pt）、表头底线（0.75pt）和底线（1.5pt），取消竖线；开启 `w:tblHeader` 跨页重复表头；表注居中置顶，数字右对齐。
- **公式编号与插图**：独立公式用无边框两列表实现「居中公式 + 右对齐 `(1)` 编号」；插图居中且与下方图注保持 `keep_with_next` 同页；参考文献采用 GB/T 7714 悬挂缩进（0.75cm）。
- **页码与目录**：首页可隐藏页眉，页脚插入原生 Word `PAGE` / `NUMPAGES` 域代码，可选插入原生 `TOC` 域（在 Word 中按 `F9` 更新页码）。
- **保护原稿**：修改已有 `.docx` 时先在副本操作，不覆盖原文件。

## JSON 输入结构与命令示例

```json
{
  "title": "基于多模态特征融合的步进电机状态监测方法研究",
  "authors": ["张三", "李四"],
  "affiliation": "某某大学电子信息学院",
  "date": "2026年12月",
  "template": "cn-paper",
  "palette": "academic-paper",
  "toc": false,
  "abstract": "针对步进电机失步与过热故障难以及时感知的问题……",
  "keywords": ["步进电机", "多模态融合", "故障诊断"],
  "sections": [
    {
      "heading": "1 引言",
      "paragraphs": ["第一段正文……"],
      "equations": [{"expr": "L = L_ce + λ L_reg", "number": "1"}],
      "tables": [{"caption": "表 1 不同方法性能对比", "headers": ["方法", "准确率(%)", "时延(ms)"], "rows": [["基线", 91.2, 18.4], ["本文方法", 96.8, 12.1]]}],
      "figures": [{"path": "fig1.png", "caption": "图 1 模型收敛曲线对比", "width_in": 5.0}]
    }
  ],
  "references": [
    "作者. 文献题名[J]. 期刊名, 2025, 42(3): 12-20."
  ]
}
```

```powershell
# 由 JSON 生成出版级论文 DOCX 并自动运行结构/字体/占位符审计
python -X utf8 "<技能目录>/scripts/docx_builder.py" build paper.json --out dist/paper.docx --palette academic-paper

# 单独审计已有 DOCX
python -X utf8 "<技能目录>/scripts/docx_builder.py" inspect dist/paper.docx
```

## 交付前核对

1. 确认 `docx_builder.py inspect` 返回 `ok: true`（无 `empty-document`、`missing-eastasia-font`、`placeholder-leak`）。
2. 若本机装有 LibreOffice（`soffice`）或 Word，可进一步转 PDF 后用 `pdf_builder.py to-images` 导出页图复核跨页断行与图注对齐。
