"""Browser tests: the real UI in Chrome against a real server on port 8795.

The server runs in the test project `lca-wrench-test` with its own registry file.
Skip with LCA_WRENCH_SKIP_BROWSER=1 (check.sh --no-browser).
Uses the installed Google Chrome (no separate browser download); other browsers and the files kept when a test
fails: see browser_support.py.
"""

import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

import browser_support  # noqa: E402
from conftest import TEST_PROJECT  # noqa: E402

pytestmark = pytest.mark.skipif(os.environ.get("LCA_WRENCH_SKIP_BROWSER") == "1", reason="browser tests skipped (LCA_WRENCH_SKIP_BROWSER=1)")

PORT = 8795
WINDOWS = sys.platform == "win32"
URL = f"http://127.0.0.1:{PORT}"
ROOT = Path(__file__).resolve().parent.parent


def num(text: str) -> float:
    """Parse a number as the UI formats it (Swiss thousands separators, minus signs)."""
    t = text.replace("’", "").replace("'", "").replace("−", "-").replace(" ", "").replace(" ", "")
    return float(re.search(r"-?[\d.]+(?:e[+-]?\d+)?", t, re.I).group(0))


@pytest.fixture(scope="module")
def server():
    import socket

    with socket.socket() as sock:  # a server left over from an earlier run would answer in place of this one
        if sock.connect_ex(("127.0.0.1", PORT)) == 0:
            raise RuntimeError(f"Port {PORT} is in use (an LCA Wrench test server left over?): stop it first")
    env = {**os.environ, "LCA_WRENCH_PROJECT": TEST_PROJECT, "PYTHONWARNINGS": "ignore"}
    # own process group (POSIX: session), so the server and its Monte-Carlo workers stop together
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "lca_wrench.api:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **group,
    )
    import urllib.request

    for _ in range(120):
        try:
            urllib.request.urlopen(f"{URL}/api/state", timeout=2).read()
            break
        except Exception:
            if proc.poll() is not None:
                raise RuntimeError(f"Server ist abgestürzt: {proc.stderr.read().decode()}")
            time.sleep(0.5)
    else:
        _stop(proc)
        raise RuntimeError("Server startet nicht")
    yield URL
    _stop(proc)


def _stop(proc: subprocess.Popen) -> None:
    """End the server and any Monte-Carlo workers it started. Windows has no process groups to signal (no os.killpg)
    and proc.kill() would end only the venv's python.exe, not the interpreter it starts: taskkill ends the whole tree.
    Left running, the server keeps the test project's files open and the next run fails on them."""
    if WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGTERM)
    proc.wait(timeout=15)


@pytest.fixture(scope="module")
def page(server, request):
    failed_before = request.session.testsfailed
    with sync_playwright() as p:
        browser = browser_support.launch(p)
        ctx = browser_support.new_context(browser, "test_browser", viewport={"width": 1440, "height": 900})
        # the tests read the German texts; English is the default (test_11)
        browser_support.preset_storage(ctx, server, {"wb-lang": "de"})
        pg = ctx.new_page()
        # the app is local: every request the page makes must go to its own server (checked in the last test)
        external = []
        pg.on("request", lambda r: None if r.url.startswith((server, "data:", "blob:")) else external.append(r.url))
        pg.external = external
        pg.set_default_timeout(60_000)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.errors = errors
        # questions use the app's own dialog; a native one (confirm, alert) would be a regression
        native = []
        pg.on("dialog", lambda d: (native.append(d.message), d.dismiss()))
        pg.goto(server)
        yield pg
        browser_support.finish(ctx, request.session.testsfailed > failed_before)
        browser.close()
    assert not errors, f"JavaScript-Fehler im Browser: {errors}"
    assert not native, f"Browser-Dialog statt eigenem Dialog: {native}"


def test_01_start_and_tour(page):
    # the first-run tour opens by itself; walk through all 17 steps, with methods, the map, uncertainty, single
    # scores, the climate over time and comparing among them
    tour = page.locator("#tourCard")
    expect(tour).to_contain_text("1 / 17")
    expect(tour).to_contain_text("in 17 kurzen Schritten")
    titles = [tour.locator("h3").inner_text()]
    pointed = {"Wirkungsmethoden dazuholen", "Unsicherheit und Sensitivität", "Alle Kategorien und Einzelwert", "Vergleichen"}
    for n in range(2, 18):
        page.click("[data-tour=next]")
        expect(tour).to_contain_text(f"{n} / 17", timeout=30_000)  # a step can wait for the app (slow PCs)
        titles.append(tour.locator("h3").inner_text())
        if titles[-1] in pointed:  # these point at something on the screen (undo has nothing to point at yet)
            expect(page.locator("#tourSpot")).to_be_visible()
    assert {"Wirkungsmethoden dazuholen", "Ort auf der Karte", "Ergebnis nach Ort", "Unsicherheit und Sensitivität",
            "Alle Kategorien und Einzelwert", "Klima über Zeit", "Vergleichen"} <= set(titles), titles
    page.click("[data-tour=skip]")
    expect(tour).to_have_count(0)
    expect(page.locator("#methSel")).to_contain_text("🌐")  # the resolution of the categories: global here
    page.click("#rail [data-k=start]")
    expect(page.locator("h1")).to_contain_text("Modellieren und rechnen")
    expect(page.locator(".hero .side h2")).to_have_text(TEST_PROJECT)
    expect(page.locator("#rail .nav")).to_have_count(7)
    # how LCA Wrench is organized: every view of the bar on the left has its place in the parts of a project
    rail = page.locator("#rail .nav").evaluate_all("bs => bs.map(b => b.dataset.k)")
    assert sorted(page.locator("#structCard .vchip[data-k]").evaluate_all("bs => bs.map(b => b.dataset.k)")) == sorted(rail)
    # the tour can be restarted and closed with Escape
    page.click("#tourBtn")
    expect(tour).to_be_visible()
    page.keyboard.press("Escape")
    expect(tour).to_have_count(0)


def test_02_example_model_edit_undo(page):
    page.click("[data-act=example-model]")
    expect(page.locator(".kpi .big")).to_be_visible()
    expect(page.locator("#main")).to_contain_text("Fahrt mit dem E-Bike")
    kpi = page.locator(".kpi .big").first
    before_text = kpi.inner_text()
    before = num(before_text)
    assert before > 0
    field = page.locator("input[data-ex]").first
    old = float(field.input_value())
    field.fill(str(old * 2))
    field.press("Tab")
    expect(page.locator("#undoBtn")).to_be_visible()
    # wait for the recalculation instead of a fixed time (slow CI runners)
    expect(kpi).not_to_have_text(before_text, timeout=15000)
    page.click("#undoBtn")
    expect(kpi).to_have_text(before_text, timeout=15000)
    assert num(kpi.inner_text()) == pytest.approx(before, rel=1e-6)
    assert float(page.locator("input[data-ex]").first.input_value()) == pytest.approx(old)


def test_02b_parameters_and_formula(page):
    """Project -> model -> process parameter, a formula for the steel of the bike, one change runs through all."""
    page.click("#rail [data-k=parameter]")

    def add(where, name, value):
        where.locator("[data-act=par-add]").first.click()
        page.fill("#parNewName", name)
        page.fill("#parNewValue", value)
        page.press("#parNewValue", "Enter")
        expect(page.locator("#parNewName")).to_have_count(0)

    cards = page.locator("main section.card")
    add(cards.nth(0), "km_jahr", "3000")
    add(cards.nth(1), "faktor", "km_jahr / 1000")
    page.select_option("#parProc", label="E-Bike, montiert · CH")
    page.click("[data-act=par-add-proc]")
    bike = page.locator(".pproc", has_text="E-Bike, montiert")
    page.fill("#parNewName", "stahl")
    page.fill("#parNewValue", "7 * faktor / 3")
    page.press("#parNewValue", "Enter")
    expect(bike).to_contain_text("= 7")
    bike.locator("[data-act=open-proc-from-par]").click()
    before = num(page.locator(".kpi .big").first.inner_text())
    page.locator("[data-act=ex-formula][aria-label*=Steel]").click()
    page.fill("input.formula", "stahl")
    page.press("input.formula", "Enter")
    expect(page.locator(".fcell .num")).to_have_text("= 7")
    assert num(page.locator(".kpi .big").first.inner_text()) == pytest.approx(before, rel=1e-6)
    page.click("#rail [data-k=parameter]")
    km = page.locator("input[data-pv*=km_jahr]")
    km.fill("6000")
    km.press("Enter")
    expect(page.locator(".pproc", has_text="E-Bike, montiert")).to_contain_text("= 14")
    page.locator(".pproc", has_text="E-Bike, montiert").locator("[data-act=open-proc-from-par]").click()
    expect(page.locator(".fcell .num")).to_have_text("= 14")
    assert num(page.locator(".kpi .big").first.inner_text()) > before
    # a formula with an unknown name is refused and changes nothing
    page.fill("input.formula", "stahl * nix")
    page.press("input.formula", "Enter")
    expect(page.locator("#toast")).to_contain_text("unbekannter Name nix")
    expect(page.locator(".fcell .num")).to_have_text("= 14")
    # five steps back: everything as before
    for _ in range(5):
        page.click("#undoBtn")
        page.wait_for_timeout(700)
    params = page.request.get(f"{URL}/api/params").json()
    assert params["project"] == []
    assert num(page.locator(".kpi .big").first.inner_text()) == pytest.approx(before, rel=1e-6)


def _outside(script: str) -> None:
    """Brightway in a process of its own, as another program (the Activity Browser) would use it: the test process
    never opens the project, so nothing of it changes the project's files later, behind the next test."""
    head = f"import warnings; warnings.filterwarnings('ignore')\nimport bw2data as bd\nbd.projects.set_current({TEST_PROJECT!r})\n"
    r = subprocess.run([sys.executable, "-c", head + script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]


def test_02c_read_only_model_offers_a_copy(page):
    """A model made elsewhere (here written with Brightway, as the Activity Browser would) is read-only in LCA Wrench:
    the Model view says so, and copies it as an own model that can be changed."""
    from urllib.parse import quote

    name = "AB-Testmodell"
    bg = int(page.request.get(f"{URL}/api/state").json()["examples"][0]["id"])
    _outside(f"n, bg = {name!r}, bd.get_node(id={bg})\n"
             "bd.Database(n).write({(n, 'p'): {'name': 'Rahmen aus dem AB', 'reference product': 'Rahmen', 'unit': 'unit',"
             " 'location': 'CH', 'type': 'process', 'exchanges': [{'input': (n, 'p'), 'amount': 1, 'type': 'production'},"
             " {'input': bg.key, 'amount': 2, 'type': 'technosphere'}]}})\n")
    copy = f"{name} (Kopie)"
    try:
        # the page notices the database from outside on its own (no reload: in WebKit a reload while the page reads
        # the new state cancels that request, which counts as a page error)
        expect(page.locator("#toast:not([hidden])")).to_contain_text("Ein anderes Programm hat das Projekt geändert", timeout=30_000)
        page.click("#rail [data-k=modell]")
        # the toast can come from an earlier part of the write (Brightway writes in steps): the model is there
        # once the page has read the state after the last part
        expect(page.locator("#mdbSel option", has_text=name)).to_have_count(1, timeout=30_000)
        page.select_option("#mdbSel", name)
        box = page.locator(".lockbox")
        expect(box).to_contain_text("Schreibgeschützt")
        expect(page.locator("#mdbSel option:checked")).to_contain_text("schreibgeschützt")
        expect(page.locator("[data-act=new-proc]")).to_have_count(0)
        page.locator(".reslist .res", has_text="Rahmen aus dem AB").click()
        expect(page.locator(".sheethead")).to_contain_text("schreibgeschützt")
        box.locator("[data-act=copy-db]").click()
        expect(page.locator("#toast")).to_contain_text(f"Kopie «{copy}» angelegt")
        expect(page.locator("#mdbSel")).to_have_value(copy)
        expect(page.locator(".lockbox")).to_have_count(0)
        expect(page.locator("[data-act=new-proc]")).to_be_visible()
        assert page.request.get(f"{URL}/api/models/processes?db={quote(copy)}").json()[0]["name"] == "Rahmen aus dem AB"
    finally:
        page.request.post(f"{URL}/api/models/db/delete", data={"name": copy}, headers={"X-LCA-Wrench": "1"})
        _outside(f"if {name!r} in bd.databases:\n    del bd.databases[{name!r}]\n")
        # again noticed by the page itself: both gone from the list of models before the next test
        expect(page.locator("#mdbSel option", has_text=name)).to_have_count(0, timeout=30_000)


def test_02d_climate_over_time(page):
    """A timing for an input of the example (its electricity spread over the years 2 … 11): the data sheet shows it,
    the result «Klima über Zeit» has the emissions in those years and a dynamic GWP below the one per emission, and
    «Rückgängig» takes the timing back."""
    page.click("#rail [data-k=modell]")
    example = page.locator("#mdbSel option", has_text="Beispiel – E-Bike").first.get_attribute("value")
    page.select_option("#mdbSel", example)
    page.locator(".reslist .res", has_text="Fahrt mit dem E-Bike").click()
    expect(page.locator("[data-pf=name]")).to_have_value("Fahrt mit dem E-Bike")
    row = page.locator("tbody tr", has=page.locator("[data-act=open]", has_text="Electricity"))
    cell = row.locator("[data-act=tim-edit]")
    expect(cell).to_have_text("sofort")
    cell.click()
    page.fill("#timDelay", "2")
    page.fill("#timSpread", "10")
    page.press("#timSpread", "Enter")
    expect(page.locator("#toast")).to_contain_text("Zeitpunkt gespeichert")
    expect(cell).to_have_text("Jahre 2–11")
    page.click("[data-act=calc-act]")
    page.click("[data-act=tab][data-k=klima]")
    expect(page.locator(".ctchart")).to_have_count(3)
    kpis = page.locator(".ctkpis")
    year = int(page.locator("#ctY").input_value())
    expect(page.locator("#main")).to_contain_text(f"Emissionen {year} bis {year + 11}")
    expect(page.locator("#main")).to_contain_text("1 Fluss mit Zeitpunkt")
    expect(kpis.locator(".ctkpi.main")).to_contain_text(f"Dynamisch bis {year + 100}")
    static, fixed, per = (num(kpis.locator(".ctkpi .big").nth(i).inner_text()) for i in range(3))
    assert static > 0 and 0 < fixed < per  # up to a fixed end year, the later emissions count less
    page.click("[data-act=ct-mode][data-k=emission]")
    expect(kpis.locator(".ctkpi.main")).to_contain_text("100 Jahre pro Emission")
    page.fill("#ctH", "20")
    page.press("#ctH", "Tab")
    expect(kpis).to_contain_text(f"Dynamisch bis {year + 20}")
    # the choices stay for the next product: back to 100 years, a fixed end year and the contributions
    page.fill("#ctH", "100")
    page.press("#ctH", "Tab")
    page.click("[data-act=ct-mode][data-k=fixed]")
    expect(kpis.locator(".ctkpi.main")).to_contain_text(f"Dynamisch bis {year + 100}")
    page.click("[data-act=tab][data-k=beitraege]")
    page.click("#rail [data-k=modell]")
    page.click("#undoBtn")
    expect(row.locator("[data-act=tim-edit]")).to_have_text("sofort")


def test_02e_supply_chain_step_down(page):
    """«Lieferkette» comes right after «Beiträge»; a click on a process lets the tree start there, with the way back
    above it."""
    page.click("#rail [data-k=modell]")
    example = page.locator("#mdbSel option", has_text="Beispiel – E-Bike").first.get_attribute("value")
    page.select_option("#mdbSel", example)
    page.locator(".reslist .res", has_text="Fahrt mit dem E-Bike").click()
    page.click("[data-act=calc-act]")
    # checked by assertions that wait: the tab bar is drawn again once the result is there (counted while it loaded,
    # the tabs read one by one could lose one on the way, a wait of 60 s on Linux)
    tabs = page.locator("nav.tabs [data-act=tab]")
    for i, k in enumerate(("beitraege", "lieferkette", "karte")):
        expect(tabs.nth(i)).to_have_attribute("data-k", k)
    page.click("[data-act=tab][data-k=lieferkette]")
    root = page.locator(".gnode.root")
    expect(root).to_have_count(1)
    first = page.locator(".gnode:not(.root)").first
    name = first.get_attribute("aria-label").rsplit(", ", 1)[0]
    first.click()
    path = page.locator(".gpath")
    expect(path).to_contain_text("des ganzen Ergebnisses")
    expect(path.locator("[aria-current]")).to_contain_text(name)
    assert root.get_attribute("aria-label").startswith(name + ", ")
    expect(page.locator("#main")).to_contain_text("Ausgewählt")
    path.locator("[data-act=gup][data-k='0']").click()
    expect(path).to_have_count(0)
    expect(root).to_have_attribute("aria-label", re.compile(r"^Fahrt mit dem E-Bike, "))
    page.click("[data-act=tab][data-k=beitraege]")


def test_03_setup_result_and_crosscheck(page):
    page.click("#rail [data-k=rechnen]")
    page.locator(".reslist .res").first.click()
    expect(page.locator(".restbl")).to_be_visible()
    # the method picker filters while typing
    page.click("[data-act=pick-methods]")
    page.locator("#mpQ").press_sequentially("climate", delay=20)
    expect(page.locator("#mpQ")).to_have_value("climate")
    page.click("[data-act=dlg-close]")
    assert page.locator(".restbl tbody tr").count() >= 3
    page.click("[data-act=verify-setup]")
    expect(page.locator(".check")).to_contain_text("Gegenprobe mit bw2calc stimmt")
    assert "weicht" not in page.locator(".check").inner_text()
    # from the calculation straight to "Result": its first product, the others to choose from
    # (a product of the calculation that is already open stays open)
    n = page.locator(".restbl tbody tr").count()
    page.click("#rail [data-k=ergebnis]")
    choose = page.locator("#fuSetup")
    expect(choose.locator("option")).to_have_count(n)
    other = "0" if choose.input_value() != "0" else "1"
    name = choose.locator(f"option[value='{other}']").inner_text().split(" · ")[0]
    page.select_option("#fuSetup", other)
    expect(page.locator("#main h2").first).to_contain_text(name.rsplit(" ", 1)[0])
    expect(page.locator(".kpi .big")).to_be_visible()
    page.click("#rail [data-k=rechnen]")
    expect(page.locator(".restbl")).to_be_visible()


def test_04_result_sankey_inventory(page):
    page.locator(".restbl .cellbtn").first.click()
    expect(page.locator(".kpi .big")).to_be_visible()
    score = num(page.locator(".kpi .big").inner_text())
    assert score != 0
    page.click("[data-act=verify-fu]")
    expect(page.locator(".check")).to_contain_text("Gegenprobe mit bw2calc stimmt")
    page.click("[data-act=tab][data-k=sankey]")
    expect(page.locator(".gwrap.sankey svg")).to_be_visible()
    n = page.locator(".gwrap.sankey .sk-node").count()
    assert n >= 3
    cum = page.locator(".gwrap.sankey .sk-node rect").first.get_attribute("height")
    page.select_option("#skMode", "own")  # same activities, bars now show only their own emissions
    expect(page.locator("#main")).to_contain_text("Eigene Beiträge der gezeigten Prozesse")
    assert page.locator(".gwrap.sankey .sk-node").count() == n
    assert page.locator(".gwrap.sankey .sk-node rect").first.get_attribute("height") != cum
    page.select_option("#skMode", "cum")
    page.click("[data-act=tab][data-k=inventar]")
    expect(page.locator("#main table tbody tr").first).to_be_visible()
    assert page.locator("#main table tbody tr").count() > 10
    page.fill("#invQ", "carbon dioxide")
    page.wait_for_timeout(600)
    rows = page.locator("#main table tbody tr")
    assert rows.count() >= 1
    for t in rows.all_inner_texts()[:20]:
        assert "carbon dioxide" in t.lower()
    # the map: without the regionalization layer (not in the test project) the list by country, and the layer offered
    page.click("[data-act=tab][data-k=karte]")
    # the first map reads the country shapes: on a slow runner (macOS) longer than the 5 s of expect
    expect(page.locator("#main")).to_contain_text("Regionalisierungsschicht", timeout=60_000)
    expect(page.locator("#main [data-act=odata-open]")).to_be_visible()
    expect(page.locator("#main .tbl tr").first).to_be_visible()


def test_04c_flows_without_factor_and_completion(page):
    """The inventory says which flows the method assesses; the completion switch changes the result and marks it."""
    page.click("[data-act=tab][data-k=inventar]")
    page.fill("#invQ", "")
    page.wait_for_timeout(400)
    expect(page.locator("#invTbl tbody tr").first).to_be_visible()
    assert page.locator("#invTbl tbody tr[data-status=none]").count() > 0
    page.select_option("#invF", "none")
    statuses = page.locator("#invTbl tbody tr").evaluate_all("rs => rs.map(r => r.dataset.status)")
    assert statuses and set(statuses) == {"none"}
    expect(page.locator("#factorNotice")).to_be_visible()
    off = num(page.locator(".kpi .big").inner_text())
    assert page.locator("#complChip").count() == 0  # the tests run with the completion off (conftest.py)
    page.check("#complChk")
    expect(page.locator("#complChip")).to_be_visible()
    on = num(page.locator(".kpi .big").inner_text())
    assert on > off
    page.click("#complChip")  # the marker opens the list of completed factors
    expect(page.locator("#invF")).to_have_value("completed")
    statuses = page.locator("#invTbl tbody tr").evaluate_all("rs => rs.map(r => r.dataset.status)")
    assert statuses and set(statuses) == {"completed"}
    page.uncheck("#complChk")
    expect(page.locator("#complChip")).to_have_count(0)
    assert num(page.locator(".kpi .big").inner_text()) == off
    page.select_option("#invF", "")


def _db(project: str, name: str) -> str:
    """An entry of the one list of every project's background databases («Other database», «Versions»)."""
    return json.dumps([project, name], separators=(",", ":"), ensure_ascii=False)


def test_04b_bafu_ecoinvent_tab(page):
    """The product with another background database; here the same one, so every dataset is its own counterpart.
    The list has the background databases of every project, this project's first: also those of bafu-2025, read
    from its files without opening it."""
    page.click("[data-act=tab][data-k=crosswalk]")
    groups = page.locator("#cwDb optgroup")
    expect(groups.first).to_have_attribute("label", f"{TEST_PROJECT} (dieses Projekt)")
    expect(page.locator('#cwDb optgroup[label="bafu-2025"] option')).to_have_count(1)
    page.select_option("#cwDb", _db(TEST_PROJECT, "BAFU-2025-v2"))
    page.click("[data-act=cw-run]")
    expect(page.locator("#main .tbl tbody tr").first).to_contain_text("derselbe Datensatz")
    kpis = page.locator("#main .kpi .big")
    expect(kpis).to_have_count(4)  # the result head, here, there, difference
    assert num(kpis.nth(1).inner_text()) == pytest.approx(num(kpis.nth(2).inner_text()), rel=1e-6)
    assert num(kpis.nth(3).inner_text()) == 0
    page.click("[data-act=cw-view][data-k=drivers]")
    expect(page.locator("#main")).to_contain_text("Kein Unterschied")
    page.click("[data-act=cw-view][data-k=datasets]")


SCI = re.compile(r"^(?:-?\d\.\d\dE[+-]\d{2,3}|0)$")  # a result as the UI writes it: 1.23E-08, or 0


def sci(v: float) -> str:
    """The UI's scientific notation (core.js sci)."""
    if v == 0:
        return "0"
    m, e = f"{v:.2e}".split("e")
    return f"{m}E{e}"


def test_04d_another_impact_category_in_the_result(page):
    """The head of the result chooses method and impact category, like the top of the window; another one calculates
    the product again. Results are in scientific notation."""
    page.click("[data-act=tab][data-k=beitraege]")
    head = page.locator("main section.card").first
    label = head.locator(".eyebrow").nth(1)  # the number's label: the category it was calculated with
    kpi = head.locator(".kpi .big")
    expect(kpi).to_have_text(SCI)
    for v in page.locator("#main .bars .bar .v > span:first-child").all_inner_texts():
        assert SCI.match(v), v

    def choose(select, value):
        """Choose in the result's head; the product is calculated again with the category then chosen."""
        with page.expect_response(lambda r: r.url.endswith("/api/calc")) as answer:
            page.select_option(select, value)
        chosen = page.locator("#resMeth").input_value()
        assert answer.value.request.post_data_json["method"] == json.loads(chosen)
        expect(kpi).to_have_text(sci(answer.value.json()["score"]))
        assert page.locator("#resMeth option:checked").inner_text().startswith(label.text_content() + " (")  # as written, not in capitals
        expect(page.locator("#methSel")).to_have_value(chosen)  # the top of the window follows
        return chosen

    sel = page.locator("#resMeth")
    current = sel.input_value()
    assert page.locator("#methSel").input_value() == current  # the same choice as at the top
    options = sel.locator("option").evaluate_all("os => os.map(o => o.value)")
    assert len(options) > 1
    other = choose("#resMeth", next(v for v in options if v != current))
    # another method: one of its categories
    fam = page.locator("#resFam")
    before = fam.input_value()
    families = fam.locator("option").evaluate_all("os => os.map(o => o.value)")
    there = choose("#resFam", next(f for f in families if f != before))
    expect(page.locator("#famSel")).not_to_have_value(before)
    # and back: the same kind of impact if the method has one, else the category used last in it
    topic = {json.dumps(m["id"], separators=(",", ":"), ensure_ascii=False): m["topic"]
             for m in page.request.get(f"{URL}/api/state").json()["methods"]}
    same = [v for v in options if topic[there] != "other" and topic[v] == topic[there]]
    back = choose("#resFam", before)
    assert back == (same[0] if same else other), (back, there)
    if back != current:
        choose("#resMeth", current)
    expect(sel).to_have_value(current)
    # the notation: three significant digits, a two-digit exponent, zero as 0
    written = page.evaluate("""async () => {
        const core = await import(document.querySelector('script[type=module]').src.replace(/main\\.js.*$/, 'core.js'));
        return [1.2345e-8, -98765, 0, 9.999e-5, 1e100, null, 42].map(core.sci);
    }""")
    assert written == ["1.23E-08", "-9.88E+04", "0", "1.00E-04", "1.00E+100", "–", "4.20E+01"]



def test_04e_another_product_keeps_the_category(page):
    """A product of a calculation in the result: the category chosen there stays when another product of the
    calculation is chosen, also one the calculation does not have (before, it went back to the calculation's first)."""
    page.click("#rail [data-k=rechnen]")
    page.locator(".reslist .res").first.click()
    expect(page.locator(".restbl").first).to_be_visible()
    in_setup = page.locator(".restbl thead th[title]").evaluate_all("ths => ths.map(th => th.title)")
    page.locator(".restbl .cellbtn").first.click()
    expect(page.locator(".kpi .big")).to_be_visible()
    start = page.locator("#resMeth").input_value()
    others = [v for v in page.locator("#resMeth option").evaluate_all("os => os.map(o => o.value)") if v != start]
    chosen = ([v for v in others if " · ".join(json.loads(v)) not in in_setup] or others)[0]
    with page.expect_response(lambda r: r.url.endswith("/api/calc")):
        page.select_option("#resMeth", chosen)
    first = page.locator("#fuSetup").input_value()
    for i in ("1" if first == "0" else "0", first):
        with page.expect_response(lambda r: r.url.endswith("/api/calc")) as answer:
            page.select_option("#fuSetup", i)
        assert answer.value.request.post_data_json["method"] == json.loads(chosen)
        expect(page.locator("#resMeth")).to_have_value(chosen)
    with page.expect_response(lambda r: r.url.endswith("/api/calc")):
        page.select_option("#resMeth", start)

MOVE_TARGET = "Move-Test DB"


def test_04f_move_model_to_another_background(page):
    """«Other database» against a background database of this project (made from outside: the example's BAFU inputs
    under new codes, the lorry left out), then the example model moved there: a preview in the app's own dialog with
    what stays, a copy with the result checked against the comparison, the copy open, undo removes it."""
    _outside(f"from bw2data.backends.schema import ActivityDataset as AD, ExchangeDataset as ED\n"
             "model = AD.select(AD.database).where(AD.name == 'Fahrt mit dem E-Bike').scalar()\n"
             "keys = set(ED.select(ED.input_database, ED.input_code).where((ED.output_database == model)"
             " & (ED.input_database == 'BAFU-2025-v2')).tuples())\n"
             "co2 = AD.select(AD.database, AD.code).where((AD.database == 'BAFU-2025-biosphere')"
             " & (AD.name == 'Carbon dioxide, fossil')).tuples().first()\n"
             "data = {}\n"
             "for db, code in keys:\n"
             "    a = bd.get_node(database=db, code=code)\n"
             "    if a['name'].startswith('Transport, freight, lorry'):\n"
             "        continue\n"
             f"    k = ({MOVE_TARGET!r}, 'm-' + code)\n"
             "    data[k] = {'name': a['name'], 'reference product': a.get('reference product'), 'location': a['location'],"
             " 'unit': a['unit'], 'type': 'process', 'exchanges': [{'input': k, 'amount': 1, 'type': 'production'},"
             " {'input': co2, 'amount': 1.0, 'type': 'biosphere'}]}\n"
             f"bd.Database({MOVE_TARGET!r}).write(data)\n")
    copy = None
    try:
        expect(page.locator("#toast:not([hidden])")).to_contain_text("Ein anderes Programm hat das Projekt geändert", timeout=30_000)
        page.click("#rail [data-k=modell]")
        example = page.locator("#mdbSel option", has_text="Beispiel – E-Bike").first.get_attribute("value")
        page.select_option("#mdbSel", example)
        page.locator(".reslist .res", has_text="Fahrt mit dem E-Bike").click()
        expect(page.locator("[data-pf=name]")).to_have_value("Fahrt mit dem E-Bike")
        page.click("[data-act=calc-act]")
        expect(page.locator(".kpi .big").first).to_be_visible()
        page.click("[data-act=tab][data-k=crosswalk]")
        page.select_option("#cwDb", _db(TEST_PROJECT, MOVE_TARGET))
        page.click("[data-act=cw-run]")
        expect(page.locator("#main .tbl tbody tr").first).to_contain_text("gleicher Name, Ort und Einheit")
        there = page.locator("#main .kpi .big").nth(2).inner_text()  # B: the product with the other database
        # the preview, in the app's own dialog
        page.click("[data-act=cw-move]")
        dlg = page.locator("#dlg")
        expect(dlg).to_contain_text(f"wechseln nach «{MOVE_TARGET}»")
        expect(dlg.locator(".reslist")).to_contain_text("Transport, freight, lorry")  # what stays
        dlg.locator("[data-act=confirm-ok]").click()
        expect(dlg.locator("h2")).to_have_text("Modell verschoben", timeout=60_000)
        copy = f"{example} [{MOVE_TARGET}]"
        expect(dlg).to_contain_text(f"Kopie «{copy}» angelegt")
        expect(dlg).to_contain_text("Kontrolle: Was gewechselt hat")
        expect(dlg.locator(".plerr")).to_have_count(0)  # what moved gives what «Other database» gave for it
        expect(dlg).to_contain_text(f"gab für das Original {there}")
        expect(dlg.locator(".reslist")).to_contain_text("Transport, freight, lorry")
        expect(page.locator("#mdbSel")).to_have_value(copy)  # the copy is open
        dlg.locator("button.primary[data-act=dlg-close]").click()  # the dialog also has × in its head
        expect(dlg).not_to_be_visible()
        expect(page.locator(".reslist .res", has_text="Fahrt mit dem E-Bike")).to_be_visible()
        page.click("#undoBtn")
        expect(page.locator("#mdbSel option", has_text=copy)).to_have_count(0)
    finally:
        if copy and copy in [d["name"] for d in page.request.get(f"{URL}/api/state").json()["databases"]]:
            page.request.post(f"{URL}/api/models/db/delete", data={"name": copy}, headers={"X-LCA-Wrench": "1"})
        _outside(f"if {MOVE_TARGET!r} in bd.databases:\n    del bd.databases[{MOVE_TARGET!r}]\n")
    # noticed by the page before the next test
    expect(page.locator("#toast:not([hidden])")).to_contain_text("Ein anderes Programm hat das Projekt geändert", timeout=30_000)


def test_05_uncertainty(page):
    page.click("#rail [data-k=rechnen]")
    page.locator(".reslist .res").first.click()
    expect(page.locator(".restbl").first).to_be_visible()
    page.select_option("#mcN", "100")
    page.click("[data-act=mc-start]")
    expect(page.locator("#mcCard [role=progressbar]")).to_be_visible()
    expect(page.locator("#mcCard .mc-box")).to_have_count(4, timeout=180_000)
    card = page.locator("#mcCard")
    expect(card).to_contain_text("100 Ziehungen")
    assert card.locator("table").count() == 2  # statistics and \"A besser als B\"
    cells = card.locator(".mc-cell").all_inner_texts()
    assert len(cells) == 12 and all(c.endswith("%") for c in cells)
    # second method switches the plot without a new run
    if page.locator("[data-act=mc-method]").count() > 1:
        page.locator("[data-act=mc-method]").nth(1).click()
        expect(card.locator(".mc-box")).to_have_count(4)


def test_06_sensitivity(page):
    sens = page.locator("#sensCard")
    page.select_option("#sensFu", "0")
    page.click("[data-act=sens-start]")
    rows = sens.locator("tbody tr")
    expect(rows.first).to_be_visible(timeout=240_000)
    # top 10 by rank correlation, then possibly a heading row and up to 5 entries strong only by Sobol (random draws)
    n = rows.count()
    main = rows.evaluate_all("rs => { const i = rs.findIndex(r => r.querySelector('td[colspan]')); return i < 0 ? rs.length : i }")
    assert 1 <= main <= 10
    assert n - main <= 6
    expect(sens).to_contain_text("Rangkorrelation")


def test_07_outside_change_reloads(page):
    """Another program changes the model: the open page notices it and shows the new number."""
    import subprocess

    page.click("#rail [data-k=modell]")
    page.locator(".reslist .res", has_text="Fahrt mit dem E-Bike").click()
    expect(page.locator("[data-pf=name]")).to_have_value("Fahrt mit dem E-Bike")  # the sheet shown before may still be there
    field = page.locator("input[data-ex]").first
    old = float(field.input_value())
    eid = field.get_attribute("data-ex")
    script = (
        "import warnings; warnings.filterwarnings('ignore')\n"
        "import bw2data as bd\n"
        "from bw2data.backends.proxies import Exchange\n"
        "from bw2data.backends.schema import ExchangeDataset as ED\n"
        f"bd.projects.set_current('{TEST_PROJECT}')\n"
        f"e = Exchange(ED.get_by_id({int(eid)})); e['amount'] = {old * 3}; e.save()\n"
    )
    r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    # the note on screen now: a hidden one keeps its text (an earlier test's outside change)
    expect(page.locator("#toast:not([hidden])")).to_contain_text("Ein anderes Programm hat das Projekt geändert", timeout=30_000)
    assert float(page.locator("input[data-ex]").first.input_value()) == pytest.approx(old * 3, rel=1e-6)


def test_08_excel_export_import(page, tmp_path):
    page.click("#rail [data-k=modell]")
    expect(page.locator("a[href^='/api/models/export']")).to_be_visible()
    with page.expect_download() as dl:
        page.click("a[href^='/api/models/export']")
    path = tmp_path / "modell.xlsx"
    dl.value.save_as(path)
    assert path.read_bytes()[:2] == b"PK"
    page.set_input_files("#xlsxIn", str(path))
    expect(page.locator("#toast")).to_contain_text("importiert", timeout=60_000)
    expect(page.locator("#mdbSel")).to_have_value(re.compile(r"\(Import\)"))
    expect(page.locator(".reslist .res", has_text="Fahrt mit dem E-Bike")).to_be_visible()


def test_09_cleanup_example(page):
    # remove the example database so the test project stays clean for the other tests
    page.click("#rail [data-k=modell]")
    expect(page.locator("[data-act=del-db]").first).to_be_visible()
    while page.locator("[data-act=del-db]").count():
        page.locator("[data-act=del-db]").first.click()
        page.click("#dlg [data-act=confirm-ok]")
        page.wait_for_timeout(1500)
        page.click("#rail [data-k=start]")
        page.click("#rail [data-k=modell]")
        page.wait_for_timeout(500)
        if not page.locator("[data-act=del-db]").count():
            break
    import json
    import urllib.request

    st = json.load(urllib.request.urlopen(f"{URL}/api/state"))
    assert not [d for d in st["databases"] if d["role"] == "model"]


def test_10_why_different_in_working_copy(page):
    """Working copy, one change in the background data, tab «Warum anders?» explains the whole difference."""
    import bw2data as bd

    from lca_wrench import registry
    from lca_wrench import service as s

    page.click("#rail [data-k=daten]")
    page.locator("#q").press_sequentially("electricity low voltage", delay=20)  # right away: the redraw keeps the text
    page.fill("#loc", "CH")  # free text, with suggestions
    page.click("#searchForm button[type=submit]")
    expect(page.locator("#main .res").first).to_be_visible(timeout=30_000)
    page.locator("#main .res", has_text="kWh").first.click()
    expect(page.locator("[data-act=copy]")).to_be_visible()
    page.click("[data-act=copy]")
    expect(page.locator("#copyChip")).to_contain_text("Arbeitskopie", timeout=300_000)
    try:
        field = page.locator("input[data-ex]").first
        expect(field).to_be_visible()
        field.fill(str(float(field.input_value()) * 2))
        field.press("Tab")
        expect(page.locator("#copyChip")).to_contain_text("1 Änderung", timeout=60_000)
        page.click("[data-act=calc-act]")
        page.click("[data-act=tab][data-k=warum]")
        card = page.locator("main .card").nth(1)
        expect(card.locator("tbody tr").first).to_be_visible(timeout=120_000)
        assert page.locator("main tbody tr").count() == 1  # exactly the one change, no "not explained" row
        diff = num(page.locator("main .kpi .big").nth(3).inner_text())
        part = num(page.locator("main tbody tr td.num").first.inner_text())
        assert part == pytest.approx(diff, rel=2e-3)  # displayed values are rounded to 3 digits
        expect(page.locator("main")).to_contain_text("100 %")
    finally:
        copies = [p for p in registry.load()["copies"]]
        # let the server leave the copy before its folder is deleted
        page.request.post(f"{URL}/api/project", data={"name": TEST_PROJECT}, headers={"X-LCA-Wrench": "1"})
        bd.projects.set_current(TEST_PROJECT)
        for name in copies:
            if name in bd.projects:
                s.remove_project(name)
            reg = registry.load()
            reg["copies"].pop(name, None)
            registry.save(reg)


def test_11_english_and_back(page):
    """English by default; the language switch changes the whole UI at once, the server answers in the UI's language,
    the choice is kept."""
    page.evaluate("localStorage.removeItem('wb-lang')")
    page.reload()
    page.click("#rail [data-k=start]")
    expect(page.locator("#langBtn")).to_have_text("Deutsch")
    expect(page.locator("#rail")).to_contain_text("Calculate")
    expect(page.locator("main h1")).to_have_text("Model and calculate without waiting")
    assert page.evaluate("document.documentElement.lang") == "en"
    page.click("#rail [data-k=rechnen]")
    expect(page.locator("main")).to_contain_text("Calculation setups")
    # a message written by the server: a second model with the same name
    page.click("#rail [data-k=modell]")
    page.locator("[data-act=new-db]").first.click()
    page.fill("#newDbName", "Sprachtest")
    page.press("#newDbName", "Enter")
    # wait until the model exists (a fixed pause was too short on a slow machine: the second try came first)
    expect(page.locator("#mdbSel option", has_text="Sprachtest")).to_have_count(1)
    page.locator("[data-act=new-db]").first.click()
    page.fill("#newDbName", "Sprachtest")
    page.press("#newDbName", "Enter")
    expect(page.locator("#toast")).to_contain_text("A database “Sprachtest” already exists.")
    page.click("[data-act=new-db-cancel]")
    page.click("[data-act=del-db]")
    page.click("#dlg [data-act=confirm-ok]")
    expect(page.locator("#mdbSel option", has_text="Sprachtest")).to_have_count(0)
    page.click("#langBtn")
    expect(page.locator("#rail")).to_contain_text("Rechnen")
    page.reload()
    expect(page.locator("#langBtn")).to_have_text("English")
    expect(page.locator("#rail")).to_contain_text("Rechnen")


def test_11b_start_lists_the_ones_used_last(page):
    """Many databases: Start shows the five used last, the others behind a button; one used comes first.
    A long choice of methods begins with the ones used last, the current one marked once."""
    names = [f"Kurzliste {i}" for i in range(1, 7)]
    for n in names:
        r = page.request.post(f"{URL}/api/models/db", data={"name": n}, headers={"X-LCA-Wrench": "1"})
        assert r.ok, r.text()
    try:
        page.reload()
        page.click("#rail [data-k=start]")
        total = len(page.request.get(f"{URL}/api/state").json()["databases"])
        card = page.locator(".hero .card").nth(1)
        rows, more = card.locator("tr.dbrow"), card.locator("[data-act=more][data-k=db]")
        expect(rows).to_have_count(5)
        expect(more).to_have_text(f"Alle {total} anzeigen")
        more.click()
        expect(rows).to_have_count(total)
        expect(more).to_have_text("Weniger anzeigen")
        # the model listed last (used longest ago, or never): opened, it is the first of the short list
        last = card.locator("tr.dbrow [data-act=open-db]").last
        name = last.inner_text()
        last.click()
        expect(page.locator("#mdbSel")).to_have_value(name)
        page.click("#rail [data-k=start]")
        more.click()
        expect(rows).to_have_count(5)
        expect(rows.first).to_contain_text(name)
    finally:
        for n in names:
            page.request.post(f"{URL}/api/models/db/delete", data={"name": n}, headers={"X-LCA-Wrench": "1"})
        page.reload()
    # after the reload the page asks the server for its state; until it has it, S.st is null (CI was quicker here)
    expect(page.locator("#famSel option").first).to_be_attached()
    got = page.evaluate("""async () => {
        const core = await import(document.querySelector('script[type=module]').src.replace(/main\\.js.*$/, 'core.js'));
        const fams = Array.from({ length: 10 }, (_, i) => 'Familie ' + i), saved = core.S.st.methods;
        core.S.st.methods = fams.flatMap(f => Array.from({ length: 13 }, (_, j) => ({ id: [f, 'Kategorie ' + j], family: f, name: 'Kategorie ' + j, unit: 'kg' })));
        try {
            core.noteUse('m', ['Familie 7', 'Kategorie 2']);
            core.noteUse('m', ['Familie 3', 'Kategorie 5']);
            const box = document.createElement('select'), cats = document.createElement('select');
            box.innerHTML = core.familyOptions(fams, 'Familie 3');
            cats.innerHTML = core.categoryOptions(core.S.st.methods.filter(m => m.family === 'Familie 3'), ['Familie 3', 'Kategorie 5']);
            const groups = s => [...s.querySelectorAll('optgroup')].map(g => [g.label, [...g.children].map(o => o.textContent)]);
            return { fams: groups(box), marked: [...box.options].filter(o => o.hasAttribute('selected')).map(o => o.parentElement.label),
                     cats: groups(cats).map(([l, o]) => [l, o.length]), cat: cats.value,
                     meta: [core.setupMeta({ fus: 1, methods: 2 }), core.setupMeta({ fus: 3, methods: 1 })] };
        } finally { core.S.st.methods = saved; }
    }""")
    assert got["fams"][0] == ["Zuletzt verwendet", ["Familie 3", "Familie 7"]], got
    assert got["fams"][1][0] == "Alle Methoden" and len(got["fams"][1][1]) == 10, got
    assert got["marked"] == ["Zuletzt verwendet"], got  # selected once, in the group on top
    assert got["cats"] == [["Zuletzt verwendet", 1], ["Familie 3", 13]], got
    assert json.loads(got["cat"]) == ["Familie 3", "Kategorie 5"]
    assert got["meta"] == ["1 Produkt · 2 Methoden", "3 Produkte · 1 Methode"]


def test_11c_method_editor_copy_edit_and_the_result_follows(page):
    """A method of the project is read-only and offers a copy; a factor changed in the copy changes the result at once,
    as bw2calc calculates it on the changed method. Undo brings the number back; the copy is deleted again."""
    climate = json.dumps(["Werkbank", "Klimawandel", "kg CO2-eq, abgeleitet aus UBP 2021"], separators=(",", ":"),
                         ensure_ascii=False)
    if page.locator("[data-tour=skip]").count():  # run on its own, the first-run tour is still open
        page.click("[data-tour=skip]")
    page.click("#rail [data-k=start]")
    page.locator("[data-act=open]").first.click()  # an example dataset (aluminium): its data sheet, then its result
    page.click("[data-act=calc-act]")
    kpi = page.locator(".kpi .big").first
    expect(kpi).to_be_visible()
    page.select_option("#famSel", "Werkbank")
    page.select_option("#methSel", climate)
    expect(page.locator("#resMeth")).to_have_value(climate)
    expect(kpi).to_have_text(SCI)
    before = kpi.inner_text()
    page.click("[data-act=me-open]")
    expect(page.locator("[data-act=me-copy]")).to_be_visible()
    expect(page.locator("#meTbl input[data-mf]")).to_have_count(0)  # read-only: the factors only as numbers
    expect(page.locator("#meScore .big")).to_have_text(before)
    page.click("[data-act=me-copy]")
    expect(page.locator("#famSel")).to_have_value("Eigene Methoden")
    expect(page.locator("#meTbl input[data-mf]").first).to_be_visible()
    expect(page.locator("#meScore .big")).to_have_text(before)  # the copy calculates as the original
    page.fill("#meQ", "carbon dioxide fossil")
    expect(page.locator("#meTbl tbody tr")).to_have_count(2)
    field = page.locator("#meTbl input[data-mf]").first
    expect(page.locator("#meTbl tbody tr").first).to_contain_text("emissions to air")
    assert float(field.input_value()) == 1.0
    field.fill("3")
    field.press("Tab")
    expect(page.locator("#meScore .big")).not_to_have_text(before, timeout=15000)
    after = page.locator("#meScore .big").inner_text()
    assert num(after) > num(before)
    page.click("#main [data-act=view][data-k=ergebnis]")
    expect(kpi).to_have_text(after)
    page.click("[data-act=verify-fu]")
    expect(page.locator(".check")).to_contain_text("Gegenprobe mit bw2calc stimmt")
    page.click("#undoBtn")  # the factor as before, and the result with it
    expect(kpi).to_have_text(before, timeout=15000)
    page.click("[data-act=me-open]")
    page.click("[data-act=me-delete]")
    page.click("#dlg [data-act=confirm-ok]")
    expect(page.locator("#toast")).to_contain_text("gelöscht")
    assert not [m for m in page.request.get(f"{URL}/api/state").json()["methods"] if m.get("own")]


def test_11d_method_choice_in_sections(page):
    """Standard methods, those with a single score, the regionalized and the own ones: each family in one section."""
    got = page.evaluate("""async () => {
        const core = await import(document.querySelector('script[type=module]').src.replace(/main\\.js.*$/, 'core.js'));
        const saved = core.S.st.methods, m = (f, x) => ({ id: [f, 'K'], family: f, name: 'K', unit: 'kg', ...x });
        core.S.st.methods = [m('IPCC 2021'), m('EF v3.1', { single: true }), m('EPS 2020d', { single: true }),
                             m('AWARE 1.2', { regional: true }), m('GLAM', { regional: true, single: true }),
                             m('Eigene Methoden', { own: true, single: true })];
        try {
            const box = document.createElement('select');
            box.innerHTML = core.familyOptions(core.S.st.methods.map(x => x.family), 'EF v3.1');
            const only = core.familySections(['IPCC 2021']);
            return { groups: [...box.querySelectorAll('optgroup')].map(g => [g.label, [...g.children].map(o => o.value)]),
                     value: box.value, only };
        } finally { core.S.st.methods = saved; }
    }""")
    assert got["groups"] == [["Standardmethoden", ["IPCC 2021"]], ["Mit Einzelwert", ["EF v3.1", "EPS 2020d"]],
                             ["Regionalisierte Methoden", ["AWARE 1.2", "GLAM"]], ["Eigene Methoden", ["Eigene Methoden"]]], got
    assert got["value"] == "EF v3.1" and got["only"] == [], got  # standard methods only: no sections


def test_11e_exiobase_file_chosen_in_the_dialog(page, tmp_path):
    """EXIOBASE from a file: "Datei wählen …" copies the zip to the server (a page does not get the path of a file),
    then it is ready to import; without a file or a path the dialog says what is missing."""
    import shutil
    import zipfile

    page.click("#rail [data-k=start]")
    page.click("[data-act=add-db]")
    page.check("input[name=nprjSrc][value=exiobase]")
    page.check("input[name=exioMode][value=file]")
    expect(page.locator("#exioPick")).to_contain_text("Keine Datei gewählt")
    page.click("#nprjForm button[type=submit]")
    expect(page.locator("#toast")).to_contain_text("Bitte die Datei wählen")
    path = tmp_path / "IOT_2022_pxp.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("IOT_2022_pxp/A.txt", "0\t" * 200_000)
    page.set_input_files("#exioFile", str(path))
    expect(page.locator("#exioPick")).to_contain_text("IOT_2022_pxp.zip", timeout=30_000)
    expect(page.locator("#exioPick")).to_contain_text("bereit", timeout=30_000)
    copy = Path(page.evaluate("""async () => {
        const core = await import(document.querySelector('script[type=module]').src.replace(/main\\.js.*$/, 'core.js'));
        return core.S.newp.upload.path;
    }"""))
    try:
        assert copy.read_bytes() == path.read_bytes() and copy.parent != path.parent
        assert page.locator("input[data-np=path]").input_value() == ""
        # REX: the same file block, its own file name; the download is 2015
        page.check("input[name=nprjSrc][value=rex]")
        expect(page.locator("#dlg")).to_contain_text("189 Länder")
        # the mode chosen for EXIOBASE (a file) stays; the years are offered for the download
        expect(page.locator("input[name=exioMode][value=file]")).to_be_checked()
        expect(page.locator("select[data-np=rex_year]")).to_have_count(0)
        page.check("input[name=exioMode][value=download]")
        expect(page.locator("#dlg")).to_contain_text("Herunterladen von Zenodo")
        expect(page.locator("select[data-np=rex_year] option")).to_have_count(10)
        expect(page.locator("select[data-np=rex_year]")).to_have_value("2015")
        page.check("input[name=exioMode][value=file]")
        expect(page.locator("#dlg")).to_contain_text("Datei Year_2015_RMRIO.zip oder ausgepackter Ordner")
    finally:
        page.click("#dlg [data-act=dlg-close]")
        shutil.rmtree(copy.parent, ignore_errors=True)


def test_11f_hestia_only_with_bafu_2026(page):
    """HESTIA's crops build on BAFU 2026: in a project without it (the test project has BAFU 2025) the dialog shows
    HESTIA switched off, with the reason."""
    page.click("#rail [data-k=start]")
    page.click("[data-act=add-db]")
    try:
        expect(page.locator("input[name=nprjSrc][value=hestia]")).to_be_disabled()
        expect(page.locator("label.npsrc", has_text="HESTIA")).to_contain_text("Braucht BAFU 2026 oder ein ecoinvent")
    finally:
        page.click("#dlg [data-act=dlg-close]")


def test_12_local_fonts_and_no_external_requests(page):
    """The bundled IBM Plex is used, and in all the tests above the page asked nothing from the internet."""
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.fonts.check('14px \"IBM Plex Sans\"') && document.fonts.check('14px \"IBM Plex Mono\"')")
    assert [f for f in page.evaluate("[...document.fonts].filter(f => f.status === 'loaded').map(f => f.family)")]
    assert page.external == [], page.external
