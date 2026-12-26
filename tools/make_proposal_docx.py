# -*- coding: utf-8 -*-
"""把 开题报告.md 转成 Word 版开题报告（直接拿学校的 开题报告模版.docx 原文件填内容）。

生成：
  开题报告.docx          —— 在 开题报告模版.docx 原文件上填好内容的正式开题报告：
                          标题/信息表/字号沿用模板；第 4 节只列参考文献并写
                          “文献综述见文献综述附件。”；不含文末“提交前核对清单”
  文献综述附件.docx      —— 模板中“文献综述见文献综述附件”的附件（文献综述全文 + 参考文献）

依赖：python-docx（pip install python-docx）

运行：在仓库根目录执行
  python tools/make_proposal_docx.py
  （会读取同目录的 开题报告模版.docx，所以两文件要放在一起）

说明：改动 开题报告.md 后重新跑一遍本脚本即可刷新两份 Word 文档；
      主报告的版式是 Word 实际渲染→PDF 逐页调出来的，改字号/页边距/列宽后请重新导出 PDF 检查分页。
      注意：旧的“自建版式” build_main() 仍在文件里留着，但 __main__ 已改为调用
      build_main_template()（原模板版），不要改错函数。
"""
import os
import re
import sys

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from lxml import etree

BODY_CN = "宋体"          # 正文中文
HEAD_CN = "黑体"          # 标题中文
MONO = "新宋体"            # 代码/流程图等宽字体
EN = "Times New Roman"   # 西文/数字

TEXT_WIDTH = 16.1          # 版心宽度 cm（表格统一用这个宽度）
BOX_MARGIN_LR = 0.2        # 章节方框内左右边距 cm

# ---------------------------------------------------------------- XML 工具

def _ln(el):
    return etree.QName(el).localname


PPR_ORDER = [
    "pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr",
    "widowControl", "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs",
    "suppressAutoHyphens", "kinsoku", "wordWrap", "overflowPunct",
    "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
    "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents",
    "suppressOverlap", "jc", "textDirection", "textAlignment",
    "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr",
    "pPrChange",
]

TBLPR_ORDER = [
    "tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
    "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd",
    "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption",
    "tblDescription",
]


def insert_ordered(parent, child, order):
    """把 child 按 OOXML 架构规定的顺序插入 parent。"""
    idx = order.index(_ln(child))
    for e in list(parent):
        n = _ln(e)
        if n in order and order.index(n) > idx:
            e.addprevious(child)
            return child
    parent.append(child)
    return child


def remove_children(parent, names):
    for e in list(parent):
        if _ln(e) in names:
            parent.remove(e)


def set_run_font(run, name=None, size=None, bold=None, ea_only=False):
    """设置 run 字体。name 同时设 ascii/hAnsi/eastAsia。"""
    if bold is not None:
        run.bold = bold
    if size is not None:
        run.font.size = Pt(size)
    if name:
        rpr = run._element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        if ea_only:
            rf.set(qn("w:eastAsia"), name)
        else:
            rf.set(qn("w:ascii"), name)
            rf.set(qn("w:hAnsi"), name)
            rf.set(qn("w:eastAsia"), name)
            rf.set(qn("w:cs"), name)
    return run


def set_para_shading(p, fill="F2F2F2"):
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    insert_ordered(pPr, shd, PPR_ORDER)


def set_table_borders(table, sz=8, color="000000"):
    """给表格加/改全框线（sz 单位 1/8 pt）。"""
    tblPr = table._tbl.tblPr
    remove_children(tblPr, {"tblBorders"})
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement("w:" + edge)
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), str(sz))
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), color)
        borders.append(e)
    insert_ordered(tblPr, borders, TBLPR_ORDER)


def set_table_cell_mar(table, top=0, left=90, bottom=0, right=90):
    """表格单元格内边距（twips）。"""
    tblPr = table._tbl.tblPr
    remove_children(tblPr, {"tblCellMar"})
    mar = OxmlElement("w:tblCellMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement("w:" + side)
        e.set(qn("w:w"), str(val))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    insert_ordered(tblPr, mar, TBLPR_ORDER)


def set_table_widths(table, widths_cm, layout_fixed=True):
    """固定列宽（同时写 tblW / tblGrid / tcW）。"""
    twips = [int(round(w * 567)) for w in widths_cm]
    tblPr = table._tbl.tblPr
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        insert_ordered(tblPr, tblW, TBLPR_ORDER)
    tblW.set(qn("w:w"), str(sum(twips)))
    tblW.set(qn("w:type"), "dxa")

    if layout_fixed:
        remove_children(tblPr, {"tblLayout"})
        lay = OxmlElement("w:tblLayout")
        lay.set(qn("w:type"), "fixed")
        insert_ordered(tblPr, lay, TBLPR_ORDER)

    # gridCol
    grid = table._tbl.tblGrid
    for gc, w in zip(grid.findall(qn("w:gridCol")), twips):
        gc.set(qn("w:w"), str(w))

    for row in table.rows:
        for i, cell in enumerate(row.cells):
            if i < len(twips):
                tcPr = cell._tc.get_or_add_tcPr()
                tcW = tcPr.find(qn("w:tcW"))
                if tcW is None:
                    tcW = OxmlElement("w:tcW")
                    tcPr.insert(0, tcW)
                tcW.set(qn("w:w"), str(twips[i]))
                tcW.set(qn("w:type"), "dxa")
    for i, w in enumerate(widths_cm):
        if i < len(table.columns):
            table.columns[i].width = Cm(w)


def set_repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    h = OxmlElement("w:tblHeader")
    h.set(qn("w:val"), "true")
    trPr.append(h)


def set_row_cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:cantSplit")
    e.set(qn("w:val"), "true")
    trPr.append(e)


# ---------------------------------------------------------------- run/段落

def add_runs(p, text, size=None, font=None, force_bold=False):
    """把含 **粗体** 标记的文字加入段落。"""
    parts = text.split("**")
    for i, part in enumerate(parts):
        if part == "":
            continue
        r = p.add_run(part)
        if i % 2 == 1 or force_bold:
            r.bold = True
        if size is not None:
            r.font.size = Pt(size)
        if font:
            set_run_font(r, font)
    return p


def superscript_citations(p):
    """把正文段里的引用序号（[1]、[2-3] 等）设成上标（GB/T 7714 顺序编码制）。

    只用于正文段落；参考文献条目开头的 [n] 不要调用本函数。
    """
    from copy import deepcopy
    pat = re.compile(r"\[\d+(?:[-,，]\d+)*\]")
    for r in list(p.runs):
        text = r.text
        if not pat.search(text):
            continue
        rpr = deepcopy(r._r.rPr) if r._r.rPr is not None else None
        pieces, pos = [], 0
        for m in pat.finditer(text):
            if m.start() > pos:
                pieces.append((text[pos:m.start()], False))
            pieces.append((m.group(0), True))
            pos = m.end()
        if pos < len(text):
            pieces.append((text[pos:], False))
        for seg, sup in pieces:
            nr = p.add_run(seg)
            if rpr is not None:
                old = nr._r.rPr
                if old is not None:
                    nr._r.remove(old)
                nr._r.insert(0, deepcopy(rpr))
            if sup:
                nr.font.superscript = True
            r._r.addprevious(nr._r)
        r._r.getparent().remove(r._r)


def clear_cell_text(cell):
    """清空单元格文本（保留一个空段）。"""
    ps = cell.paragraphs
    for p in ps[1:]:
        p._p.getparent().remove(p._p)
    first = cell.paragraphs[0]
    for r in list(first.runs):
        r._r.getparent().remove(r._r)
    return first


def base_paragraph(p, line=1.5, before=0, after=0, align=None, keep_next=False):
    pf = p.paragraph_format
    pf.line_spacing = line
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if align is not None:
        p.alignment = align
    if keep_next:
        pf.keep_with_next = True
    return p


def set_first_line_chars(p, chars=2):
    """首行缩进 N 字符（同时写 firstLineChars 与 firstLine 兜底）。"""
    pPr = p._p.get_or_add_pPr()
    ind = pPr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        insert_ordered(pPr, ind, PPR_ORDER)
    ind.set(qn("w:firstLineChars"), str(int(chars * 100)))
    ind.set(qn("w:firstLine"), str(int(chars * 12 * 20)))  # 12pt 字 = 240 twips/字


def body_paragraph(cell_or_doc, text, first_chars=2, ref_style=False):
    p = cell_or_doc.add_paragraph()
    base_paragraph(p, line=1.5, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
    if ref_style:
        pf = p.paragraph_format
        pf.left_indent = Cm(0.95)
        pf.first_line_indent = Cm(-0.95)
    elif first_chars:
        set_first_line_chars(p, first_chars)
    add_runs(p, text)
    if not ref_style:
        superscript_citations(p)
    return p


# ---------------------------------------------------------------- 表格

def style_nested_table(t, widths_cm, header=True, cell_mar_v=20):
    try:
        t.style = "Table Grid"      # 原模板文档里没有 Table Grid 样式，下面自己画框线
    except KeyError:
        pass
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    set_table_widths(t, widths_cm)
    set_table_borders(t, sz=6)
    set_table_cell_mar(t, top=cell_mar_v, left=80, bottom=cell_mar_v, right=80)
    # 注意 <w:trPr> 里的子元素有固定顺序：cantSplit 必须排在 tblHeader 前面，
    # 否则 Word 会忽略表头重复（续页顶部不显示表头）。
    for row in t.rows:
        set_row_cant_split(row)
    if header and len(t.rows) > 1:
        set_repeat_header(t.rows[0])


def fill_cell(cell, text, size=10.5, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT):
    p = clear_cell_text(cell)
    base_paragraph(p, line=1.0, align=align)
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        r = p.add_run(ln)
        r.font.size = Pt(size)
        if bold:
            r.bold = True
        if i < len(lines) - 1:
            r.add_break()
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    return p


def display_width(s):
    """显示宽度（中文/全角=2，其他=1）。"""
    w = 0
    for ch in s:
        w += 2 if (ord(ch) > 127 and ch not in "①②③④⑤⑥⑦⑧⑨⑩") else 1
    return w


def add_nested_table(cell, rows, widths_cm, header=True, center_all=False,
                     center_short_cols=True, cell_mar_v=20):
    """在 cell 里插入一张表。rows: list of list of str."""
    nr, nc = len(rows), len(rows[0])
    t = cell.add_table(rows=nr, cols=nc)
    style_nested_table(t, widths_cm, header=header, cell_mar_v=cell_mar_v)

    # 判断每列是否居中（短列居中，长列左对齐）
    col_center = []
    for c in range(nc):
        if header and c == 0 and False:
            pass
        body = [rows[r][c] for r in range(1 if header else 0, nr)]
        col_center.append(center_all or (center_short_cols and body and
                                         max(display_width(x) for x in body) <= 14))

    for r in range(nr):
        for c in range(nc):
            txt = rows[r][c]
            is_hdr = header and r == 0
            if is_hdr:
                fill_cell(t.cell(r, c), txt, size=10.5, bold=True,
                          align=WD_ALIGN_PARAGRAPH.CENTER)
            else:
                al = WD_ALIGN_PARAGRAPH.CENTER if col_center[c] else WD_ALIGN_PARAGRAPH.LEFT
                fill_cell(t.cell(r, c), txt, size=10.5, bold=False, align=al)
    return t


def add_section_box(doc):
    """新建一个单格方框，返回 (table, cell) 和它的标题段（cell.paragraphs[0]）。"""
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    set_table_widths(t, [TEXT_WIDTH])
    set_table_borders(t, sz=8)
    set_table_cell_mar(t, top=60, left=int(BOX_MARGIN_LR * 567),
                       bottom=80, right=int(BOX_MARGIN_LR * 567))
    return t, t.cell(0, 0)


def add_gap(doc, h_pt=8):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing = Pt(h_pt)
    return p


# ---------------------------------------------------------------- 文档主体

def parse_md(path):
    text = open(path, encoding="utf-8").read()
    lines = text.split("\n")
    # 砍掉文末“提交前核对清单”（从 <!-- 注释开始）
    cut = next(i for i, l in enumerate(lines) if l.startswith("<!--"))
    lines = lines[:cut]
    # 去掉结尾的 --- 与空行
    while lines and (not lines[-1].strip() or lines[-1].strip() == "---"):
        lines.pop()

    # 标题行
    h1 = lines[0].lstrip("# ").strip()
    univ, report_title = h1.split(None, 1)
    univ_spaced = " ".join(univ)

    # 元信息（**键：** 值）
    meta = {}
    for l in lines[1:15]:
        m = re.match(r"^\*\*(.+?)[：:]\*\*\s*(.+)$", l.strip())
        if m:
            meta[m.group(1).strip()] = m.group(2).strip()

    start = next(i for i, l in enumerate(lines) if l.startswith("## "))
    blocks = []
    i = start
    while i < len(lines):
        l = lines[i]
        if not l.strip():
            i += 1
            continue
        if l.startswith("## "):
            blocks.append(["h2", l[3:].strip()])
            i += 1
        elif l.startswith("### "):
            blocks.append(["h3", l[4:].strip()])
            i += 1
        elif l.startswith("```"):
            j = i + 1
            buf = []
            while j < len(lines) and not lines[j].startswith("```"):
                buf.append(lines[j])
                j += 1
            blocks.append(["code", buf])
            i = j + 1
        elif l.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip()[1:-1].split("|")]
                # 跳过分隔行
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(["table", rows])
        elif l.strip() == "---":
            i += 1
        elif re.match(r"^\d+\.\s", l):
            blocks.append(["ol", l.strip()])
            i += 1
        else:
            blocks.append(["p", l.strip()])
            i += 1
    return univ_spaced, report_title, meta, blocks


def setup_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin, sec.bottom_margin = Cm(2.5), Cm(2.2)
    sec.left_margin, sec.right_margin = Cm(2.8), Cm(2.0)
    sec.header_distance, sec.footer_distance = Cm(1.5), Cm(1.2)

    nm = doc.styles["Normal"]
    nm.font.name = EN
    nm.font.size = Pt(12)
    rpr = nm.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    rf.set(qn("w:ascii"), EN)
    rf.set(qn("w:hAnsi"), EN)
    rf.set(qn("w:eastAsia"), BODY_CN)
    rf.set(qn("w:cs"), EN)
    nm.paragraph_format.line_spacing = 1.5
    nm.paragraph_format.space_before = Pt(0)
    nm.paragraph_format.space_after = Pt(0)
    return doc


def add_footer_page_number(section):
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p.add_run("— ")
    r1.font.size = Pt(10.5)
    r = p.add_run()
    r.font.size = Pt(10.5)
    fld1 = OxmlElement("w:fldChar"); fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld2 = OxmlElement("w:fldChar"); fld2.set(qn("w:fldCharType"), "separate")
    t = OxmlElement("w:t"); t.text = "1"
    fld3 = OxmlElement("w:fldChar"); fld3.set(qn("w:fldCharType"), "end")
    for el in (fld1, instr, fld2, t, fld3):
        r._r.append(el)
    r2 = p.add_run(" —")
    r2.font.size = Pt(10.5)


def add_title_block(doc, univ_spaced, report_title):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.0
    set_run_font(p.add_run(univ_spaced), HEAD_CN, size=16)

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p2.paragraph_format.space_after = Pt(12)
    p2.paragraph_format.line_spacing = 1.0
    set_run_font(p2.add_run(report_title), HEAD_CN, size=18)
    return p2


def add_info_table(doc, meta):
    t = doc.add_table(rows=4, cols=3)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    widths = [4.5, 6.7, 4.9]
    set_table_widths(t, widths)
    set_table_borders(t, sz=8)
    set_table_cell_mar(t, top=30, left=110, bottom=30, right=110)

    merged = t.cell(0, 0).merge(t.cell(1, 1))

    vals = {
        (0, 0): "题目名称：" + meta.get("题目名称", ""),
        (0, 2): "题目类型：" + meta.get("题目类型", ""),
        (1, 2): "题目来源：" + meta.get("题目来源", ""),
        (2, 0): "学生姓名：" + meta.get("学生姓名", ""),
        (2, 1): "学生学号：" + meta.get("学生学号", ""),
        (2, 2): "专业名称：" + meta.get("专业名称", ""),
        (3, 0): "导师姓名：" + meta.get("导师姓名", ""),
        (3, 1): "专业职称：" + meta.get("专业职称", ""),
        (3, 2): "指导人数：" + meta.get("指导人数", ""),
    }
    # 合并格：清掉两段合并来的空段，只留一段
    fill_cell(merged, vals[(0, 0)], size=12)
    for (r, c), v in vals.items():
        if (r, c) == (0, 0):
            continue
        fill_cell(t.cell(r, c), v, size=12)

    for i, row in enumerate(t.rows):
        row.height = Cm(1.0 if i != 2 else 1.1)
        row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
    return t


def add_signature_area(cell, sig_text):
    """指导教师/系主任签字栏：留白 + 右侧签字与日期。"""
    for _ in range(2):
        p = cell.add_paragraph()
        base_paragraph(p, line=1.5)
    p = cell.add_paragraph()
    base_paragraph(p, line=1.5, align=WD_ALIGN_PARAGRAPH.LEFT)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(TEXT_WIDTH - 0.7 - 2 * BOX_MARGIN_LR),
                                               WD_TAB_ALIGNMENT.RIGHT)
    r = p.add_run(sig_text)
    r.font.size = Pt(12)
    # 用右对齐 tab 把日期推到行尾
    r2 = p.add_run("\t")
    r2.font.size = Pt(12)
    r3 = p.add_run("年　　月　　日")
    r3.font.size = Pt(12)
    return p


def add_code_lines(cell, lines):
    """等宽字体 + 浅灰底，保留前导空格。"""
    for i, ln in enumerate(lines):
        p = cell.add_paragraph()
        pf = p.paragraph_format
        pf.line_spacing = 1.0
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.left_indent = Cm(0.25)
        set_para_shading(p, "F2F2F2")
        r = p.add_run(ln if ln else " ")
        set_run_font(r, MONO, size=10)
    # 让代码块和正文之间留一点空
    return p


def build_main(md_path, out_path):
    univ_spaced, report_title, meta, blocks = parse_md(md_path)
    doc = setup_document()
    doc.core_properties.title = "基于STM32的实验室器材管理系统设计与实现 开题报告"
    doc.core_properties.author = meta.get("学生姓名", "")

    add_title_block(doc, univ_spaced, report_title)
    add_info_table(doc, meta)
    add_gap(doc, 8)

    h2_no = 0
    cur_cell = None
    in_section = None
    # 按模板要求「文献综述见文献综述附件」：主报告里不重排综述全文，
    # 第 4 节只保留参考文献列表和 md 里写好的“文献综述见文献综述附件。”这一句；
    # 综述全文由 build_review_attachment() 单独生成到 文献综述附件.docx。
    skip_review = False

    for kind, val in blocks:
        if kind == "h2":
            h2_no += 1
            skip_review = False
            if cur_cell is not None:
                add_gap(doc, 8)
            t, cur_cell = add_section_box(doc)
            p = cur_cell.paragraphs[0]
            base_paragraph(p, line=1.2, before=2, after=2)
            p.paragraph_format.keep_together = True   # 标题两行不许被分页拆开
            set_run_font(p.add_run("%d. %s" % (h2_no, val)), HEAD_CN, size=14)
            in_section = h2_no
        elif skip_review:
            continue
        elif kind == "h3":
            if val == "文献综述":
                skip_review = True
                continue
            p = cur_cell.add_paragraph()
            base_paragraph(p, line=1.3, before=6, after=2)
            p.paragraph_format.keep_together = True
            set_run_font(p.add_run(val), HEAD_CN, size=12)
        elif kind == "p":
            if val.startswith("（此栏由") and val.endswith("填写）"):
                sig = "指导教师（签名）：" if "指导教师" in val else "教学系主任（签字）："
                p = body_paragraph(cur_cell, val, first_chars=0)
                add_signature_area(cur_cell, sig)
            elif re.match(r"^\[\d+\]", val):
                body_paragraph(cur_cell, val, ref_style=True)
            else:
                body_paragraph(cur_cell, val)
        elif kind == "ol":
            body_paragraph(cur_cell, val)
        elif kind == "table":
            hdr = val[0][0]
            if "起止日期" in hdr:
                widths = [3.7, 4.0, 3.2, 4.5]
                rows = [list(r) for r in val]
                for r in rows[1:]:
                    if "~" in r[0]:
                        a, b = r[0].split("~", 1)
                        r[0] = a + "\n~" + b
            elif hdr == "模块":
                widths = [2.8, 2.5, 4.3, 5.8]
            elif hdr == "数据块":
                widths = [2.4, 1.3, 8.2, 3.5]
            else:
                widths = [TEXT_WIDTH * 0.3] * len(val[0])
            t = add_nested_table(cur_cell, val, widths, center_all=("起止日期" in hdr))
        elif kind == "code":
            first = val[0].strip() if val else ""
            if first.startswith("┌"):
                # 帧格式 ASCII 图 → 转成 Word 表格（帧头/版本/…）
                rows = []
                for ln in val[1:4]:
                    cells = [c.strip() for c in ln.strip()[1:-1].split("│")]
                    rows.append(cells)
                add_nested_table(cur_cell, rows,
                                 [2.3, 1.9, 1.9, 2.3, 2.3, 3.1, 1.6],
                                 header=True, center_all=True)
            else:
                add_code_lines(cur_cell, val)

    add_footer_page_number(doc.sections[0])
    doc.save(out_path)
    print("written", out_path, os.path.getsize(out_path))


# ---------------------------------------------------------------- 文献综述附件

def build_review_attachment(md_path, out_path):
    """单独生成“文献综述附件.docx”。"""
    text = open(md_path, encoding="utf-8").read()
    lines = text.split("\n")
    # 取“### 文献综述”到“## 工作计划”的正文
    i0 = next(i for i, l in enumerate(lines) if l.strip() == "### 文献综述") + 1
    i1 = next(i for i, l in enumerate(lines) if l.startswith("## 工作计划"))
    paras = [l.strip() for l in lines[i0:i1] if l.strip() and not l.startswith("---")]

    # 参考文献部分（供附件后附）
    r0 = next(i for i, l in enumerate(lines) if l.strip() == "### 主要参考文献") + 1
    r1 = i0 - 1
    refs = [l.strip() for l in lines[r0:r1]
            if l.strip() and not l.startswith("---")
            and not l.strip().startswith("文献综述见文献综述附件")]

    # 顺序编码制（GB/T 7714）：附件里按文献综述正文首次引用 [n] 的先后重新编号。
    # md 的参考文献表按主报告（开题报告）的引用顺序编号（[1]~[16]），与综述里的引用顺序
    # 不同；这里按综述正文中 [n] 首次出现的次序重排列表，并同步替换正文中的编号。
    # 2026-12-26 老师反馈“参考文献格式不对，无序号”→ 正文引用改成 [n]，条目改为
    # 「[n] 作者.题名[J].刊名,年,卷(期):页码.」并严格按引用顺序编号。
    ref_map = {}
    for r in refs:
        m = re.match(r"^\[(\d+)\]\s*(.*)$", r)
        if m:
            ref_map[int(m.group(1))] = m.group(2)
    order = []
    for t in paras:
        for m in re.finditer(r"\[(\d+)\]", t):
            n = int(m.group(1))
            if n in ref_map and n not in order:
                order.append(n)
    for n in ref_map:
        if n not in order:
            order.append(n)
    num_map = {old: new for new, old in enumerate(order, 1)}

    def _renum(m):
        n = int(m.group(1))
        return "[%d]" % num_map[n] if n in num_map else m.group(0)

    paras = [re.sub(r"\[(\d+)\]", _renum, t) for t in paras]
    refs = ["[%d] %s" % (new, ref_map[old]) for new, old in enumerate(order, 1)]

    meta = {}
    for l in lines[1:15]:
        m = re.match(r"^\*\*(.+?)[：:]\*\*\s*(.+)$", l.strip())
        if m:
            meta[m.group(1).strip()] = m.group(2).strip()

    doc = setup_document()
    doc.core_properties.title = "文献综述"
    doc.core_properties.author = meta.get("学生姓名", "")

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.2
    set_run_font(p.add_run("文献综述"), HEAD_CN, size=18)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(12)
    p.paragraph_format.line_spacing = 1.2
    set_run_font(p.add_run("——基于STM32的实验室器材管理系统设计与实现"), HEAD_CN, size=14)

    info = ("学生姓名：%s　　学号：%s　　专业：%s　　指导教师：%s" %
            (meta.get("学生姓名", ""), meta.get("学生学号", ""),
             meta.get("专业名称", ""), meta.get("导师姓名", "")))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(12)
    set_run_font(p.add_run(info), BODY_CN, size=12, ea_only=True)

    for t in paras:
        body_paragraph(doc, t)

    p = doc.add_paragraph()
    base_paragraph(p, line=1.3, before=12, after=4, keep_next=True)
    set_run_font(p.add_run("参考文献"), HEAD_CN, size=14)

    for r in refs:
        body_paragraph(doc, r, ref_style=True)

    add_footer_page_number(doc.sections[0])
    doc.save(out_path)
    print("written", out_path, os.path.getsize(out_path))


# ---------------------------------------------------------------- 按原模板排版（主报告）

# 原模板里的小标题是彩色的：主要研究内容红色，其余橙色
TPL_H3_COLOR = {
    "主要研究内容": "FF0000",
    "预期成果": "FF5400",
    "研究方法": "FF5400",
    "技术路线": "FF5400",
    "可行性论证": "FF5400",
}


def _tpl_heading_para(p, text, color=None, before=2, after=2):
    """把已有段落 p 变成模板风格的小标题/节标题。"""
    pf = p.paragraph_format
    pf.line_spacing = 1.5
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    # 注意：不能在这里设 keep_with_next —— 表格行内的 keepNext 链会让 Word
    # 把整行（本表第 5 行，内容长达两三页）挪到下一页去，第一页只剩信息表。
    r = p.add_run(text)
    r.font.size = Pt(12)
    if color:
        r.font.color.rgb = RGBColor.from_string(color)
    return p


def _tpl_heading(cell, text, color=None, before=2, after=2):
    return _tpl_heading_para(cell.add_paragraph(), text, color=color,
                             before=before, after=after)


def _tpl_body(cell, text, first_chars=2, ref_style=False, color=None):
    """模板风格的正文段：Body Text 样式（段前段后 6pt）、1.5 倍行距、首行缩进 2 字符。"""
    p = cell.add_paragraph(style="Body Text")
    p.paragraph_format.line_spacing = 1.5
    if ref_style:
        p.paragraph_format.left_indent = Cm(0.95)
        p.paragraph_format.first_line_indent = Cm(-0.95)
    elif first_chars:
        set_first_line_chars(p, first_chars)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    add_runs(p, text)
    if not ref_style:
        superscript_citations(p)
    if color:
        for r in p.runs:
            r.font.color.rgb = RGBColor.from_string(color)
    return p


def _tpl_reset_cell(cell):
    """清空单元格内容（保留 tcPr），返回一个新建的空段。"""
    tc = cell._tc
    for el in list(tc):
        if el.tag != qn("w:tcPr"):
            tc.remove(el)
    return cell.add_paragraph()


def _split_by_h3(blocks):
    """把一段块按 h3 拆成若干 [h3名, 块列表]；h3 之前的内容 h3 名为空。"""
    parts = []
    cur = None
    for kind, val in blocks:
        if kind == "h3":
            cur = [val, []]
            parts.append(cur)
        else:
            if cur is None:
                cur = ["", []]
                parts.append(cur)
            cur[1].append((kind, val))
    return parts


def _tpl_render_blocks(cell, blocks):
    """把 md 块渲染进单元格（规则与旧 build_main 相同）。"""
    for kind, val in blocks:
        if kind == "p":
            if val.startswith("文献综述见文献综述附件"):
                p = _tpl_body(cell, val, first_chars=0, color="FF5400")
                # 段前段后归零，否则这一行会被挤到下一页单占一个框
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
            elif re.match(r"^\[\d+\]", val):
                _tpl_body(cell, val, ref_style=True)
            else:
                _tpl_body(cell, val)
        elif kind == "ol":
            _tpl_body(cell, val)
        elif kind == "table":
            hdr = val[0][0]
            if "起止日期" in hdr:
                widths = [3.7, 4.0, 3.2, 4.5]
                rows = [list(r) for r in val]
                for r in rows[1:]:
                    if "~" in r[0]:
                        a, b = r[0].split("~", 1)
                        r[0] = a + "\n~" + b
                add_nested_table(cell, rows, widths, center_all=True)
            elif hdr == "模块":
                add_nested_table(cell, val, [2.8, 2.5, 4.3, 5.8])
            elif hdr == "数据块":
                add_nested_table(cell, val, [2.4, 1.3, 8.2, 3.5])
            else:
                add_nested_table(cell, val, [TEXT_WIDTH * 0.3] * len(val[0]))
        elif kind == "code":
            first = val[0].strip() if val else ""
            if first.startswith("┌"):
                rows = []
                for ln in val[1:4]:
                    cells = [c.strip() for c in ln.strip()[1:-1].split("│")]
                    rows.append(cells)
                add_nested_table(cell, rows,
                                 [2.3, 1.9, 1.9, 2.3, 2.3, 3.1, 1.6],
                                 header=True, center_all=True)
            else:
                add_code_lines(cell, val)


def _tpl_box_table(doc, nrows, width=16.12):
    """模板里那种通栏单列方框表（宽度与原模板表一致：9139 twips ≈ 16.12cm）。"""
    t = doc.add_table(rows=nrows, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    set_table_widths(t, [width])
    set_table_borders(t, sz=8)
    set_table_cell_mar(t, top=40, left=110, bottom=40, right=110)
    return t


def build_main_template(md_path, out_path, template_path=None):
    """在 开题报告模版.docx 原文件上填内容，得到与原模板同版式的 开题报告.docx。"""
    univ_spaced, report_title, meta, blocks = parse_md(md_path)
    if template_path is None:
        template_path = os.path.join(os.path.dirname(os.path.abspath(md_path)),
                                     "开题报告模版.docx")
    doc = Document(template_path)
    body = doc.element.body

    # ---- 1. 删掉模板里表 0 之后的示例正文，只留表 0 与最后的 sectPr ----
    children = list(body)
    assert _ln(children[3]) == "tbl", "模板结构变了：第 4 个 body 元素不是表 0"
    assert _ln(children[-1]) == "sectPr"
    for ch in children[4:-1]:
        body.remove(ch)

    # ---- 2. 填表 0 的个人信息（格式沿用模板原有 run）----
    t0 = doc.tables[0]

    def _set_para(p, text):
        if p.runs:
            p.runs[0].text = text
            for r in p.runs[1:]:
                r._r.getparent().remove(r._r)
        else:
            p.add_run(text)

    def _set_field(cell, text):
        """把单元格里第一个非空段落的文字改成 text（沿用原 run 的格式）。"""
        for p in cell.paragraphs:
            if p.text.strip():
                _set_para(p, text)
                return
        cell.paragraphs[0].add_run(text)

    # 信息表的每一格都以 开题报告.md 的 meta 为准（2026-12-26：指导人数按同导师同学
    # 杨娟的表格改为 23，模板预填的 15 作废）
    _set_field(t0.cell(0, 0), "题目名称：" + meta.get("题目名称", ""))
    _set_field(t0.cell(0, 2), "题目类型：" + meta.get("题目类型", ""))
    _set_field(t0.cell(1, 2), "题目来源：" + meta.get("题目来源", ""))
    _set_field(t0.cell(2, 0), "学生姓名：" + meta.get("学生姓名", ""))
    # 模板这一格把“学  生  学  号”和“：学号”拆成了两段，保留原样只换第二段
    _set_para(t0.cell(2, 1).paragraphs[1], "：" + meta.get("学生学号", ""))
    _set_field(t0.cell(2, 2), "专业名称：" + meta.get("专业名称", ""))
    _set_field(t0.cell(3, 0), "导师姓名：" + meta.get("导师姓名", ""))
    _set_field(t0.cell(3, 1), "专业职称：" + meta.get("专业职称", ""))
    _set_field(t0.cell(3, 2), "指导人数：" + meta.get("指导人数", ""))

    # ---- 3. 拆 md 的 7 个一级章节 ----
    secs = []
    cur = None
    for kind, val in blocks:
        if kind == "h2":
            cur = [val, []]
            secs.append(cur)
        elif cur is not None:
            cur[1].append((kind, val))
    assert len(secs) == 7, "md 应有 7 个 ## 章节，实际 %d 个" % len(secs)

    # ---- 4. 表 0 第 5 行 = 第 1 节（主要研究内容、预期成果）----
    # 原模板这两行被设了最小行高（11.5cm / 19.2cm）用来撑版面；我们内容长度不同，
    # 去掉最小行高，让行高随内容自然伸缩。
    for ri in (4, 5):
        tr = t0.rows[ri]._tr
        trPr = tr.find(qn("w:trPr"))
        if trPr is not None:
            for h in trPr.findall(qn("w:trHeight")):
                trPr.remove(h)

    c4 = t0.cell(4, 0)
    p = _tpl_reset_cell(c4)
    _tpl_heading_para(p, "1. %s：" % secs[0][0])
    for name, content in _split_by_h3(secs[0][1]):
        if name:
            _tpl_heading(c4, name + "：", TPL_H3_COLOR.get(name))
        _tpl_render_blocks(c4, content)

    # ---- 5. 表 0 第 6 行 = 第 2 节开头（拟采用的研究思路 + 研究方法）----
    sec2_parts = _split_by_h3(secs[1][1])
    sec2_map = dict(sec2_parts)
    c5 = t0.cell(5, 0)
    p = _tpl_reset_cell(c5)
    _tpl_heading_para(p, "2. %s：" % secs[1][0])
    _tpl_heading(c5, "研究方法：", "FF5400")
    _tpl_render_blocks(c5, sec2_map["研究方法"])

    # ---- 6. 通栏方框表：技术路线 / 可行性论证 / 3. 现有工作基础 / 4. 参考文献 ----
    add_gap(doc, 8)
    t1 = _tpl_box_table(doc, 4)

    c = t1.cell(0, 0)
    _tpl_heading_para(c.paragraphs[0], "技术路线：", "FF5400")
    _tpl_render_blocks(c, sec2_map["技术路线"])

    c = t1.cell(1, 0)
    _tpl_heading_para(c.paragraphs[0], "可行性论证：", "FF5400")
    _tpl_render_blocks(c, sec2_map["可行性论证"])

    c = t1.cell(2, 0)
    _tpl_heading_para(c.paragraphs[0], "3. %s：" % secs[2][0], "FF5400")
    _tpl_render_blocks(c, secs[2][1])

    c = t1.cell(3, 0)
    _h4 = _tpl_heading_para(c.paragraphs[0], "4. %s：" % secs[3][0])
    # 只在这一个标题上开 keepNext，避免“4. 主要参考文献…”孤零零落在页底
    _h4.paragraph_format.keep_with_next = True
    # 第 4 节只渲染“主要参考文献”（含 md 里的“文献综述见文献综述附件。”一句）；
    # “### 文献综述”整节不进主报告，全文只在 文献综述附件.docx 里。
    for name, content in _split_by_h3(secs[3][1]):
        if name == "主要参考文献":
            _tpl_render_blocks(c, content)

    # ---- 7. 通栏方框表：5. 工作计划 + 6. 指导教师评价 ----
    add_gap(doc, 8)
    t2 = _tpl_box_table(doc, 2)

    c = t2.cell(0, 0)
    _tpl_heading_para(c.paragraphs[0], "5. %s" % secs[4][0])
    _tpl_render_blocks(c, secs[4][1])

    c6 = t2.cell(1, 0)
    p = _tpl_reset_cell(c6)
    _tpl_heading_para(p, "6. %s：" % secs[5][0])
    for kind, val in secs[5][1]:
        if kind in ("p", "ol"):
            _tpl_body(c6, val, first_chars=0)
    add_signature_area(c6, "指导教师（签名）：")

    # ---- 8. 单独的方框：7. 评审意见 ----
    add_gap(doc, 8)
    t3 = _tpl_box_table(doc, 1)
    set_row_cant_split(t3.rows[0])   # 整块不许被分页拆开（否则签字行会单独掉到下一页）
    c7 = t3.cell(0, 0)
    _tpl_heading_para(c7.paragraphs[0], "7. %s：" % secs[6][0])
    for kind, val in secs[6][1]:
        if kind in ("p", "ol"):
            _tpl_body(c7, val, first_chars=0)
    add_signature_area(c7, "教学系主任（签字）：")

    doc.add_paragraph()   # 表后至少留一段，避免 Word 把表格贴到页底时出问题
    doc.save(out_path)
    print("written", out_path, os.path.getsize(out_path))


if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # 允许脚本位于别处：用命令行参数或当前目录
    md = sys.argv[1] if len(sys.argv) > 1 else "开题报告.md"
    out = sys.argv[2] if len(sys.argv) > 2 else "开题报告.docx"
    build_main_template(md, out)
    build_review_attachment(md, "文献综述附件.docx")
