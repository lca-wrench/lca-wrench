"""Browser test of the Brightway folder on Start (folder.js): choosing another folder, a drive that goes away and comes
back, a new folder. An own server on empty folders (test_folder.server); needs no data."""

import os

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

import browser_support  # noqa: E402
from test_folder import server  # noqa: E402, F401
from lca_wrench import folder  # noqa: E402

pytestmark = pytest.mark.skipif(os.environ.get("LCA_WRENCH_SKIP_BROWSER") == "1", reason="browser tests skipped (LCA_WRENCH_SKIP_BROWSER=1)")


def test_choose_folder_on_start(server, tmp_path, request):  # noqa: F811
    server.wait()
    url = f"http://127.0.0.1:{server.port}"
    server.call("/api/project/new", {"name": "Anfang"})
    drive = tmp_path / "drive"
    (drive / "photos").mkdir(parents=True)
    failed_before = request.session.testsfailed
    with sync_playwright() as p:
        browser = browser_support.launch(p)
        ctx = browser_support.new_context(browser, "test_browser_folder", viewport={"width": 1280, "height": 900})
        browser_support.preset_storage(ctx, url, {"wb-lang": "de", "wb-tour": "done", "wb-compare": '[{"project":"Anfang","id":"1","amount":1}]'})
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.set_default_timeout(60_000)
        pg.goto(url)
        line, dialog = pg.locator(".folderline .fpath"), pg.locator("#dlg")
        expect(line).to_have_text(server.first)

        # look for a folder by its path, go into it; a new Brightway folder there
        pg.click("[data-act=folder-open]")
        expect(dialog).to_contain_text("1 Projekt")
        pg.fill("#folderPath", str(tmp_path / "nowhere"))
        pg.press("#folderPath", "Enter")
        expect(dialog.locator(".plerr")).to_contain_text("gibt es nicht")
        pg.fill("#folderPath", str(tmp_path))
        pg.press("#folderPath", "Enter")
        pg.locator("#folderList [data-act=folder-go]", has_text="drive").click()
        expect(pg.locator("#folderPath")).to_have_value(str(drive))
        expect(pg.locator("#folderList")).to_contain_text("photos")
        pg.click("[data-act=folder-new]")
        expect(dialog).to_contain_text("startet neu")
        # the page comes back by itself, in the new folder; what was in Compare belonged to the other one
        new = drive / "Brightway3"
        expect(line).to_have_text(str(new))
        expect(dialog).not_to_be_visible()
        assert folder.count(str(new)) == 0
        assert pg.evaluate("localStorage.getItem('wb-compare')") == "[]"

        # the drive goes: the page says so by itself, and nothing is made in its place
        if os.name != "nt":  # Windows does not let go of a folder in use
            drive.rename(tmp_path / "unplugged")
            expect(pg.locator("#folderGone")).to_contain_text(str(new))
            pg.click("#folderGone [data-act=folder-use]")
            expect(dialog.locator(".plerr")).to_contain_text("Ist die Festplatte verbunden?")
            assert not drive.exists()
            pg.keyboard.press("Escape")
            (tmp_path / "unplugged").rename(drive)
            pg.click("#folderGone [data-act=folder-use]")
            expect(line).to_have_text(str(new))

        # back to the first one, from the folders used before
        pg.click("[data-act=folder-open]")
        dialog.locator(".odrow", has_text=server.first).locator("[data-act=folder-use]").click()
        expect(line).to_have_text(server.first)
        expect(pg.locator("#projSel")).to_have_value("Anfang")
        browser_support.finish(ctx, request.session.testsfailed > failed_before)
        browser.close()
    assert not errors, f"JavaScript-Fehler im Browser: {errors}"
