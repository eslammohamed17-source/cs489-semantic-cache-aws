"""Writes content into the course's IEEE report template (config/CS489_Phase2_Report_Template.docx) using
the template's own paragraph and table formatting (Times New Roman, two columns, TABLE I / Fig. 1 captions)."""
import copy
import re
from xml.sax.saxutils import escape

from docx import Document
from docx.oxml import parse_xml
from docx.shared import Inches

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
TNR = '<w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV"]


def r(text, b=False, i=False, size=None, caps=False, color=None):
    pr = TNR + ("<w:b/><w:bCs/>" if b else "") + ("<w:i/><w:iCs/>" if i else "") + ("<w:smallCaps/>" if caps else "")
    pr += f'<w:color w:val="{color}"/>' if color else ""
    pr += f'<w:sz w:val="{int(size * 2)}"/><w:szCs w:val="{int(size * 2)}"/>' if size else ""
    parts = str(text).split("\t")
    runs = []
    for k, part in enumerate(parts):
        if k:
            runs.append(f"<w:r><w:rPr>{pr}</w:rPr><w:tab/></w:r>")
        if part:
            runs.append(f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{escape(part)}</w:t></w:r>')
    return "".join(runs)


class IEEEDoc:
    def __init__(self, template):
        self.doc = Document(str(template))
        self.body = self.doc.element.body
        self.final_sect = self.body.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sectPr")
        m = re.search(r"<w:pgSz[^>]*/>", self.final_sect.xml)
        m2 = re.search(r"<w:pgMar[^>]*/>", self.final_sect.xml)
        self.pg = (m.group(0) if m else "") + (m2.group(0) if m2 else "")
        self.tab_n = self.fig_n = self.eq_n = 0

    # ---- front matter -----------------------------------------------------------------------
    def replace_text(self, old, new, count=1):
        """Replace a placeholder inside one paragraph (all runs merged into the first run)."""
        done = 0
        for p in self._all_paragraphs():
            if done >= count:
                break
            if old in p.text:
                full = p.text.replace(old, new, 1)
                runs = p.runs
                runs[0].text = full
                for extra in runs[1:]:
                    extra._r.getparent().remove(extra._r)
                done += 1
        return done

    def remove_paragraph(self, text):
        """Remove the first paragraph (also inside tables) whose text contains `text`."""
        for p in self._all_paragraphs():
            if text in p.text:
                p._p.getparent().remove(p._p)
                return True
        return False

    def _all_paragraphs(self):
        yield from self.doc.paragraphs
        for t in self.doc.tables:
            for row in t.rows:
                for cell in row.cells:
                    yield from cell.paragraphs

    def keep_authors(self, n):
        """The author block is one table row with four cells; keep the first n and widen them."""
        for t in self.doc.tables:
            if "[Student Name 1]" in t._tbl.xml or any("Student" in c.text for c in t.rows[0].cells):
                tr = t._tbl.tr_lst[0]
                tcs = tr.tc_lst
                total = sum(int(g.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w"))
                            for g in t._tbl.tblGrid.gridCol_lst)
                for tc in tcs[n:]:
                    tr.remove(tc)
                grid = t._tbl.tblGrid
                for g in grid.gridCol_lst[n:]:
                    grid.remove(g)
                w = total // n
                for g in grid.gridCol_lst:
                    g.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w", str(w))
                for tc in tr.tc_lst:
                    tcw = tc.tcPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tcW") \
                        if tc.tcPr is not None else None
                    if tcw is not None:
                        tcw.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w", str(w))
                return True
        return False

    def drop_paragraph_containing(self, s):
        for p in list(self.doc.paragraphs):
            if s in p.text:
                p._p.getparent().remove(p._p)

    def truncate_from(self, marker):
        """Remove every body element from the paragraph that starts with `marker` to the end (keeps final sectPr)."""
        start = None
        for el in self.body.iterchildren():
            if start is None and el.tag.endswith("}p") and "".join(el.itertext()).startswith(marker):
                start = el
            if start is not None and el is not self.final_sect:
                pass
        if start is None:
            raise ValueError(f"marker {marker!r} not found in template")
        rm, on = [], False
        for el in list(self.body.iterchildren()):
            if el is start:
                on = True
            if on and el is not self.final_sect:
                rm.append(el)
        for el in rm:
            self.body.remove(el)

    # ---- content --------------------------------------------------------------------------------
    def _add(self, xml):
        el = parse_xml(xml)
        self.final_sect.addprevious(el)
        return el

    def p(self, runs_xml, ppr):
        return self._add(f"<w:p {W}><w:pPr>{ppr}</w:pPr>{runs_xml}</w:p>")

    def abstract(self, text):
        self.p(r("Abstract", b=True, i=True, size=9) + r("—" + text, b=True, size=9),
               '<w:spacing w:after="60"/><w:jc w:val="both"/>')

    def index_terms(self, text):
        self.p(r("Index Terms", b=True, i=True, size=9) + r("—" + text, b=True, size=9),
               '<w:spacing w:after="120"/><w:jc w:val="both"/>')

    def h1(self, text):
        self.p(r(text, caps=True), '<w:pStyle w:val="Heading1"/>')

    def h2(self, text):
        self.p(r(text, i=True), '<w:pStyle w:val="Heading2"/>')

    def text(self, *parts):
        """Body paragraph; parts are strings or (text, 'b'|'i') tuples."""
        xml = "".join(r(x) if isinstance(x, str) else r(x[0], b="b" in x[1], i="i" in x[1]) for x in parts)
        self.p(xml, '<w:spacing w:after="0" w:line="240"/><w:ind w:firstLine="202"/><w:jc w:val="both"/>')

    def bullets(self, items):
        for it in items:
            xml = r(it) if isinstance(it, str) else r(it[0], b=True) + r(it[1])
            self.p(xml, '<w:pStyle w:val="ListParagraph"/><w:numPr><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr>'
                        '<w:spacing w:after="0"/><w:jc w:val="both"/>')

    def equation(self, eq):
        self.eq_n += 1
        self.p(r("\t") + r(eq, i=True) + r(f"\t({self.eq_n})"),
               '<w:tabs><w:tab w:val="center" w:pos="2520"/><w:tab w:val="right" w:pos="5040"/></w:tabs>'
               '<w:spacing w:after="80" w:before="80"/>')
        return self.eq_n

    def centered_heading(self, text):
        self.p(r(text, caps=True), '<w:keepNext/><w:spacing w:after="80" w:before="200"/><w:jc w:val="center"/>')

    def table(self, title, header, rows, widths, font=8, bold_rows=(), total=5040):
        self.tab_n += 1
        self.p(r(f"TABLE {ROMAN[self.tab_n]}", size=8),
               '<w:keepNext/><w:spacing w:after="0" w:before="160"/><w:jc w:val="center"/>')
        self.p(r(title, caps=True, size=8), '<w:keepNext/><w:spacing w:after="80"/><w:jc w:val="center"/>')
        scale = total / sum(widths)
        ws = [int(w * scale) for w in widths]
        mar = ('<w:tcMar><w:top w:type="dxa" w:w="30"/><w:left w:type="dxa" w:w="60"/>'
               '<w:bottom w:type="dxa" w:w="30"/><w:right w:type="dxa" w:w="60"/></w:tcMar>')

        def cell(txt, w, head=False, bold=False, align="left"):
            shd = '<w:shd w:fill="D9D9D9" w:color="auto" w:val="clear"/>' if head else ""
            return (f'<w:tc><w:tcPr><w:tcW w:type="dxa" w:w="{w}"/>{shd}{mar}<w:vAlign w:val="center"/></w:tcPr>'
                    f'<w:p><w:pPr><w:spacing w:after="0"/><w:jc w:val="{"center" if head else align}"/></w:pPr>'
                    f'{r(txt, b=head or bold, size=font)}</w:p></w:tc>')

        b = ('<w:tblBorders>' + "".join(f'<w:{s} w:val="single" w:color="000000" w:sz="4"/>'
                                         for s in ["top", "left", "bottom", "right", "insideH", "insideV"])
             + '</w:tblBorders>')
        xml = [f'<w:tbl {W}><w:tblPr><w:tblW w:type="dxa" w:w="{sum(ws)}"/><w:jc w:val="center"/>{b}'
               '<w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>'
               + "".join(f'<w:gridCol w:w="{w}"/>' for w in ws) + "</w:tblGrid>"]
        xml.append('<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>'
                   + "".join(cell(h, w, head=True) for h, w in zip(header, ws)) + "</w:tr>")
        for k, row in enumerate(rows):
            xml.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>'
                       + "".join(cell(str(v), w, bold=k in bold_rows) for v, w in zip(row, ws)) + "</w:tr>")
        xml.append("</w:tbl>")
        self._add("".join(xml))
        self.p("", '<w:spacing w:after="60"/>')
        return f"Table {ROMAN[self.tab_n]}"

    def _section_break(self, cols):
        self._add(f'<w:p {W}><w:pPr><w:sectPr><w:type w:val="continuous"/>{self.pg}'
                  f'<w:cols w:space="360" w:num="{cols}"/><w:docGrid w:linePitch="360"/></w:sectPr></w:pPr></w:p>')

    def figure(self, path, caption, wide=False):
        if not path or not path.exists():
            self.text(f"[figure not available: {getattr(path, 'name', path)}]")
            return None
        self.fig_n += 1
        if wide:
            self._section_break(2)   # end the two-column part before a full-width figure
        p = self.doc.add_paragraph()
        p.alignment = 1
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = 0
        p.add_run().add_picture(str(path), width=Inches(7.0 if wide else 3.45))
        self.p(r(f"Fig. {self.fig_n}. ", size=8) + r(caption, size=8),
               '<w:spacing w:after="160" w:before="80"/><w:jc w:val="both"/>')
        if wide:
            self._section_break(1)   # back to two columns afterwards
        return f"Fig. {self.fig_n}"

    def reference(self, n, text):
        self.p(r(f"[{n}]\t{text}", size=8),
               '<w:tabs><w:tab w:val="left" w:pos="360"/></w:tabs><w:spacing w:after="40"/>'
               '<w:ind w:left="360" w:hanging="360"/><w:jc w:val="both"/>')

    def check(self, text):
        self.p(r(f"☑\t{text}", size=9),
               '<w:tabs><w:tab w:val="left" w:pos="288"/></w:tabs><w:spacing w:after="20"/><w:ind w:left="288" w:hanging="288"/>')

    def save(self, path):
        self.doc.save(str(path))
