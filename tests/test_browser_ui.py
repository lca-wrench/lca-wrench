"""Browser tests for the layout and the feedback of the UI: phones and narrow windows, the header between phone and
desktop, error notes, the loading line, one calculation per click, the delete dialog.

Same test server and project as test_browser.py (port 8795, `lca-wrench-test`). The module makes its own example model
through the API and removes it at the end. Skip with LCA_WRENCH_SKIP_BROWSER=1 (check.sh --no-browser).
"""

import json
import os
import urllib.parse
import urllib.request

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

import browser_support  # noqa: E402
from test_browser import URL, server  # noqa: E402, F401  (the server fixture of the other browser tests)

pytestmark = pytest.mark.skipif(os.environ.get("LCA_WRENCH_SKIP_BROWSER") == "1", reason="browser tests skipped (LCA_WRENCH_SKIP_BROWSER=1)")

VIEWS = ["start", "daten", "modell", "parameter", "rechnen", "ergebnis", "vergleich"]


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(f"{URL}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-LCA-Wrench": "1", "X-Lang": "de"})
    return json.load(urllib.request.urlopen(req, timeout=120))


@pytest.fixture(scope="module")
def example(server):  # noqa: F811
    """The example model (5 activities) and its calculation setup; removed again at the end."""
    r = post("/api/beispiel", {})
    yield r
    post("/api/setups/delete", {"name": r["setup"]})
    post("/api/models/db/delete", {"name": r["database"]})
    st = json.load(urllib.request.urlopen(f"{URL}/api/state"))
    assert not [d for d in st["databases"] if d["role"] == "model"]


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = browser_support.launch(p)
        b.devices = p.devices
        yield b
        b.close()


@pytest.fixture
def open_page(browser, example, request):
    """open_page(width) or open_page(device="iPhone 13"): the app in German, without the tour, no JavaScript errors."""
    made = []
    failed_before = request.session.testsfailed

    def make(width=1440, height=900, device=None):
        name = f"{request.node.name}-{device or width}"
        options = dict(browser.devices[device]) if device else {"viewport": {"width": width, "height": height}}
        ctx = browser_support.new_context(browser, name, **options)
        browser_support.preset_storage(ctx, URL, {"wb-lang": "de", "wb-tour": "done"})
        pg = ctx.new_page()
        pg.errors, pg.native = [], []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.on("dialog", lambda d: (pg.native.append(d.message), d.dismiss()))
        pg.set_default_timeout(60_000)
        pg.goto(URL)
        expect(pg.locator("#rail .nav")).to_have_count(7)
        made.append((ctx, pg))
        return pg

    yield make
    for ctx, pg in made:
        errors, native = pg.errors, pg.native
        browser_support.finish(ctx, request.session.testsfailed > failed_before)
        assert not errors, f"JavaScript-Fehler im Browser: {errors}"
        assert not native, f"Browser-Dialog statt eigenem Dialog: {native}"


def page_width(pg) -> int:
    return pg.evaluate("document.documentElement.scrollWidth")


def open_setup(pg, name):
    pg.click("#rail [data-k=rechnen]")
    pg.locator("[data-act=open-setup]", has_text=name).click()
    expect(pg.locator(".restbl")).to_be_visible()


def open_result(pg, name):
    open_setup(pg, name)
    pg.locator(".cellbtn").first.click()
    expect(pg.locator(".bars")).to_be_visible()


@pytest.mark.parametrize("width", [390, 360])
def test_phone_no_sideways_scrolling(open_page, example, width):
    """No view is wider than a phone; the header is compact and the row of views stays on top while scrolling."""
    pg = open_page(width, 800)
    for v in VIEWS:
        pg.click(f"#rail [data-k={v}]")
        expect(pg.locator(f"#rail [data-k={v}]")).to_have_attribute("aria-current", "page")
        pg.wait_for_timeout(300)
        assert page_width(pg) <= width, f"{v}: page {page_width(pg)} px wide at {width} px"
    # with content: an open activity, a calculation setup, a result
    pg.click("#rail [data-k=modell]")
    pg.locator("[data-act=open-proc]").first.click()
    expect(pg.locator(".kpi .big")).to_be_visible()
    assert page_width(pg) <= width
    open_result(pg, example["setup"])
    assert page_width(pg) <= width
    # the header is compact: its buttons in one row (a long label may wrap inside its button)
    tops = pg.evaluate("[...document.querySelectorAll('.topbtns .btn')].filter(b => !b.hidden).map(b => Math.round(b.getBoundingClientRect().top))")
    assert len(set(tops)) == 1, tops
    assert pg.evaluate("document.querySelector('.top').offsetHeight") < 220
    # the open view is in sight in its row, and the row stays at the top of the screen
    rail = pg.evaluate("""() => { const r = document.getElementById('rail').getBoundingClientRect(), c = document.querySelector('#rail [aria-current]').getBoundingClientRect();
        return { inside: c.left >= r.left - 1 && c.right <= r.right + 1 }; }""")
    assert rail["inside"]
    pg.evaluate("window.scrollTo(0, 1200)")
    pg.wait_for_timeout(200)
    assert abs(pg.evaluate("document.getElementById('railNav').getBoundingClientRect().top")) < 2


def test_list_goes_to_detail_on_phone_only(open_page):
    """On a phone the list stands above the detail: choosing an activity scrolls down to it. Not on a desktop."""
    pg = open_page(390, 800)
    pg.click("#rail [data-k=modell]")
    expect(pg.locator(".detail .empty")).to_contain_text("aus der Liste")
    pg.locator("[data-act=open-proc]").last.click()
    expect(pg.locator(".kpi .big")).to_be_visible()
    pg.wait_for_timeout(300)
    assert pg.evaluate("scrollY") > 100
    top = pg.evaluate("document.querySelector('.detail').getBoundingClientRect().top")
    assert 0 <= top < 120, top  # just below the row of views
    desk = open_page(1440, 900)
    desk.click("#rail [data-k=modell]")
    desk.locator("[data-act=open-proc]").last.click()
    expect(desk.locator(".kpi .big")).to_be_visible()
    assert desk.evaluate("scrollY") == 0


def test_error_note_red_announced_and_closable(open_page, example):
    pg = open_page(1280, 800)
    toast = pg.locator("#toast")
    # an error from the server: a model name that exists
    pg.click("#rail [data-k=modell]")
    pg.locator("[data-act=new-db]").first.click()
    pg.fill("#newDbName", example["database"])
    pg.press("#newDbName", "Enter")
    expect(toast).to_be_visible()
    expect(toast).to_contain_text("gibt es schon")
    expect(toast).to_have_class("toast err")
    expect(toast).to_have_attribute("role", "alert")
    assert pg.evaluate("getComputedStyle(document.getElementById('toast')).backgroundColor") == pg.evaluate(
        "(() => { const e = document.createElement('i'); e.style.color = 'var(--hot)'; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c; })()")
    pg.click("#toast .tclose")
    expect(toast).to_be_hidden()
    pg.click("[data-act=new-db-cancel]")
    # the server does not answer at all: a sentence instead of "Failed to fetch"
    pg.route("**/api/search*", lambda route: route.abort())
    pg.click("#rail [data-k=daten]")
    pg.fill("#q", "steel")
    pg.press("#q", "Enter")
    expect(toast).to_contain_text("LCA Wrench antwortet nicht")
    expect(toast).to_have_class("toast err")
    pg.unroute("**/api/search*")
    # a plain note is not an error
    pg.click("#rail [data-k=modell]")
    pg.locator("[data-act=open-proc]").first.click()
    pg.click("[data-act=dup-proc]")
    expect(toast).to_contain_text("dupliziert")
    expect(toast).to_have_class("toast")
    expect(toast).to_have_attribute("role", "status")
    pg.click("[data-act=del-proc]")  # the duplicate again
    expect(toast).to_contain_text("gelöscht")


def test_loading_line_and_one_calculation_per_click(open_page, example):
    """A slow calculation: the line at the top moves, the button says it works, the header does not move,
    and a second click does not start a second calculation."""
    pg = open_page(1280, 800)
    open_setup(pg, example["setup"])
    pg.evaluate("""() => { const f = window.fetch; window.nResults = 0;
        window.fetch = async (u, i) => { if (String(u).includes('/api/results')) { window.nResults++; await new Promise(r => setTimeout(r, 1500)); } return f(u, i); }; }""")
    left = pg.evaluate("document.getElementById('famSel').getBoundingClientRect().left")
    btn = pg.locator("[data-act=run-setup]")
    btn.click()
    btn.click()
    btn.dblclick()
    expect(btn).to_have_attribute("aria-busy", "true")
    expect(pg.locator("#busy")).to_contain_text("Rechne")
    assert pg.evaluate("getComputedStyle(document.getElementById('busy')).position") == "fixed"
    assert pg.evaluate("document.getElementById('famSel').getBoundingClientRect().left") == left
    expect(pg.locator("#busy")).to_have_text("", timeout=10_000)
    expect(pg.locator("[data-act=run-setup]")).not_to_have_attribute("aria-busy", "true")
    assert pg.evaluate("nResults") == 1


def test_result_leads_to_the_uncertainty_analysis(open_page, example):
    """Result, «Unsicherheit»: a product of the open calculation goes straight to its uncertainty card; another one
    (here: another amount) first goes into a calculation the user chooses, once, and that calculation opens there."""
    pg = open_page(1280, 800)
    open_result(pg, example["setup"])
    pg.click("[data-act=fu-uncertainty]")
    expect(pg.locator("#rail [data-k=rechnen]")).to_have_attribute("aria-current", "page")
    expect(pg.locator("#mcCard [data-act=mc-start]")).to_be_in_viewport()
    expect(pg.locator("#sensCard")).to_be_visible()

    open_result(pg, example["setup"])
    pg.locator("#fuAmt").fill("3")
    pg.locator("#fuAmt").dispatch_event("change")
    expect(pg.locator("#fuSetup")).to_have_count(0)  # no longer the calculation's product
    name = "Unsicherheit aus dem Ergebnis"
    try:
        pg.click("[data-act=fu-uncertainty]")
        expect(pg.locator("#dlgTitle")).to_have_text("In welcher Rechnung die Unsicherheit berechnen?")
        pg.fill("#chNew", name)
        pg.press("#chNew", "Enter")
        expect(pg.locator("#mcCard [data-act=mc-start]")).to_be_in_viewport()
        cs = json.load(urllib.request.urlopen(f"{URL}/api/setups/get?name={urllib.parse.quote(name)}"))
        assert [f["amount"] for f in cs["fus"]] == [3] and cs["methods"]
    finally:
        post("/api/setups/delete", {"name": name})

def test_result_tabs_one_row_on_phone(open_page, example):
    pg = open_page(390, 800)
    open_result(pg, example["setup"])
    tabs = pg.locator(".tabs")
    assert pg.evaluate("document.querySelector('.tabs').offsetHeight") < 60  # one row
    assert pg.evaluate("(e => e.scrollWidth > e.clientWidth)(document.querySelector('.tabs'))")  # scrolls sideways
    tabs.locator("[data-k=inventar]").click()
    expect(tabs.locator("[data-k=inventar]")).to_have_attribute("aria-selected", "true")
    # the inventory draws the page again once its rows are there: a click before that can hit the tab row it replaces
    # (WebKit on GitHub's macOS runner stayed on the inventory)
    expect(pg.locator("#invQ")).to_be_visible()
    inside = pg.evaluate("""() => { const r = document.querySelector('.tabs').getBoundingClientRect(), c = document.querySelector('.tabs [aria-selected=true]').getBoundingClientRect();
        return c.left >= r.left - 1 && c.right <= r.right + 1; }""")
    assert inside
    assert page_width(pg) <= 390
    # redrawing keeps the page where it is (only the tab row scrolls)
    tabs.locator("[data-k=beitraege]").click()
    expect(pg.locator(".bars")).to_be_visible()
    button = pg.locator("[data-act=contrib][data-k=act]")
    expect(button).to_be_visible()
    # the result has grown above it (the map, a second category): the click must not have to scroll to the button.
    # Brought into view in one step in the page: the tab draws the result twice (at once, then with the answer), and
    # an element held across steps can be gone by then ("not attached to the DOM", GitHub's Windows runner)
    pg.evaluate("document.querySelector('[data-act=contrib][data-k=act]').scrollIntoView({block: 'center'})")
    y = pg.evaluate("scrollY")
    assert y > 0
    button.click()
    pg.wait_for_timeout(300)
    assert pg.evaluate("scrollY") == y


@pytest.mark.parametrize("width", [1024, 1200, 1280, 1440])
def test_header_buttons_do_not_hang_on_a_second_line(open_page, width):
    """Between phone and desktop: the buttons sit at the right of the first row, the selectors are side by side."""
    pg = open_page(width, 800)
    r = pg.evaluate("""() => { const q = s => document.querySelector(s).getBoundingClientRect();
        return { btns: q('.topbtns'), brand: q('.brand'), sels: ['#projSel', '#famSel', '#methSel'].map(s => q(s).top) }; }""")
    assert r["btns"]["right"] > width - 40, r  # right-aligned
    assert r["btns"]["top"] < r["brand"]["bottom"], r  # in the first row, next to the name
    assert max(r["sels"]) - min(r["sels"]) < 2, r  # the selectors in one row
    assert page_width(pg) <= width


def test_no_zoom_into_fields_on_iphone(open_page, example):
    """iPhone Safari zooms into fields with text below 16 px; on touch screens they have 16 px, on a desktop not."""
    sizes = """() => [...document.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]), select, textarea')]
        .filter(e => e.offsetParent).map(e => parseFloat(getComputedStyle(e).fontSize))"""
    phone = open_page(device="iPhone 13")
    found = []
    for v in ["daten", "modell"]:
        phone.click(f"#rail [data-k={v}]")
        phone.wait_for_timeout(300)
        found += phone.evaluate(sizes)
    phone.locator("[data-act=open-proc]").first.click()
    expect(phone.locator(".kpi .big")).to_be_visible()
    found += phone.evaluate(sizes)
    assert len(found) > 10 and min(found) >= 16, found
    assert phone.evaluate("document.querySelector('meta[name=viewport]').content").find("user-scalable=no") < 0
    desk = open_page(1440, 900)
    desk.click("#rail [data-k=daten]")
    assert desk.evaluate("parseFloat(getComputedStyle(document.getElementById('q')).fontSize)") < 16


def test_delete_asks_in_own_dialog(open_page, example):
    """Deleting asks in the app's dialog: alertdialog with heading and text, focus on Cancel, Escape keeps it."""
    pg = open_page(1280, 800)
    open_setup(pg, example["setup"])
    pg.click("[data-act=del-setup]")
    dlg = pg.locator("#dlg")
    expect(dlg).to_be_visible()
    expect(dlg).to_have_attribute("role", "alertdialog")
    assert pg.evaluate("document.getElementById(document.getElementById('dlg').getAttribute('aria-labelledby')).textContent") == "Rechnung löschen"
    assert example["setup"] in pg.evaluate("document.getElementById(document.getElementById('dlg').getAttribute('aria-describedby')).textContent")
    assert pg.evaluate("document.activeElement.dataset.act") == "dlg-close"
    expect(dlg.locator("[data-act=confirm-ok]")).to_have_class("btn danger")
    pg.keyboard.press("Escape")
    expect(dlg).to_be_hidden()
    pg.click("[data-act=del-setup]")
    pg.keyboard.press("Enter")  # on Cancel
    expect(dlg).to_be_hidden()
    st = json.load(urllib.request.urlopen(f"{URL}/api/state"))
    assert example["setup"] in [c["name"] for c in st["setups"]]


def post_bytes(path: str, data: bytes) -> dict:
    req = urllib.request.Request(f"{URL}{path}", data=data, method="POST",
                                 headers={"Content-Type": "application/octet-stream", "X-LCA-Wrench": "1"})
    return json.load(urllib.request.urlopen(req, timeout=120))


@pytest.fixture
def stand_in_layer(server):  # noqa: F811
    """The stand-in regionalization layer of test_spatial (CH, DE and GR as small boxes), loaded in the test server for
    the result map; removed again at the end."""
    from test_spatial import description_xlsx, shapefile_zip

    post_bytes("/api/regional/layer?name=shapes.zip", shapefile_zip())
    post_bytes("/api/regional/layer?name=description.xlsx", description_xlsx())
    yield
    post("/api/regional/layer/unload", {})


def test_map_colour_scale_and_hot_spots(open_page, example, stand_in_layer):
    """Result → Map: countries without borders; the colour scale (logarithmic with its range, linear, by rank) and the
    highlight of the hot spots recolour the map and are kept in the browser; a hot spot too small to see gets a ring."""
    pg = open_page(1280, 900)
    # the scale itself (mapscale.js), with numbers whose result is known
    r = pg.evaluate("""async () => { const m = await import('/static/js/mapscale.js');
        const v = [100, 10, 1, 0.1, 0.001, 0, -5];
        const log = m.makeScale(v, { scale: 'log', decades: 2 }), lin = m.makeScale(v, { scale: 'lin' }), rank = m.makeScale(v, { scale: 'rank' });
        return { log: v.map(log.t), loglo: log.lo, lin: v.map(lin.t), rank: v.map(rank.t), bounds: rank.bounds,
                 hot: [m.isHot(10, 100, 0.05), m.isHot(4, 100, 0.05), m.isHot(-6, 100, 0.05), m.isHot(0, 100, 0), m.isHot(1e-9, 100, 0)],
                 clean: [m.clean({ scale: 'x', decades: 99, hot: 0.3 }), m.clean(null), m.clean({ scale: 'rank', decades: '2', hot: 0.01 })],
                 box: m.bbox('M10 20L14 20L14 23ZM12 21L12 22Z'), ring: [m.needsRing([0, 0, 15, 3]), m.needsRing([0, 0, 16, 3])] }; }""")
    assert r["log"] == [1, 0.5, 0, 0, 0, 0, pytest.approx(0.3495, abs=1e-4)] and r["loglo"] == 1
    assert r["lin"] == [1, 0.1, 0.01, pytest.approx(0.001), pytest.approx(1e-5), 0, 0.05]
    assert r["bounds"] == [0.1, 1, 5, 10] and r["rank"] == [1, 1, 0.6, 0.4, 0.2, 0.2, 0.8]  # 6 values in 5 steps
    assert r["hot"] == [True, False, True, False, True]
    assert r["clean"] == [{"scale": "log", "decades": 8, "hot": 0}, {"scale": "log", "decades": 4, "hot": 0},
                          {"scale": "rank", "decades": 2, "hot": 0.01}]
    assert r["box"] == [10, 20, 14, 23] and r["ring"] == [True, False]

    open_result(pg, example["setup"])
    pg.locator(".tabs [data-k=karte]").click()
    expect(pg.locator(".rmap path[data-c]")).to_have_count(3)  # CH, DE, GR
    colour = """() => Object.fromEntries([...document.querySelectorAll('.rmap path[data-c]')].map(p => [p.dataset.c, p.style.fill]))"""
    # no borders: each country is outlined in its own colour
    assert pg.evaluate("[...document.querySelectorAll('.rmap path[data-c]')].every(p => p.style.stroke === p.style.fill)")
    filled = pg.evaluate(colour)
    assert "--hot" in filled["CH"]  # the example model and its background are in Switzerland
    expect(pg.locator("[data-act=mapscale][data-k=log]")).to_have_attribute("aria-pressed", "true")
    expect(pg.locator("#mapDecOut")).to_have_text("4 Zehnerpotenzen")
    expect(pg.locator(".hotring")).to_have_count(0)

    # highlight from 0.1 %: Switzerland is a hot spot, too small to see on the world map, so it gets a ring
    pg.locator("#mapHot").fill("1")
    expect(pg.locator("#mapHotOut")).to_have_text("ab 0.1 % der Wirkung")
    expect(pg.locator("#mapHotNote")).to_contain_text("ab 0.1 % der Wirkung")
    expect(pg.locator(".hotring")).not_to_have_count(0)
    assert pg.locator(".hotring title").first.text_content().startswith("Schweiz:")  # the country names in German
    # the range of the logarithmic scale recolours in place
    pg.locator("#mapDec").fill("1")
    expect(pg.locator("#mapDecOut")).to_have_text("1 Zehnerpotenz")
    assert pg.evaluate(colour)["CH"] == filled["CH"]  # the largest country keeps the full colour
    # linear: no range; by rank: five steps in the legend
    pg.click("[data-act=mapscale][data-k=lin]")
    expect(pg.locator("#mapDec")).to_have_count(0)
    pg.click("[data-act=mapscale][data-k=rank]")
    expect(pg.locator("#mapLegend .classes span")).not_to_have_count(0)
    assert pg.evaluate("[...document.querySelectorAll('.rmap path[data-c]')].every(p => p.style.stroke === p.style.fill)")
    # kept in the browser: drawn again the same way
    assert json.loads(pg.evaluate("localStorage.getItem('wb-map')")) == {"scale": "rank", "decades": 1, "hot": 0.001}
    pg.reload()
    open_result(pg, example["setup"])
    pg.locator(".tabs [data-k=karte]").click()
    expect(pg.locator("[data-act=mapscale][data-k=rank]")).to_have_attribute("aria-pressed", "true")
    expect(pg.locator("#mapHotOut")).to_have_text("ab 0.1 % der Wirkung")
