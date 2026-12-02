"""Open data downloaded on request (opendata.py), without the network: each file is served from a stand-in.

Sources of stand-in files replace the catalogue, with the checksums of those files computed here: Scherer et al.'s
land use tables of test_units.py and GLAM's public workbook of test_glam.py. A file that is not the published one
(another checksum or size) loads nothing. The real catalogue is checked for its form: the sources, their licence,
the ones to get by hand.
"""

import hashlib
import time

import bw2data as bd
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import glam, opendata, registry, unit_tables
from lca_wrench.api import app
from test_glam import METHOD as GLAM_METHOD
from test_glam import flows, public_xlsx  # noqa: F401 - the fixture
from test_units import cleanup, scherer_csvs  # noqa: F401 - the fixture


def served(monkeypatch, files: dict[str, bytes]) -> list[str]:
    """Serve each file at its URL, in two chunks; the URLs asked for, in order."""
    asked = []

    def chunks(url):
        asked.append(url)
        data = files[url]
        yield data[: len(data) // 2]
        yield data[len(data) // 2:]

    monkeypatch.setattr(opendata, "_chunks", chunks)
    return asked


def stand_in(sid: str, kind: str, files: dict[str, bytes], wrong=()) -> opendata.Source:
    """A source of these files; those in `wrong` with a published checksum that is not theirs."""
    return opendata.Source(sid, "stand-in", "test", "10.0/test", "CC BY 4.0", kind, tuple(
        opendata.File(name, f"https://example.invalid/{name}", len(data),
                      "md5:" + hashlib.md5(data + (b"!" if name in wrong else b"")).hexdigest())
        for name, data in files.items()))


def scherer(tmp_path) -> dict[str, bytes]:
    eco, glo = scherer_csvs(tmp_path)
    return {"CF_domain.csv": eco.read_bytes(), "CF_domain_global.csv": glo.read_bytes()}


def test_download_and_load_land_use(tmp_path, cleanup, monkeypatch):  # noqa: F811
    bd.projects.set_current(TEST_PROJECT)
    files = scherer(tmp_path)
    src = stand_in("landuse", "units", files)
    asked = served(monkeypatch, {f.url: files[f.name] for f in src.files})
    monkeypatch.setattr(opendata, "SOURCES", (src,))
    job = opendata.Job(src.id, total=sum(f.size for f in src.files))
    opendata.run(job, src)
    assert job.state == "fertig", job.error
    assert job.done == job.total and asked == [f.url for f in src.files]
    assert len(job.result["written"]["methods"]) == 4  # Scherer et al.'s four methods, in the open project
    assert not list(opendata.downloads().glob("*"))  # the downloaded files are gone, what was read is kept
    assert registry.load()["opendata"]["landuse"]["files"] == ["CF_domain.csv", "CF_domain_global.csv"]
    cat = opendata.catalogue()
    assert [(s["id"], s["loaded"], bool(s["downloaded"])) for s in cat["sources"]] == [("landuse", True, True)]


def test_a_file_not_as_published_loads_nothing(tmp_path, cleanup, monkeypatch):  # noqa: F811
    bd.projects.set_current(TEST_PROJECT)
    files = scherer(tmp_path)
    src = stand_in("landuse", "units", files, wrong={"CF_domain_global.csv"})
    served(monkeypatch, {f.url: files[f.name] for f in src.files})
    job = opendata.Job(src.id)
    opendata.run(job, src)
    assert job.state == "fehler" and "CF_domain_global.csv" in job.error and "Prüfsumme" in job.error
    assert not unit_tables.files() and not list(opendata.downloads().glob("*"))


def test_glam_workbooks(flows, monkeypatch):  # noqa: F811
    """GLAM's workbooks one after the other; one that cannot be read is left out, the others count."""
    files = {"GLAM_EQ_FW_Ecotoxicity.xlsx": public_xlsx(), "GLAM_broken.xlsx": b"not a workbook"}
    src = stand_in("glam", "glam", files)
    served(monkeypatch, {f.url: files[f.name] for f in src.files})
    job = opendata.Job(src.id)
    opendata.run(job, src)
    assert job.state == "fertig", job.error
    assert job.result["categories"] == [glam.read(public_xlsx())["category"]]
    assert [x["file"] for x in job.result["skipped"]] == ["GLAM_broken.xlsx"]
    assert GLAM_METHOD in bd.methods


def test_catalogue_and_api(cleanup, monkeypatch):  # noqa: F811
    bd.projects.set_current(TEST_PROJECT)
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-LCA-Wrench": "1"})
    cat = c.get("/api/opendata").json()
    assert [s["id"] for s in cat["sources"]] == ["layer", "pm", "landuse", "glam", "sitedata"]
    assert all(s["licence"] == "CC BY 4.0" and s["size"] > 0 and (s["doi"] or s["url"]) for s in cat["sources"])
    assert {m["id"] for m in cat["manual"]} == {"aware", "jrc", "glam-researcher"}
    # every file of the real catalogue with its published size and checksum, from the repository named
    for src in opendata.SOURCES:
        for f in src.files:
            assert f.size > 0 and f.checksum.split(":")[0] in ("sha256", "md5")
            assert f.url.startswith(("https://zenodo.org/api/records/", "https://data.mendeley.com/public-files/",
                                     "https://github.com/stephan-pfister/lca-wrench-site-data/releases/download/"))
    assert c.post("/api/opendata/download", json={"name": "nothing"}).status_code == 404
    # a download in its thread, followed by its state: an empty answer is not the published file
    monkeypatch.setattr(opendata, "_chunks", lambda url: iter(()))
    job = c.post("/api/opendata/download", json={"name": "landuse"}).json()["job"]
    assert job["source"] == "landuse" and job["total"] == 3308286 + 16764
    for _ in range(200):
        job = c.get("/api/opendata/status").json()["job"]
        if job["state"] != "läuft":
            break
        time.sleep(0.05)
    assert job["state"] == "fehler" and "0 statt 3308286 Bytes" in job["error"]
    assert not unit_tables.files()
