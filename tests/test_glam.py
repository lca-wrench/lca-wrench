"""GLAM toxicity methods with factors by freshwater type (glam.py, regional.py), on stand-in workbooks.

GLAM's researcher workbooks are not public, so the tests write a public and a researcher workbook of GLAM's shape
with made-up numbers for cadmium(II) and one organic substance, and flows of their own whose codes are the "EF 3.1
UUIDs" of the public workbook. The expected factors are worked out here: GLAM's public factor of a compartment is the
mean of the researcher's factors of the compartments behind it (air, unspecified: urban and rural air), so the factor
of a freshwater type is the same mean of that type's factors.
"""

import io
import uuid

import bw2calc as bc
import bw2data as bd
import openpyxl
import pytest
from fastapi.testclient import TestClient

from conftest import TEST_PROJECT
from lca_wrench import analysis, glam, models, regional
from lca_wrench.api import app

FLOWS_DB, MODEL_DB = "zz-glam-flows", "zz-glam-model"
CAT = "EQ Ecotoxicity-FR"
CD = "22537-48-0"
U_WATER, U_AIR, U_ORG = (str(uuid.uuid5(uuid.NAMESPACE_URL, f"lca-wrench-test-glam-{n}")) for n in ("cd-w", "cd-a", "org"))
# researcher factors (midpoint, PAF.m3.d/kg): average and by type
RES = {"Emission to cont. freshwater": {"": 8.0, "neutral": 8.2, "alkaline": 6.0, "acidic": 18.0},
       "Emission to urban air": {"": 4.0, "neutral": 4.1, "alkaline": 3.0, "acidic": 9.0},
       "Emission to cont. rural air": {"": 6.0, "neutral": 6.2, "alkaline": 4.4, "acidic": 13.0}}
NAMES = {"neutral": "world neutral, medium hardness & DOC", "alkaline": "alkaline, high/medium DOC",
         "acidic": "acidic, low hardness & DOC"}


def workbook(sheets: dict[str, list[list]]) -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = "LCIAMethods"
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def public_xlsx() -> bytes:
    head = ["FLOW_uuid", "FLOW_name", "FLOW_casnumber", "LCIAMethod_location", "LCIAMethod_location_name",
            "LCIAMethod_location_ISO2", "CF", "Unit", "FLOW_class0", "FLOW_class1", "FLOW_class2", "Scenario",
            "LCIAMethod_type", "LCIAMethod_name"]
    row = lambda u, name, cas, cf, c1, c2: [u, name, cas, "GLO", "Global", "GLO", cf, "PAF.m3.d/kg", "Emissions", c1, c2,  # noqa: E731
                                            None, "Midpoint", CAT]
    return workbook({"CF_GLAM_midpoint": [head,
                                          row(U_WATER, "cadmium (ii)", "0" + CD, "8.0000E+00", "Emissions to water", "Emissions to fresh water"),
                                          row(U_AIR, "cadmium (ii)", "0" + CD, 5.0, "Emissions to air", "Emissions to air, unspecified"),
                                          row(U_ORG, "some organic", "0000071-43-2", 1.5, "Emissions to water", "Emissions to fresh water"),
                                          row(None, "new substance", "123-45-6", 9.0, "Emissions to water", "Emissions to fresh water")]})


def researcher_xlsx() -> bytes:
    head = ["FLOW_name_org", "FLOW_casnumber", "LCIAMethod_location", "LCIAMethod_location_name", "CF", "Unit",
            "FLOW_class0", "FLOW_class1", "Scenario", "LCIAMethod_type", "LCIAMethod_name"]
    rows = [head]
    for comp, by in RES.items():
        for t, v in by.items():
            c1 = comp if not t else f"{comp} - to {NAMES[t]} water"
            rows.append(["Cd(II)", CD, "GLO", "Global", v, "PAF.m3.d/kg", "Emissions", c1, None, "Midpoint", CAT])
    rows.append(["benzene", "71-43-2", "GLO", "Global", 1.5, "PAF.m3.d/kg", "Emissions", "Emission to cont. freshwater",
                 None, "Midpoint", CAT])
    return workbook({"CF_GLAM_researcher_midpoint": rows})


@pytest.fixture
def flows():
    """Flows of their own, coded by the stand-in EF 3.1 UUIDs; afterwards the workbooks and methods are removed."""
    bd.projects.set_current(TEST_PROJECT)
    if FLOWS_DB in bd.databases:
        del bd.databases[FLOWS_DB]
    bd.Database(FLOWS_DB).write({
        (FLOWS_DB, U_WATER): {"name": "Cadmium II", "categories": ("water", "surface water"), "unit": "kilogram", "type": "emission"},
        (FLOWS_DB, U_AIR): {"name": "Cadmium II", "categories": ("air",), "unit": "kilogram", "type": "emission"},
        (FLOWS_DB, U_ORG): {"name": "Benzene", "categories": ("water", "surface water"), "unit": "kilogram", "type": "emission"},
    })
    yield {k: bd.get_node(database=FLOWS_DB, code=k).id for k in (U_WATER, U_AIR, U_ORG)}
    bd.projects.set_current(TEST_PROJECT)
    for e in glam.files():
        glam.unload(e["id"])
    for m in [m for m in bd.methods if m and m[0] == glam.FAMILY]:
        bd.Method(m).deregister()
    if MODEL_DB in bd.databases:
        models.delete_database(MODEL_DB)
    if FLOWS_DB in bd.databases:
        del bd.databases[FLOWS_DB]


METHOD = (glam.FAMILY, CAT, "Midpoint")


def test_read_and_write_methods(flows):
    pub, res = glam.read(public_xlsx()), glam.read(researcher_xlsx())
    assert pub["kind"] == "public" and pub["category"] == CAT and len(pub["methods"]["Midpoint||PAF.m3.d/kg"]) == 3
    assert res["kind"] == "researcher" and list(res["factors"]["Midpoint||PAF.m3.d/kg"]) == [CD]  # benzene: no types
    glam.store(pub, "GLAM_EQ_FW_Ecotoxicity.xlsx")
    stale = (glam.FAMILY, CAT, "Midpoint (PAF.m3.d/kg)")  # the name of an earlier load: replaced, not kept beside
    bd.Method(stale).register(unit="PAF.m3.d/kg")
    bd.Method(stale).write([(flows[U_ORG], 1.0)])
    w = glam.write_methods()
    assert w["methods"] == [list(METHOD)] and w["flows"] == 3 and w["typed"] == 0
    assert stale not in bd.methods
    rows = bd.Method(METHOD).load()
    assert sorted((r[0], r[1]) for r in rows) == sorted([(flows[U_WATER], 8.0), (flows[U_AIR], 5.0), (flows[U_ORG], 1.5)])
    glam.store(res, "GLAM_researcher_EQ_FW_Ecotoxicity.xlsx")
    w = glam.write_methods()
    assert w["typed"] == 2
    typed = {(r[0], r[2][1]): r[1] for r in bd.Method(METHOD).load() if len(r) == 3}
    assert typed[(flows[U_WATER], "acidic")] == pytest.approx(18.0) and typed[(flows[U_WATER], "neutral")] == pytest.approx(8.2)
    # air, unspecified: GLAM's mean of urban and rural air, with the type's factors
    assert typed[(flows[U_AIR], "alkaline")] == pytest.approx((3.0 + 4.4) / 2)
    assert typed[(flows[U_AIR], "acidic")] == pytest.approx((9.0 + 13.0) / 2)
    T = regional.table(METHOD)
    assert T.units(classes=True) == {"freshwater": 6} and not T.units()


def test_processes_by_freshwater_type(flows):
    glam.store(glam.read(public_xlsx()), "public.xlsx")
    glam.store(glam.read(researcher_xlsx()), "researcher.xlsx")
    glam.write_methods()
    models.create_database(MODEL_DB)

    def proc(name, water=None):
        p = int(models.create_process(MODEL_DB, name, "kilogram", "CH"))
        models.add_exchange(p, flows[U_WATER], 1.0)
        models.add_exchange(p, flows[U_AIR], 1.0)
        models.add_exchange(p, flows[U_ORG], 1.0)
        if water:
            models.update_process(p, {"lca_wrench_freshwater": water})
        return p

    cases = {proc("no type"): 8.0 + 5.0 + 1.5, proc("acidic", "acidic"): 18.0 + 11.0 + 1.5,
             proc("alkaline", "Alkaline"): 6.0 + 3.7 + 1.5}
    S = models.system()
    for p, want in cases.items():
        assert S.score({p: 1.0}, METHOD) == pytest.approx(want, rel=1e-12), bd.get_node(id=p)["name"]
    # bw2calc knows nothing of the types: GLAM's average for every process
    acidic = list(cases)[1]
    lca = bc.LCA({bd.get_node(id=acidic): 1.0}, METHOD)
    lca.lci()
    lca.lcia()
    assert lca.score == pytest.approx(14.5, rel=1e-12)
    loc = analysis.by_location(S, METHOD, S.supply({acidic: 1.0}))
    assert loc["by_location"][0]["how"] == "class"
    with pytest.raises(ValueError):
        models.update_process(acidic, {"lca_wrench_freshwater": "brackish"})
    models.update_process(acidic, {"lca_wrench_freshwater": ""})  # no type: the average again
    assert models.system().score({acidic: 1.0}, METHOD) == pytest.approx(14.5, rel=1e-12)


def test_api(flows):
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.post("/api/glam/load?name=GLAM_EQ_FW_Ecotoxicity.xlsx", content=public_xlsx())
    assert r.status_code == 200 and r.json()["written"]["methods"] == [list(METHOD)]
    assert r.json()["state"]["glam"]["methods"] == 1
    r = c.post("/api/glam/load?name=researcher.xlsx", content=researcher_xlsx())
    assert r.status_code == 200 and r.json()["written"]["typed"] == 2
    assert c.post("/api/glam/load?name=x.xlsx", content=workbook({"Other": [["a"]]})).status_code == 400
    ids = [f["id"] for f in r.json()["glam"]["files"]]
    assert c.post("/api/glam/unload", json={"name": ids[0]}).status_code == 200
    assert len(c.post("/api/glam/write").json()["glam"]["files"]) == 1
