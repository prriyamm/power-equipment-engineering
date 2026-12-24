import json

import pytest
from pypdfium2 import PdfDocument

from app.main import Case, EXAMPLES, MainWindow, QFileDialog, MODULE_INFO, QThreadPool


@pytest.fixture
def studio(qtbot, request):
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    yield w
    QThreadPool.globalInstance().waitForDone()
    if request.session.testsfailed:
        out = EXAMPLES.parent / "build"
        out.mkdir(exist_ok=True)
        w.grab().save(str(out / f"{request.node.name}.png"))


def open_feeder(w, qtbot, tmp_path):
    path = tmp_path / "original.json"
    case = Case.load(EXAMPLES / "feeder-480v-400a.json")
    case.save(path)
    w.show_case(Case.load(path), path)
    qtbot.waitUntil(lambda: w.page().last is not None, timeout=15000)
    return path


def test_switch_preserves_file(studio, qtbot, tmp_path, monkeypatch):
    path = open_feeder(studio, qtbot, tmp_path)
    original = path.read_bytes()
    studio.nav.setCurrentRow(list(MODULE_INFO).index("bus") + 1)
    other = tmp_path / "bus.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(other), ""))
    studio.save_case()
    assert path.read_bytes() == original
    assert Case.load(other).module == "bus"
    studio.nav.setCurrentRow(list(MODULE_INFO).index("feeder") + 1)
    assert studio.title_edit.text() == Case.load(path).title
    assert studio.current_file is None
    studio.nav.setCurrentRow(0)
    assert studio.page() is None and studio.current_file is None


def test_reset_and_late_result(studio, qtbot, tmp_path):
    open_feeder(studio, qtbot, tmp_path)
    page = studio.page()
    previous = page.last
    assert "PASS" in page.banner.text()
    page.form.widgets["continuous_a"].setText("401")
    assert page.last is None
    page.run()
    job = page.job
    studio.new_case()
    page._done(job, *previous)
    assert page.last is None and "PASS" not in page.banner.text()
    assert not page.report.toPlainText()


def test_report_and_stamp(studio, qtbot, tmp_path, monkeypatch):
    path = open_feeder(studio, qtbot, tmp_path)
    c = Case.load(path)
    c.engine["data"] = "old-data"
    studio.show_case(c, path)
    qtbot.waitUntil(lambda: studio.page().last is not None, timeout=15000)
    assert "old-data" in studio.page().report.toPlainText()
    for suffix in ("html", "pdf"):
        out = tmp_path / f"report.{suffix}"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
        studio.export_report()
        if suffix == "html":
            text = out.read_text(encoding="utf-8")
        else:
            # Qt can draw glyphs as paths. Inspect document identity and rendered ink on every platform.
            with PdfDocument(out) as pdf:
                text = pdf.get_metadata_dict()["Title"]
                assert len(pdf) > 0
                page = pdf[0]
                bitmap = page.render(scale=1)
                pixels = bytes(bitmap.buffer)
                assert sum(value < 200 for value in pixels) > 1000
                content = page.get_textpage().get_text_range()
                if content.strip():
                    assert studio.page().last[0].input_hash() in content
                    assert "old-data" in content
        assert studio.page().last[0].input_hash() in text
        assert "old-data" in text
    studio.save_case()
    assert Case.load(path).input_hash() == studio.page().last[0].input_hash()


def test_designer(studio, qtbot, tmp_path, monkeypatch):
    d = studio.designer
    d.form.set_values(dict(pareto=True, sizes=["500"], current_a=1000, fault_ka=10, fault_clearing_s=.1))
    d.run_btn.click()
    qtbot.waitUntil(lambda: d.result is not None, timeout=30000)
    assert d.svg.renderer().isValid()
    out = tmp_path / "comparison.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    d.export_btn.click()
    assert json.loads(out.read_text())["options"][0]["bom"]["cable_m"] > 0
    d.open_btn.click()
    qtbot.waitUntil(lambda: studio.page().last is not None, timeout=15000)
    assert studio.page().last[0].inputs["fault_ka"] == 10
