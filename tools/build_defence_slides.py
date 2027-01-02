"""The defence slides, report/bao-ve.pptx, editable in PowerPoint.

    pip install python-pptx pandas
    python tools/build_defence_slides.py

Every result comes from the same generated files as the thesis (report/generated/*-so-lieu.tex), so a slide cannot
show another number than the text. Only the results that the thesis types by hand are typed here too."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor as C
from pptx.enum.chart import XL_CHART_TYPE as T
from pptx.enum.chart import XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR as V
from pptx.enum.text import PP_ALIGN as A
from pptx.oxml.ns import qn
from pptx.util import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "report/figures"
RED, INK, GREY, PALE, LINE = C(0xB4, 0x2B, 0x33), C(0x22, 0x26, 0x2E), C(0x4E, 0x54, 0x5E), C(0xF6, 0xE9, 0xE9), C(0xC9, 0xCC, 0xD2)
BLUE, LIGHT, WHITE = C(0x2F, 0x4B, 0x6E), C(0xA9, 0xAF, 0xB9), C(255, 255, 255)
XMLNS = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'

NUMBERS: dict[str, str] = {}
for path in sorted((ROOT / "report/generated").glob("*-so-lieu.tex")):
    for key, value in re.findall(r"so@([^\\}]+)\\endcsname\{(.*)\}", path.read_text()):
        NUMBERS[key] = value


def so(key: str, digits: int | None = None) -> str:
    """A number of the thesis, written the Vietnamese way."""
    value = NUMBERS[key]
    return vn(float(value), digits) if digits is not None else value.replace("-", "−").replace(".", ",")


def vn(value: float, digits: int) -> str:
    text = f"{value:,.{digits}f}"
    if float(text.replace(",", "")) == 0:
        text = text.replace("-", "")
    return text.replace(",", "_").replace(".", ",").replace("_", ".").replace("-", "−")


def gain(key: str, digits: int = 2) -> str:
    low, high = float(NUMBERS[f"{key}/low"]), float(NUMBERS[f"{key}/high"])
    middle = NUMBERS.get(f"{key}/giam") or NUMBERS.get(f"{key}/estimate") or NUMBERS[f"{key}/gain"]
    return f"{vn(float(middle), digits)}\n({vn(low, digits)} đến {vn(high, digits)})"


deck = Presentation()
deck.slide_width, deck.slide_height = Cm(33.867), Cm(19.05)
LAYOUT = deck.slide_layouts[5]  # title only, so that the outline view keeps real titles


def fill(frame, paragraphs, size, color=INK, bold=False, align=None, gap=6):
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    for k, paragraph in enumerate([paragraphs] if isinstance(paragraphs, str) else paragraphs):
        p = frame.paragraphs[0] if k == 0 else frame.add_paragraph()
        p.space_after = Pt(gap)
        if align is not None:
            p.alignment = align
        for i, part in enumerate(paragraph.split("**")):  # **bold**
            if part:
                run = p.add_run()
                run.text = part
                run.font.size, run.font.bold, run.font.name = Pt(size), bold or i % 2 == 1, "Arial"
                run.font.color.rgb = color


def text(slide, x, y, w, h, paragraphs, size=17, color=INK, bold=False, align=None, anchor=V.TOP, gap=6):
    box = slide.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(h))
    fill(box.text_frame, paragraphs, size, color, bold, align, gap)
    box.text_frame.vertical_anchor = anchor
    return box


def new(title, notes, size=27):
    slide = deck.slides.add_slide(LAYOUT)
    head = slide.shapes.title
    head.left, head.top, head.width, head.height = Cm(1.5), Cm(0.9), Cm(30.8), Cm(2.3)
    head.text_frame.clear()
    fill(head.text_frame, title, size, INK, True, A.LEFT, 0)
    head.text_frame.vertical_anchor = V.MIDDLE
    slide.notes_slide.notes_text_frame.text = notes.strip()
    if len(deck.slides) > 1:
        text(slide, 31.2, 17.9, 1.6, 0.8, str(len(deck.slides)), 12, GREY, align=A.RIGHT)
    return slide


def small(slide, words, y=16.9, x=1.5, w=29.4):
    text(slide, x, y, w, 1.4, words, 12, GREY)


def table(slide, x, y, widths, rows, size=15, rh=1.1, hot=(), left=1):
    shape = slide.shapes.add_table(len(rows), len(widths), Cm(x), Cm(y), Cm(sum(widths)), Cm(rh * len(rows)))
    grid = shape.table
    properties = grid._tbl.tblPr
    properties.set("bandRow", "0")
    properties.set("firstRow", "0")
    properties.find(qn("a:tableStyleId")).text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # no style, table grid
    for j, width in enumerate(widths):
        grid.columns[j].width = Cm(width)
    for i, row in enumerate(rows):
        grid.rows[i].height = Cm(rh)
        for j, value in enumerate(row):
            cell = grid.cell(i, j)
            cell.vertical_anchor = V.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = C(0x3A, 0x3F, 0x4A) if i == 0 else PALE if i in hot else WHITE
            fill(cell.text_frame, value.split("\n"), size, WHITE if i == 0 else INK, i == 0 or i in hot, A.LEFT if j < left else A.CENTER, 0)
            cell.margin_top = cell.margin_bottom = Cm(0.08)
            cell.margin_left = cell.margin_right = Cm(0.25)
            borders = cell._tc.get_or_add_tcPr()
            for k, side in enumerate(("lnL", "lnR", "lnT", "lnB")):
                borders.insert(k, etree.fromstring(f'<a:{side} {XMLNS} w="9525"><a:solidFill><a:srgbClr val="C9CCD2"/></a:solidFill></a:{side}>'))


def style(holder, size, color=INK, bold=False):
    holder.font.size, holder.font.bold, holder.font.name = Pt(size), bold, "Arial"
    holder.font.color.rgb = color


def chart(slide, kind, categories, series, x, y, w, h, colors, title=None, size=13, labels=None, low=0, high=None, gap=60, legend=False, axis=False):
    data = CategoryChartData()
    data.categories = categories
    for name, values in series:
        data.add_series(name, values)
    c = slide.shapes.add_chart(kind, Cm(x), Cm(y), Cm(w), Cm(h), data).chart
    style(c, size)
    c.has_title = bool(title)
    if title:
        c.chart_title.text_frame.text = title
        style(c.chart_title.text_frame.paragraphs[0].runs[0], size + 1, INK, True)
        c.chart_title.include_in_layout = False
    c.has_legend = legend
    if legend:
        c.legend.position, c.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
        style(c.legend, size)
    values, names = c.value_axis, c.category_axis
    values.has_major_gridlines = values.visible = axis
    values.minimum_scale = low
    if high:
        values.maximum_scale = high
    if axis:
        values.major_gridlines.format.line.color.rgb = C(0xE4, 0xE6, 0xEA)
        values.format.line.fill.background()
    names.format.line.color.rgb = LINE
    names.major_tick_mark, names.tick_label_position = XL_TICK_MARK.NONE, XL_TICK_LABEL_POSITION.LOW
    if kind == T.BAR_CLUSTERED:
        names.reverse_order = True
    if kind != T.LINE:
        c.plots[0].gap_width = gap
    for s, color in zip(c.plots[0].series, colors):
        if kind == T.LINE:
            s.smooth = False
            s.format.line.color.rgb, s.format.line.width = color[0], Pt(color[1])
            s.marker.style = XL_MARKER_STYLE.NONE
        else:
            s.format.fill.solid()
            s.format.fill.fore_color.rgb = color
            s.invert_if_negative = False
    for s, words in zip(c.plots[0].series, labels or []):
        for i, word in enumerate(words):
            label = s.points[i].data_label
            label.has_text_frame = True
            label.text_frame.text = word
            style(label.text_frame.paragraphs[0].runs[0], size, INK, True)
            label.position = XL_LABEL_POSITION.OUTSIDE_END
    return c


def box(slide, x, y, w, h, words, size=15, face=WHITE, edge=RED, color=INK, bold=False):
    b = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Cm(x), Cm(y), Cm(w), Cm(h))
    b.fill.solid()
    b.fill.fore_color.rgb, b.line.color.rgb, b.line.width, b.shadow.inherit = face, edge, Pt(1.5), False
    fill(b.text_frame, words.split("\n"), size, color, bold, A.CENTER, 0)
    b.text_frame.vertical_anchor = V.MIDDLE
    return b


def arrow(slide, x1, y1, x2, y2, color=INK):
    line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Cm(x1), Cm(y1), Cm(x2), Cm(y2))
    line.line.color.rgb, line.line.width = color, Pt(1.5)
    line.line._get_or_add_ln().append(etree.fromstring(f'<a:tailEnd {XMLNS} type="triangle"/>'))


def picture(slide, name, x, y, w):
    p = slide.shapes.add_picture(str(FIGURES / name), Cm(x), Cm(y), width=Cm(w))
    p.line.color.rgb = LINE


demand = pd.read_csv(ROOT / "experiments/levels/series/platelets.csv", parse_dates=["date"]).set_index("date").demand.asfreq("D")
level = demand.fillna(demand.shift(7)).shift(1).rolling(90, min_periods=28).mean()
assert demand.notna().sum() == 1460 and demand[demand.isna()].index.strftime("%Y-%m-%d").tolist() == ["2019-03-01"]
mean = {year: demand.loc[str(year)].mean() for year in range(2016, 2020)}

# 1 ---------------------------------------------------------------------------------------------------------------
s = new("Bloodcast", """
Giới thiệu ngắn: tên, đề tài, giáo viên hướng dẫn. Khoảng 20 giây.
Nói một câu về màn hình bên phải: đây là thứ bệnh viện nhìn thấy mỗi sáng, gồm một con số dự kiến và một khoảng thấp đến cao.
""", 44)
text(s, 1.5, 3.6, 15, 3, "Hệ thống MLOps dự báo nhu cầu tiểu cầu hằng đêm", 24, RED, True)
text(s, 1.5, 8.4, 14.5, 7, ["**Sinh viên thực hiện:** [họ tên, MSSV]", "**Giảng viên hướng dẫn:** [họ tên]", "**Khoa, trường:** [điền]", "Tháng 02/2027"], 18, gap=10)
picture(s, "web-du-bao.png", 17.2, 5.2, 15.2)
text(s, 17.2, 14.7, 15.2, 0.9, "Trang dự báo cho ngày 30/11/2019, phát lại trên dữ liệu công khai", 13, GREY)

# 2 ---------------------------------------------------------------------------------------------------------------
s = new("Có mô hình dự báo tốt rồi thì còn thiếu gì?", """
Ý chính: train được một mô hình mới là bắt đầu. Khi dùng mỗi ngày thì số liệu có thể sai, nhu cầu có thể đổi, máy có thể hỏng giữa đêm.
MLOps là phần lo mấy chuyện đó. Đề tài không hỏi "mô hình nào tốt nhất" mà hỏi "hệ thống thích nghi được đến đâu".
Bốn câu bên phải cũng là bố cục của phần kết quả.
""")
text(s, 1.5, 3.8, 14.3, 11.5, [
    "**Bài toán**", "Tiểu cầu chỉ giữ được vài ngày. Chuẩn bị ít thì thiếu, nhiều thì phải hủy.",
    f"Bệnh viện trong dữ liệu dùng khoảng {vn(mean[2019], 0)} túi mỗi ngày trong năm 2019.", "",
    "**Khi chạy mỗi ngày, mô hình gặp ba chuyện**", "1.  Số liệu bị thiếu hoặc nhập sai.", "2.  Nhu cầu thay đổi so với lúc train.", "3.  Máy hoặc chương trình hỏng giữa đêm."], 18, gap=8)
b = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Cm(17.2), Cm(3.8), Cm(15.1), Cm(11.2))
b.fill.solid()
b.fill.fore_color.rgb, b.shadow.inherit = PALE, False
b.line.fill.background()
text(s, 18.2, 4.5, 13.2, 10, ["**Khóa luận trả lời bốn câu hỏi**", "1.  Hệ thống tự thích nghi được với thay đổi nào?", "2.  Thay đổi nào thì nó không thấy được?", "3.  Việc gì để máy làm, việc gì cần con người?", "4.  Mỗi bước tự động có cái giá gì?"], 19, gap=16)
small(s, "Khóa luận đánh giá những gì quan sát được trên các chuỗi đã thử, không khuyến nghị bệnh viện nên chạy cách nào.")

# 3 ---------------------------------------------------------------------------------------------------------------
s = new("Nhu cầu tăng dần qua từng năm và dao động mạnh mỗi ngày", f"""
Dữ liệu: Zenodo 14651033, công khai, một bệnh viện, 1.460 ngày. Không phải bệnh viện của đề tài.
Nhìn hình: đường xám là nhu cầu, đường đỏ là trung bình 90 ngày. Đường đỏ đi lên từ từ, đây là lý do có baseline ở slide sau.
Mỗi năm một vai trò để không chọn và chấm trên cùng số liệu.
Nói thẳng trước khi bị hỏi: nhóm đã xem năm 2019 trước khi khóa cấu hình, nên nó không phải tập kiểm tra hoàn toàn mới. Điều giữ được là không sửa cấu hình theo kết quả 2019.
Số cần nhớ: {vn(mean[2016], 0)} túi mỗi ngày năm 2016, {vn(mean[2019], 0)} túi năm 2019.
""")
weekly = pd.DataFrame({"y": demand, "level": level}).resample("W").mean().iloc[1:-1]
c = chart(s, T.LINE, [d.date() for d in weekly.index], [(n, [None if pd.isna(v) else round(v, 1) for v in weekly[k]]) for n, k in (("Nhu cầu tiểu cầu, trung bình tuần", "y"), ("Trung bình 90 ngày gần nhất", "level"))],
          1.2, 3.2, 31.2, 7.6, [(LIGHT, 1.5), (RED, 3)], None, 14, high=140, legend=True, axis=True)
c.category_axis.tick_labels.number_format, c.category_axis.tick_labels.number_format_is_linked = "mm/yyyy", False
for tag, value in (("c:baseTimeUnit", "days"), ("c:majorUnit", "6"), ("c:majorTimeUnit", "months")):
    for old in c.category_axis._element.findall(qn(tag)):
        c.category_axis._element.remove(old)
    etree.SubElement(c.category_axis._element, qn(tag)).set("val", value)
c.value_axis.major_unit, c.value_axis.has_title = 40, True
c.value_axis.axis_title.text_frame.text = "Túi mỗi ngày"
style(c.value_axis.axis_title.text_frame.paragraphs[0].runs[0], 13)
table(s, 1.5, 11.2, [5.6, 6.3, 6.3, 6.3, 6.3], [
    ["Năm", "2016", "2017", "2018", "2019"],
    ["Trung bình mỗi ngày", *[f"{vn(mean[y], 1)} túi" for y in range(2016, 2020)]],
    ["Dùng để làm gì", "Chỉ để train", "Chọn feature và siêu tham số", "Chọn mô hình, nhịp retrain, ngưỡng", "Chạy lại từng đêm, không sửa cấu hình"]], 15, 1.35)
small(s, "Nguồn: Liang và cộng sự, Zenodo 14651033, nhu cầu cấp cứu cộng thường quy, 1.460 ngày, thiếu số ngày 01/03/2019. Nhóm đã xem năm 2019 trước khi khóa cấu hình.", 16.3)

# 4 ---------------------------------------------------------------------------------------------------------------
s = new("Mỗi đêm hệ thống làm năm việc, kiểm tra số liệu luôn đứng trước", """
Đi theo năm ô từ trái sang phải, mỗi ô một câu. Đây là slide phải nói được mà không nhìn.
Nhấn vào thứ tự: kiểm tra trước, rồi mới chấm điểm và động vào mô hình. Làm ngược lại thì số sai đã lọt vào mô hình.
Ví dụ bên dưới là chuyện thật trong dữ liệu: thiếu số ngày 01/03/2019.
Nếu bị hỏi "chưa biết thì lấy gì mà dự báo": lấy tạm số của cùng thứ tuần trước để tính feature, nhưng không dùng nó để train hay chấm điểm.
Nếu bị hỏi "máy tắt giữa chừng": dự báo, điểm và quyết định được ghi một lần trong một giao dịch, nên không có chuyện ghi một nửa. 20:30 có lượt gọi dự phòng.
""")
steps = ["1. Kiểm tra\nsố liệu mới", "2. Chấm dự báo\nhôm trước", "3. Xem mô hình\ncó cần cập nhật", "4. Dự báo\nngày mai", "5. Chỉnh khoảng\nvà lưu lại"]
under = ["Thiếu, âm, bằng 0,\nhoặc lệch quá 5 lần\nthì dừng và hỏi người", "Nhu cầu thật có nằm\ntrong khoảng đã báo\nkhông?", "Đến lịch 90 ngày?\nCó cảnh báo?\nCó bản chạy song song?", "Ba con số: thấp,\ndự kiến, cao", "Theo 56 sai số\ngần nhất"]
for i, (head, below) in enumerate(zip(steps, under)):
    x = 1.5 + 6.25 * i
    box(s, x, 3.8, 5.3, 2.3, head, 16, RED if i == 0 else WHITE, RED, WHITE if i == 0 else INK, True)
    text(s, x, 6.3, 5.3, 2.6, below.split("\n"), 14, GREY, align=A.CENTER, gap=0)
    if i:
        arrow(s, x - 0.95, 4.95, x, 4.95)
text(s, 1.5, 9.7, 30.8, 1, "Ví dụ thật: đêm dự báo cho ngày 02/03/2019", 18, bold=True)
table(s, 1.5, 10.9, [7.7, 7.7, 7.7, 7.7], [
    ["Chuyện gì xảy ra", "Hệ thống làm gì", "Người làm gì", "Sau đó"],
    ["Tệp số liệu không có ngày 01/03", "Dừng, chưa đưa ra dự báo", "Nhập số, hoặc ghi \"chưa biết\"", "Chạy lại. Tạm lấy số thứ Sáu tuần trước để tính feature"]], 15, 1.5, left=4)
text(s, 1.5, 14.5, 30.8, 1.6, "Số lấy tạm **không dùng để train và không dùng để chấm điểm**.", 17)
small(s, "Chạy lúc 20:00 mỗi tối, gọi dự phòng lúc 20:30. Mốc so \"5 lần\" là trung bình 90 ngày gần nhất: trên 5 lần hoặc dưới 1/5 đều phải hỏi.")

# 5 ---------------------------------------------------------------------------------------------------------------
s = new("Dự báo = baseline 90 ngày + phần chênh do mô hình đoán", """
Đây là một đêm thật, lấy từ kho của lần chạy năm 2019. Giải thích bằng ví dụ này dễ hơn nói công thức.
Baseline là trung bình 90 ngày gần nhất, tính lại mỗi đêm. Mô hình chỉ đoán ngày mai cao hay thấp hơn mức đó bao nhiêu.
Vì sao làm vậy: khi nhu cầu tăng dần, baseline tự tăng theo, mô hình cũ không cần train lại vẫn theo kịp.
Kết quả: thực tế dùng 108 túi, lệch 18 túi so với số dự kiến nhưng vẫn nằm trong khoảng.
Nếu bị hỏi vì sao có khoảng: một con số không nói được mức chắc chắn. Mục tiêu là 8 trong 10 ngày nằm trong khoảng.
""")
text(s, 1.5, 3.4, 30.8, 1, "Ví dụ thật: dự báo cho thứ Bảy, 12/10/2019", 18, bold=True)
box(s, 1.5, 4.8, 8.2, 3.2, "77,6 túi\nBaseline: trung bình\n90 ngày gần nhất", 18, WHITE, LINE)
text(s, 9.9, 5.4, 1.6, 2, "+", 36, align=A.CENTER)
box(s, 11.7, 4.8, 8.2, 3.2, "12,3 túi\nMô hình đoán ngày mai\ncao hơn baseline", 18, WHITE, RED)
text(s, 20.1, 5.4, 1.6, 2, "=", 36, align=A.CENTER)
box(s, 21.9, 4.8, 10.4, 3.2, "90 túi\nKhoảng dự báo: 72 đến 108 túi", 18, RED, RED, WHITE, True)
text(s, 1.5, 9.2, 14.6, 6, ["**Mô hình nhìn vào đâu để đoán 12,3?**", "Hôm qua dùng 112 túi, hôm kia 100, trung bình 7 ngày là 76.", "Ngày mai là thứ Bảy, 23 đến 32 độ, không mưa.", "Các số nhu cầu đều được trừ baseline trước khi đưa vào mô hình."], 17, gap=9)
text(s, 17.2, 9.2, 15.1, 6, ["**Kết quả hôm sau**", "Thực tế dùng **108 túi**: lệch 18 túi so với số dự kiến, vẫn nằm trong khoảng.", "**Vì sao không đoán thẳng số túi?**", "Nhu cầu tăng dần thì baseline tự tăng theo mỗi đêm, mô hình chưa train lại vẫn theo kịp."], 17, gap=9)
small(s, "Lấy từ kho vận hành của lần chạy lại năm 2019. Mô hình đang dùng hôm đó là Lasso. Các số đã làm tròn; khoảng trên trang chỉ lấy số nguyên nằm trong hai cận.")

# 6 ---------------------------------------------------------------------------------------------------------------
after1, after2 = "nc-ket-qua/2019/doi/2019-09-20", "nc-ket-qua/2019/doi/2019-12-19"
s = new("Mô hình mới phải chạy thử 28 ngày rồi mới được dùng", f"""
Kể chuyện theo mốc thời gian, đừng đọc bảng.
Có hai loại cập nhật, hay bị nhầm:
1) Retrain theo lịch, mỗi 90 ngày, cùng loại mô hình. Dùng ngay, trừ khi bản mới lệch bản cũ trung bình quá 2,6 túi.
2) Đổi sang loại mô hình khác. Chỉ bắt đầu khi có cảnh báo, và phải thắng hai lần: thắng khi so 28 ngày đã qua, rồi thắng tiếp 28 ngày mới.
Vì sao phải thắng lần hai: lần đầu nó được chọn chính vì hợp với 28 ngày đó, có thể chỉ là may.
Vì sao 7 trong 28: nếu khoảng đúng thì mỗi ngày có 10% khả năng vượt cận trên, trung bình khoảng 3 ngày. 7 ngày là quá nhiều.
Nói thẳng: sau lần thay đầu, mô hình mới không tốt hơn. Trong {so(after1 + '/theo-doi')} ngày sau đó nó kém {NUMBERS[after1 + '/sau'].strip('-').replace('.', ',')}%.
""")
stops = [("22/08", "Cảnh báo: 7 trong\n28 ngày vượt\ncận trên"), ("23/08", "So bảy mô hình\ntrên 28 ngày qua:\nLasso thấp nhất"), ("23/08 – 19/09", "Lasso chạy song song,\nngười dùng vẫn thấy\nbản cũ"), ("20/09", "Lasso vẫn hơn:\nthay hồi quy\nphân vị")]
for i, (day, words) in enumerate(stops):
    x = 1.5 + 7.95 * i
    text(s, x, 3.5, 6.9, 0.9, day, 17, RED, True, A.CENTER)
    box(s, x, 4.5, 6.9, 2.9, words, 16, RED if i == 3 else WHITE, RED, WHITE if i == 3 else INK, i == 3)
    if i:
        arrow(s, x - 1.05, 5.95, x, 5.95)
table(s, 1.5, 8.3, [7.0, 5.0, 5.0], [
    ["Mô hình mới giảm pinball", "Lần 1: Lasso\n20/09/2019", "Lần 2: Ridge\n19/12/2019"],
    ["28 ngày chạy song song", f"{so(after1 + '/shadow')}%", f"{so(after2 + '/shadow')}%"],
    ["Sau khi thay", f"{so(after1 + '/sau')}%\n({so(after1 + '/theo-doi')} ngày)", f"{so(after2 + '/sau')}%\n(mới {so(after2 + '/theo-doi')} ngày)"]], 15, 1.6, hot=(2,))
text(s, 19.6, 8.2, 12.8, 7.5, ["**Thắng lúc chạy thử chưa chắc tốt hơn về sau.** Sau lần thay đầu, mô hình mới còn kém hơn một chút.", f"**Vậy chạy song song để làm gì?** Để chặn bản hỏng. Khi cố ý đưa vào các bản làm sai, không chạy song song thì {so('nc/song-song/0/lot', 0)}% lọt qua, chạy 28 ngày thì còn {so('nc/song-song/28/lot', 0)}%."], 16, gap=10)
text(s, 1.5, 14.6, 30.8, 2, "**Retrain theo lịch là việc khác:** mỗi 90 ngày, cùng loại mô hình, trên toàn bộ dữ liệu. Nếu dự báo lệch bản cũ trung bình quá 2,6 túi thì giữ bản cũ.", 16)
small(s, "Pinball: điểm phạt khi dự báo lệch, tính bằng túi, càng thấp càng tốt. Số âm nghĩa là mô hình mới kém hơn. Năm 2018 chưa có lần thay nào.")

# 7 ---------------------------------------------------------------------------------------------------------------
s = new("AWS: trang web chạy cả ngày, dự báo chỉ bật vài phút mỗi đêm", """
Hai phần: một máy EC2 nhỏ chạy trang web cả ngày; việc ban đêm chạy riêng trên Fargate rồi tắt. Tách ra để lúc train không làm chậm trang web.
Đi theo ba số: (3) lịch gọi lúc 20:00, (5) ghi kết quả vào PostgreSQL, (8) khi code mới qua kiểm tra thì GitHub Actions đưa bản mới lên.
Phần hạ tầng do bạn cùng nhóm phụ trách, câu hỏi sâu thì để bạn trả lời.
Nếu bị hỏi bản AWS thiếu gì: chưa có tổng 7 và 30 ngày, chưa có trang nhập số liệu, chỉ có một máy và chưa thử tải.
""", 25)
picture(s, "aws.png", 1.5, 3.3, 22.2)
text(s, 24.5, 3.5, 7.9, 12, ["**20:00 mỗi tối (3)**", "Lịch gọi việc dự báo, 20:30 gọi dự phòng.", "**Kết quả (5)**", "Ghi vào PostgreSQL. Trang web chỉ đọc, không sửa được lịch sử.", "**Code mới (8)**", "Chỉ lên AWS sau khi mọi kiểm tra đều đạt.", "**Có chuyện thì báo (7)**", "Gửi email nếu đêm lỗi hoặc quá 26 giờ chưa có đêm nào xong."], 15, gap=6)
small(s, "AWS chưa có: tổng 7 và 30 ngày, trang nhập số liệu (hai phần này chạy ở máy nhóm), máy dự phòng. Chưa thử tải.", 16.4)

# 8 ---------------------------------------------------------------------------------------------------------------
s = new("Demo: một đêm nhìn từ ba phía", """
Chuyển sang trình duyệt. Các bước nằm trong report/kich-ban-demo.md, khoảng 3 phút.
Nếu mạng hoặc máy hỏng thì ở lại slide này và kể bằng hai hình: trang web cho người dùng, Grafana cho người giám sát.
Trên Grafana chỉ vào hình giữa: đường tím chạm vạch 7 vào cuối tháng 8, đó chính là cảnh báo ở slide trước.
""")
picture(s, "web-du-bao.png", 1.5, 3.5, 14.6)
crop = s.shapes.add_picture(str(FIGURES / "grafana-chat-luong.png"), Cm(17.4), Cm(3.5), width=Cm(14.9))
crop.crop_top, crop.crop_bottom = 0.367, 0.325
crop.height = Cm(14.9 * 1688 * (1 - 0.367 - 0.325) / 1468)
crop.line.color.rgb = LINE
text(s, 1.5, 12.8, 14.6, 3.5, ["**Người dùng bệnh viện** thấy số túi dự kiến, khoảng thấp đến cao và 28 ngày gần nhất báo có đúng không."], 17)
text(s, 17.4, 9.6, 14.9, 7, ["**Người giám sát** thấy số ngày vượt khoảng. Cuối tháng 8, đường tím chạm vạch 7 nên hệ thống so bảy mô hình.", "**Người bảo trì** mở MLflow để xem từng phiên bản: học từ dữ liệu nào, vì sao được tạo."], 17, gap=10)
small(s, "Ảnh chụp hệ thống, phát lại dữ liệu công khai năm 2019.")

# 9 ---------------------------------------------------------------------------------------------------------------
s = new("Trên tiểu cầu, thêm bước tự động chưa làm dự báo sát hơn", """
Cách đo: cùng dữ liệu, cùng mô hình đầu tiên, mỗi dòng thêm đúng một bước. Nhờ vậy biết từng bước góp được gì.
Nhìn hai cột pinball: năm cách chỉ chênh nhau vài phần trăm túi. Bảng bên phải: hầu hết khoảng tin cậy đều chứa 0.
Nói "chưa đủ bằng chứng", không nói "vô ích". Hai câu này khác nhau.
Nếu bị hỏi S2 năm 2018 có khoảng không chứa 0: đúng, chỉnh khoảng làm pinball kém đi một chút năm đó, nhưng sau khi hiệu chỉnh cho nhiều phép so thì không còn rõ, và năm 2019 thì ngược chiều.
Nếu bị hỏi sao AWS vẫn chạy C: vì đề tài cần cho thấy trọn một quy trình MLOps, không phải vì C dự báo tốt nhất.
""")
rows = [["Cách vận hành", "Pinball\n2018", "Pinball\n2019"]]
for way, name in (("A", "A. Train một lần, người kiểm tra mỗi tuần"), ("S1", "S1. Thêm kiểm tra số liệu mỗi tối"), ("S2", "S2. Thêm chỉnh khoảng mỗi đêm"), ("B", "B. Thêm retrain mỗi 90 ngày"), ("C", "C. Thêm so và thay mô hình (đang chạy trên AWS)")):
    rows.append([name, so(f"vh2018-chot/{way}/pinball"), so(f"vh2019/{way}/pinball")])
table(s, 1.5, 3.7, [9.6, 2.6, 2.6], rows, 15, 1.45, hot=(5,))
table(s, 17.0, 3.7, [5.3, 5.0, 5.0], [
    ["Pinball giảm nhờ", "2018 (túi)", "2019 (túi)"],
    ["Kiểm tra số liệu", "trùng dự báo", "trùng dự báo"],
    ["Chỉnh khoảng", "−0,026\n(−0,046 đến −0,002)", "0,035\n(−0,039 đến 0,177)"],
    ["Retrain theo lịch", "0,013\n(−0,006 đến 0,028)", "−0,018\n(−0,042 đến 0,008)"],
    ["Thay mô hình", "trùng dự báo", "−0,011\n(−0,077 đến 0,046)"],
    ["Cả quy trình, C so với A", "−0,013\n(−0,040 đến 0,014)", "0,005\n(−0,062 đến 0,132)"]], 14, 1.45, hot=(5,))
text(s, 1.5, 13.1, 30.8, 3, ["Nhu cầu khoảng 77 túi mỗi ngày, còn năm cách chỉ chênh nhau vài phần trăm túi. Hai năm lại ngược chiều nhau.", "Phép thử này dùng số liệu đúng, nên bước kiểm tra chưa có lỗi nào để chặn."], 17, gap=8)
small(s, "Pinball: điểm phạt khi dự báo lệch, càng thấp càng tốt. Trong ngoặc: khoảng tin cậy 95%. Số dương nghĩa là bước thêm vào có ích. Sau hiệu chỉnh Holm cho sáu phép so mỗi năm, p nhỏ nhất là 0,154 nên không phép nào rõ rệt.", 16.5)

# 10 --------------------------------------------------------------------------------------------------------------
s = new("Vì sao retrain chưa giúp thêm? Baseline đã làm thay phần đó", """
Nếu chỉ thấy "retrain không giúp" thì có hai cách hiểu: retrain vô ích, hoặc có thứ khác đã làm hộ. Phép thử này tách hai cách hiểu đó ra.
Làm thế nào: chạy bảy mô hình hai lần, một lần bỏ baseline, một lần có baseline, rồi đo lợi ích của retrain ở mỗi bên.
Kết quả: bỏ baseline thì retrain giúp rõ. Có baseline thì hết.
Giới hạn: baseline chỉ theo được mức chung. Nếu nhịp theo thứ thay đổi thì nó không sửa được, lúc đó vẫn cần retrain. Hồng cầu là ví dụ, chỉ nêu bằng lời vì bệnh viện chưa cho công bố số.
""")
chart(s, T.COLUMN_CLUSTERED, ["Bỏ baseline", "Có baseline (đang dùng)"], [("Pinball giảm nhờ retrain", [float(NUMBERS["nam/4/thang/estimate"]), float(NUMBERS["nam/4/nen/estimate"])])],
      1.3, 3.5, 13.2, 9.6, [BLUE], "Pinball giảm nhờ retrain mỗi 90 ngày (túi)", 15, [[so("nam/4/thang/estimate", 3), so("nam/4/nen/estimate", 3)]], low=-0.02, high=0.08, gap=80)
table(s, 15.4, 4.0, [5.4, 2.9, 5.4, 3.2], [
    ["Retrain giúp bao nhiêu?", "Túi", "Khoảng tin cậy 95%", "p (Holm)"],
    *[[name, so(f"nam/4/{k}/estimate", 3), f"{so(f'nam/4/{k}/low', 3)} đến {so(f'nam/4/{k}/high', 4 if k == 'nen' else 3)}", so(f"nam/4/{k}/holm", 3)] for name, k in (("Bỏ baseline", "thang"), ("Có baseline", "nen"), ("Chênh lệch", "hieu"))]], 15, 1.4, hot=(3,))
text(s, 15.4, 10.3, 16.9, 4, ["**Bỏ baseline:** retrain giúp rõ rệt.", "**Có baseline:** chưa thấy giúp thêm, vì mỗi đêm baseline đã tự theo nhu cầu rồi."], 17, gap=8)
text(s, 1.5, 13.6, 30.8, 2.6, "**Baseline không sửa được mọi thứ.** Trên hồng cầu của bệnh viện, sai số còn nằm ở thứ trong tuần. Có baseline rồi, retrain vẫn giúp rõ. Hai chuỗi đến từ hai bệnh viện nên chưa thể nói là do loại máu.", 17)
small(s, "Trung bình bảy mô hình, 729 ngày của 2018–2019. \"Rõ rệt\": khoảng tin cậy không chứa 0 và p sau hiệu chỉnh dưới 0,05. Số liệu hồng cầu chưa được phép công bố.")

# 11 --------------------------------------------------------------------------------------------------------------
s = new("Chỉnh khoảng mỗi đêm: báo đúng hơn, đổi lại khoảng rộng hơn", """
Mục tiêu: trong 10 ngày có 8 ngày nhu cầu nằm trong khoảng.
Năm 2019 không chỉnh thì chỉ được khoảng 7 trong 10. Có chỉnh thì gần đúng 8.
Cái giá: khoảng rộng thêm gần 9 túi. Số dự kiến ở giữa không đổi.
Cách chỉnh: nhìn 56 ngày gần nhất, thực tế hay vượt ra ngoài thì nới, nằm gọn bên trong thì thu lại.
Điểm yếu: cả năm đúng 80% không có nghĩa tháng nào cũng đúng. Tháng 2 có Tết và tháng 12 tăng nhanh thì vẫn hụt.
""", 25)
chart(s, T.COLUMN_CLUSTERED, ["2018", "2019"], [(name, [float(NUMBERS[f"{y}/{way}/phu"]) for y in ("vh2018-chot", "vh2019")]) for name, way in (("Không chỉnh (S1)", "S1"), ("Có chỉnh mỗi đêm (S2)", "S2"))],
      1.3, 3.5, 14.2, 10.2, [LIGHT, RED], "Số ngày nằm trong khoảng (%), mục tiêu 80%", 15, [[so(f"{y}/{way}/phu") for y in ("vh2018-chot", "vh2019")] for way in ("S1", "S2")], high=95, gap=70, legend=True)
table(s, 16.6, 4.0, [7.1, 4.3, 4.3], [
    ["Năm 2019", "Không chỉnh", "Có chỉnh"],
    ["Nằm trong khoảng", f"{so('vh2019/S1/phu')}%", f"{so('vh2019/S2/phu')}%"],
    ["Số ngày vượt cận trên", so("vh2019/S1/tren"), so("vh2019/S2/tren")],
    ["Khoảng rộng trung bình", f"{so('vh2019/S1/rong')} túi", f"{so('vh2019/S2/rong')} túi"],
    ["Sai số của số dự kiến", f"{so('vh2019/S1/mae')} túi", f"{so('vh2019/S2/mae')} túi"]], 15, 1.35)
text(s, 16.6, 11.4, 15.7, 3, "**Cái giá:** khoảng rộng thêm gần 9 túi. Số dự kiến ở giữa không đổi nên sai số giữ nguyên.", 17)
text(s, 1.5, 14.3, 30.8, 2, f"**Đúng cả năm chưa chắc đúng từng tháng.** Quy trình đầy đủ (C) chỉ đạt {so('vh2019/C/thang2/phu', 0)}% trong tháng 2/2019 (Tết) và {so('vh2019/C/thang12/phu', 0)}% trong tháng 12 khi nhu cầu tăng nhanh. Không chỉnh thì còn {so('vh2019/A/thang2/phu', 0)}% và {so('vh2019/A/thang12/phu', 0)}%.", 17)
small(s, "365 ngày của 2018 và 364 ngày có số thật của 2019. Sai số: trung bình trị tuyệt đối (MAE).")

# 12 --------------------------------------------------------------------------------------------------------------
kinds = ["Thiếu một ngày", "Trùng một ngày", "Số âm", "Số 0 thay ô trống", "Gõ thừa một số 0"]
bad = {("A", 2018): [46, 34, 46, 46, 132], ("S1", 2018): [0, 0, 0, 0, 90], ("A", 2019): [48, 36, 48, 48, 48], ("S1", 2019): [0] * 5}
for (way, year), values in bad.items():
    store = {2018: "vh2018-chot-loi", 2019: "vh2019-loi"}[year]
    assert sum(values) == int(NUMBERS[f"{store}/{way}{'/weekly' if way == 'A' else ''}/sai"])
s = new("Kiểm tra số liệu mỗi tối là bước có tác dụng trực tiếp nhất", """
Cách thử: lấy bản sao số liệu, cố ý đưa vào năm loại lỗi, mỗi loại 12 lần một năm, rồi đếm bao nhiêu dự báo bị khác đi.
Bốn loại lỗi bị chặn hết ở cả hai năm.
Phần đáng nói là lỗi lọt: năm 2018 có ngày dùng 4 túi, gõ thành 40. Số 40 trông bình thường nên máy không hỏi. Nó nằm trong baseline 90 ngày nên làm lệch 90 dự báo.
Câu nên nhớ: máy biết con số lạ, chứ không biết một con số bình thường là sai.
Điều kiện: phải có người trả lời ngay trong tối. Chờ đến thứ Hai thì thiếu 226 dự báo năm 2018 và 240 năm 2019.
Lịch kiểm tra mỗi thứ Hai ở cách A là giả định của nhóm, không phải quan sát tại bệnh viện.
""")
chart(s, T.BAR_CLUSTERED, kinds, [("Người kiểm tra mỗi thứ Hai (A)", [a + b for a, b in zip(bad["A", 2018], bad["A", 2019])]), ("Hệ thống kiểm tra mỗi tối (S1)", [a + b for a, b in zip(bad["S1", 2018], bad["S1", 2019])])],
      1.3, 3.4, 16.4, 10.4, [LIGHT, RED], "Số dự báo bị lệch, cộng hai năm", 14, [[str(a + b) for a, b in zip(bad[w, 2018], bad[w, 2019])] for w in ("A", "S1")], high=205, gap=45, legend=True)
table(s, 18.6, 3.9, [6.5, 3.6, 3.6], [
    ["Dự báo bị lệch", "2018", "2019"],
    ["Người, mỗi thứ Hai", so("vh2018-chot-loi/A/weekly/sai"), so("vh2019-loi/A/weekly/sai")],
    ["Người, sáng hôm sau", so("vh2018-chot-loi/A/daily/sai"), so("vh2019-loi/A/daily/sai")],
    ["Máy hỏi ngay trong tối", so("vh2018-chot-loi/S1/sai"), so("vh2019-loi/S1/sai")]], 16, 1.15, hot=(3,))
text(s, 18.6, 9.0, 13.7, 5, ["**Lỗi lọt qua:** ngày dùng 4 túi bị gõ thành 40. Số 40 trông bình thường nên máy không hỏi, và làm lệch cả 90 dự báo.", "**Phép thử riêng với 48 lỗi:** bỏ sót 13. Số bị ghi cao hơn 30% thì lần nào cũng lọt."], 17, gap=10)
text(s, 1.5, 14.3, 30.8, 2, "**Chỉ có ích khi có người trả lời trong tối.** Nếu để đến thứ Hai mới sửa thì thiếu 226 dự báo năm 2018 và 240 dự báo năm 2019.", 17)
small(s, "60 lần thử mỗi năm, mỗi lần một lỗi vào ngày 15. Lệch: khác lượt chạy không có lỗi. Lỗi do nhóm tạo ra, chưa biết lỗi thật xảy ra thường xuyên đến đâu.")

# 13 --------------------------------------------------------------------------------------------------------------
s = new("Khi quy luật đổi hẳn: hơn lịch thủ công, ngang người chọn lại mỗi quý", f"""
Vì sao có xe buýt ở đây: tiểu cầu khá ổn định nên không thử được lúc quy luật đổi mạnh. Lượt đi xe buýt Chicago thì có, năm 2020 dịch làm đổi hẳn. Chỉ thử cơ chế, không nói gì về máu.
Nhìn hình: hai năm đầu, đỏ, xanh và xám gần như bằng nhau. Khác biệt chỉ có từ 2020. Chính năm 2020 thì C cũng kém đi, thua cả cột vàng, vì chuyện chưa từng có thì dữ liệu cũ không dạy được.
Nói thẳng phần yếu: ba lịch thủ công là đối chứng yếu. Lấy trung bình cùng thứ của bốn tuần trước cũng đã hơn chúng.
So với người chọn lại mô hình mỗi quý và để máy chỉnh khoảng thì C chỉ ngang. Nên lợi ích là máy làm đều đặn, không cần ai nhớ, chứ không phải máy giỏi hơn người.
Nếu bị hỏi C thay mấy lần: xe buýt {so('qd/xe-buyt/doi')} lần, tàu {so('qd/tau/doi')} lần.
Trên nhu cầu điện thì các cách như nhau.
""", 25)
ways = [("Lịch thủ công tốt nhất", "m-phan-ung", LIGHT), ("Trung bình cùng thứ 4 tuần", "bon-tuan", C(0xD9, 0xB3, 0x6B)), ("Người chọn lại mỗi quý*", "quy-chinh", BLUE), ("Hệ thống (C)", "C", RED)]
years = [str(y) for y in range(2018, 2023)]
c = chart(s, T.COLUMN_CLUSTERED, years, [(name, [float(NUMBERS[f"qd/xe-buyt/{k}/{y}/pinball"]) for y in years]) for name, k, _ in ways],
      1.3, 3.3, 17.6, 10.6, [color for *_, color in ways], "Xe buýt Chicago: pinball theo năm (càng thấp càng tốt)", 13, None, high=5, gap=60, legend=True, axis=True)
c.value_axis.major_unit, c.value_axis.tick_labels.number_format, c.value_axis.tick_labels.number_format_is_linked = 1, "0", False
table(s, 19.3, 3.7, [4.5, 4.35, 4.35], [
    ["C giảm pinball so với", "Xe buýt", "Tàu"],
    ["Lịch thủ công tốt nhất", gain("qd/xe-buyt/C-m-phan-ung"), gain("qd/tau/C-m-phan-ung")],
    ["Trung bình cùng thứ 4 tuần", gain("qd/xe-buyt/C-bon-tuan"), gain("qd/tau/C-bon-tuan")],
    ["Người chọn lại mỗi quý*", gain("qd/xe-buyt/C-quy-chinh"), gain("qd/tau/C-quy-chinh")]], 13, 1.7, hot=(3,))
text(s, 19.5, 11.0, 13.0, 3.5, ["**Hai năm đầu,** hệ thống và hai cách có người chọn lại gần như bằng nhau.", "**Năm 2020,** hệ thống cũng kém đi, thua cả cách lấy trung bình cùng thứ 4 tuần."], 16, gap=8)
text(s, 1.5, 14.3, 30.8, 2, "**Lợi ích là mô hình được xem lại đều đặn mà không cần ai nhớ,** không phải máy giỏi hơn người.", 17)
small(s, "* Khoảng vẫn được máy chỉnh mỗi đêm. Đơn vị: % nhu cầu trung bình 2013–2016. Trong ngoặc: khoảng tin cậy 95%, khối 28 ngày; dòng \"cùng thứ\" chứa 0 khi dùng khối 90 ngày. Lịch thủ công tốt nhất: chọn lại mỗi năm, retrain thêm khi sai số tháng vượt 1,5 lần; phép so này đặt trước, p < 0,001. Hai dòng sau thêm về sau.", 16.3)

# 14 --------------------------------------------------------------------------------------------------------------
s = new("Mỗi loại thay đổi có một cách xử lý, và không phải cái nào máy cũng thấy", """
Đây là slide trả lời bốn câu hỏi ở đầu bài. Đi từng dòng, mỗi dòng một câu, không cần đọc hết.
Bốn dòng trên: máy xử lý được, từ rẻ đến đắt. Ba dòng dưới: cần người.
Câu chốt: hệ thống thấy dữ liệu và sai số của mình, nhưng không thấy lý do.
Nếu bị hỏi "sao không tự động hết": lịch mổ tuần tới, khoa mới mở, thiếu máu hay hủy máu bên nào nặng hơn đều không nằm trong dữ liệu.
""", 25)
table(s, 1.5, 3.6, [7.6, 7.8, 3.2, 12.2], [
    ["Thay đổi gì?", "Ai xử lý, bằng cách nào", "Sau bao lâu", "Cái giá, giới hạn"],
    ["Dao động hằng ngày, sai số lớn lên", "Máy: chỉnh khoảng", "Mỗi đêm", "Khoảng rộng hơn"],
    ["Nhu cầu chung tăng giảm từ từ", "Máy: baseline 90 ngày", "Mỗi đêm", "Nhu cầu sụt mạnh thì theo chậm"],
    ["Quy luật đổi", "Máy: retrain theo lịch", "Đến 90 ngày", "Phải chờ tới lịch"],
    ["Mô hình đang dùng không còn hợp", "Máy: so bảy mô hình, chạy song song, thay", "Hơn 28 ngày", "Thắng lúc thử chưa chắc tốt về sau, phải bảo trì bảy mô hình"],
    ["Số liệu thiếu hoặc lạ", "Máy dừng, người trả lời", "Trong tối", "Không ai trả lời thì không có dự báo"],
    ["Số sai nhưng trông bình thường", "Người rà soát định kỳ", "Tùy người", "Máy không thấy được"],
    ["Tết, dịch bệnh, lịch mổ, khoa mới", "Người báo trước hoặc quyết định", "Tùy người", "Lý do không nằm trong dữ liệu"]], 15, 1.45, hot=(5, 6, 7), left=4)
text(s, 1.5, 15.7, 30.8, 1.2, "Hệ thống thấy dữ liệu và sai số của mình, **nhưng không thấy lý do.**", 18)

# 15 --------------------------------------------------------------------------------------------------------------
s = new("Thử nghiệm thêm: tự động hơn nữa chưa chắc tốt hơn", """
Nói ngay từ đầu: đây là thử nghiệm, không nằm trong hệ thống chính và không chạy trên AWS.
Câu hỏi: nếu cho máy tự quyết nhiều hơn thì có tốt hơn không?
Tiểu cầu: không. Trong 14 phép so không bước nào làm pinball giảm rõ.
Xe buýt: nhìn bảng. Học từ toàn bộ lịch sử thì thay mô hình giúp nhiều. Chỉ học từ 365 ngày gần nhất thì phần giúp đó gần như hết. Nghĩa là học từ dữ liệu gần đây cũng đã thích nghi được phần lớn.
Giới hạn: so sánh 365 ngày được nghĩ ra sau khi thấy kết quả nên chỉ để tham khảo, và chưa thử trên hệ thống chính.
Nếu không tự tin phần này thì nói ba câu rồi qua slide kết luận.
""")
text(s, 1.5, 3.4, 30.8, 2, "Nhóm xây một bản riêng, tự cập nhật ngay khi sai số có dấu hiệu lạ thay vì chờ đến lịch. Bản này **không phải hệ thống chính và không chạy trên AWS.**", 17)
table(s, 1.5, 5.9, [7.6, 3.4, 3.4, 5.0], [
    ["Xe buýt 2020–2022, pinball", "Chỉ retrain\ntheo lịch", "Có thay\nmô hình", "Giảm\n(khoảng tin cậy 95%)"],
    *[[name, so(f"muc/nho/bus/2020-2022/B-{k}"), so(f"muc/nho/bus/2020-2022/C-{k}"), gain(f"muc/nho/bus/2020-2022/C-{k}-B-{k}")] for name, k in (("Học từ toàn bộ lịch sử", "tat-ca"), ("Chỉ học 365 ngày gần nhất", "365"))]], 15, 1.75)
text(s, 21.8, 5.8, 10.6, 6, ["**Học từ dữ liệu gần đây thì việc thay mô hình gần như không giúp thêm.**", "Nhưng quên bớt không phải lúc nào cũng tốt: trên tiểu cầu, chỉ học 365 ngày làm pinball tăng " + f"từ {so('muc/nho/tc/ca/tat-ca')} lên {so('muc/nho/tc/ca/365')}."], 16, gap=9)
text(s, 1.5, 12.0, 14.6, 4, ["**Trên tiểu cầu**", f"Trong 14 phép so, không bước nào làm pinball giảm rõ rệt. Tổng 30 ngày còn kém S1 {so('muc/tc/30/C-S1/phan-tram')}%."], 17)
text(s, 17.2, 12.0, 15.1, 4, ["**Hay làm thừa**", f"Chạy trên {so('muc/nham/nam')} năm giả lập không có gì thay đổi, nó vẫn thay ít nhất một mô hình trong {so('muc/nham/nam-thay')} năm."], 17)
text(s, 1.5, 15.2, 30.8, 1.2, "**Vì vậy nhóm giữ hệ thống chính đơn giản hơn.** Nên học từ bao nhiêu dữ liệu là hướng làm tiếp.", 17)
small(s, "Đơn vị: % nhu cầu trung bình 2013–2016. So sánh 365 ngày được nghĩ ra sau khi đã thấy kết quả nên chỉ mang tính tham khảo, và chưa thử trên hệ thống chính.")

# 16 --------------------------------------------------------------------------------------------------------------
s = new("Kết luận", """
Ba câu bên trái là ba điều muốn hội đồng nhớ. Nói chậm.
Phần giới hạn: tự nêu trước thì tốt hơn là để bị hỏi.
Kết thúc bằng lời cảm ơn, rồi giữ nguyên slide này trong lúc hỏi đáp.
Khi được hỏi năm câu hỏi của thầy cô, mở nam-cau-hoi.pptx.
""", 32)
text(s, 1.5, 3.6, 17.2, 12.5, [
    "**1. Tự động nhiều hơn không có nghĩa là dự báo tốt hơn.**", "Khi nhu cầu khá ổn định, bước có tác dụng rõ nhất là kiểm tra số liệu. Baseline cập nhật mỗi đêm đã làm thay phần lớn việc retrain.",
    "**2. Khi quy luật đổi, điều quan trọng là mô hình được xem lại đều đặn.**", "Hệ thống lo được việc đó mà không cần ai nhớ, nhưng chưa hơn một người chọn lại mỗi quý.",
    "**3. Giới hạn lớn nhất là thông tin.**", "Máy thấy con số lạ, không biết vì sao. Nó hỗ trợ con người chứ không thay thế."], 18, gap=10)
b = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Cm(20.0), Cm(3.6), Cm(12.3), Cm(12.4))
b.fill.solid()
b.fill.fore_color.rgb, b.shadow.inherit = PALE, False
b.line.fill.background()
text(s, 20.9, 4.2, 10.6, 11.4, ["**Giới hạn**", "Một chuỗi tiểu cầu của một bệnh viện, không có thông tin lâm sàng.", "Năm 2019 đã được xem trước khi khóa cấu hình.", "Lỗi số liệu do nhóm tạo ra. Chưa đo được thiếu máu hay hủy máu.", "**Làm tiếp**", "Chạy song song với quy trình thật của bệnh viện.", "Thêm lịch mổ, số ca nhập viện.", "Đưa dự báo 7 và 30 ngày lên AWS."], 16, gap=8)

deck.core_properties.title, deck.core_properties.author = "Bloodcast: slide bảo vệ", ""
deck.save(ROOT / "report/bao-ve.pptx")
print(len(deck.slides), "slides")
