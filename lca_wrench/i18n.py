"""Language of the texts the server sends to the UI: English (default) or German.

German texts are the keys (the app was written in German): `_("Projekt «{name}» gibt es nicht.", name=n)` gives the
English translation, or the German text when the request asked for German (header X-Lang: de, set per request in
api.py). LCA_WRENCH_LANG=de makes German the default of the server. A text without translation stays German. Texts that are stored and shown later (undo history, model errors, job phases) are kept
as `msg(...)` and rendered with `render` when they are read, so they follow the language of the reader.
"""

from __future__ import annotations

import contextvars
import os

DEFAULT = "de" if os.environ.get("LCA_WRENCH_LANG") == "de" else "en"
LANG: contextvars.ContextVar[str] = contextvars.ContextVar("lca_wrench_lang", default=DEFAULT)


def _(de: str, **kw) -> str:
    text = EN.get(de, de) if LANG.get() == "en" else de
    return text.format(**kw) if kw else text


def msg(de: str, **kw) -> tuple:
    """A text to render later; hashable, so lists of them can be de-duplicated."""
    return (de, tuple(kw.items()))


def render(m) -> str:
    """A stored text: plain string (older entries) or (template, params) as from `msg` or read back from JSON."""
    if isinstance(m, (list, tuple)) and len(m) == 2 and isinstance(m[0], str):
        return _(m[0], **dict(m[1] or {}))
    return str(m)


def q(name) -> str:
    """A name in quotes of the current language."""
    return f"“{name}”" if LANG.get() == "en" else f"«{name}»"


EN = {
    # api
    "Nur lokal erreichbar.": "Only reachable from this computer.",
    "Nicht gefunden.": "Not found.",
    # Brightway folder (folder.py)
    "Der Brightway-Ordner «{path}» ist nicht erreichbar. Ist die Festplatte verbunden?":
        "The Brightway folder “{path}” cannot be reached. Is the drive connected?",
    "Bitte den ganzen Pfad des Ordners angeben, z.B. {example}.": "Please give the full path of the folder, e.g. {example}.",
    "LCA Wrench darf den Ordner «{path}» nicht lesen.": "LCA Wrench may not read the folder “{path}”.",
    "Den Ordner «{path}» gibt es nicht. Ist die Festplatte verbunden?":
        "The folder “{path}” does not exist. Is the drive connected?",
    "«{name}» ist ein einzelnes Projekt. Wähle den Ordner darüber: {path}":
        "“{name}” is a single project. Choose the folder above it: {path}",
    "Die Projekte liegen eine Ebene tiefer. Wähle diesen Ordner: {path}":
        "The projects are one level further down. Choose this folder: {path}",
    "In «{path}» liegt kein Brightway-Ordner: Die Datei projects.db fehlt. Beim Kopieren gehört der ganze Ordner "
    "«Brightway3» dazu, nicht nur einzelne Projekte.":
        "“{path}” is not a Brightway folder: the file projects.db is missing. When copying, take the whole folder "
        "“Brightway3”, not only single projects.",
    "Die Projektliste in «{path}» (projects.db) lässt sich nicht lesen.":
        "The list of projects in “{path}” (projects.db) cannot be read.",
    "In «{path}» kann LCA Wrench nicht schreiben. Brightway braucht das auch zum Lesen von Projekten. Festplatten im "
    "Windows-Format NTFS sind auf dem Mac schreibgeschützt.":
        "LCA Wrench cannot write to “{path}”. Brightway needs to, even to read projects. Drives in the Windows format "
        "NTFS are read-only on a Mac.",
    "In «{path}» liegen schon Brightway-Projekte.": "“{path}” already holds Brightway projects.",
    "«{path}» gibt es schon.": "“{path}” already exists.",
    "Brightway kann den Ordner «{path}» nicht öffnen: {error}": "Brightway cannot open the folder “{path}”: {error}",
    "Auf diesem Server ist der Brightway-Ordner fest.": "On this server the Brightway folder is fixed.",
    "LCA Wrench wechselt den Ordner schon.": "LCA Wrench is already changing the folder.",
    "LCA Wrench arbeitet schon in diesem Ordner.": "LCA Wrench already works in this folder.",
    "Es läuft ein Download. Bitte warten, bis er fertig ist.": "A download is running. Please wait until it has finished.",
    "Es läuft eine Monte-Carlo-Rechnung. Bitte warten, bis sie fertig ist.":
        "A Monte Carlo run is under way. Please wait until it has finished.",
    "Diese Wirkungsmethode gibt es in diesem Projekt nicht.": "This impact assessment method does not exist in this project.",
    # example
    "Das Beispiel braucht die Datenbank BAFU-2025-v2 in diesem Projekt.": "The example needs the database BAFU-2025-v2 in this project.",
    "Beispiel «{name}» angelegt": "Example “{name}” created",
    # engine
    "«{name}» hat keinen Referenzfluss (Produktion).": "“{name}” has no reference flow (production exchange).",
    "{n} Austausch(e) verweisen auf Prozesse, die es nicht mehr gibt.": "{n} exchange(s) point to activities that no longer exist.",
    "Ein Input verweist auf «{name}», das in keiner geladenen Datenbank liegt.": "An input points to “{name}”, which is not in any loaded database.",
    "Das Modell hat {n} Prozesse, aber {m} Produkte. Jeder Prozess braucht genau ein Referenzprodukt.":
        "The model has {n} activities but {m} products. Every activity needs exactly one reference product.",
    "Das Modell ist nicht lösbar: Die Produktionsmengen heben sich gegenseitig auf (singuläre Matrix).":
        "The model cannot be solved: the production amounts cancel each other out (singular matrix).",
    "Prozess {id} ist in diesem Projekt nicht berechenbar.": "Activity {id} cannot be calculated in this project.",
    "«{name}» hat mehrere Produkte. Wähle eines davon.": "“{name}” has several products. Choose one of them.",
    "«{name}» hat nur ein Produkt: eine Allokation ist nicht nötig.": "“{name}” has only one product: no allocation is needed.",
    "Eine Allokation von «{name}» nach «{strategy}» geht nicht: nicht alle Produkte haben diese Eigenschaft.":
        "“{name}” cannot be allocated by “{strategy}”: not all of its products have this property.",
    "Eine Allokation von «{name}» nach «{strategy}» geht nicht: die Werte ergeben zusammen null.":
        "“{name}” cannot be allocated by “{strategy}”: the values add up to zero.",
    "Allokation von «{name}» geändert": "Allocation of “{name}” changed",
    "Mehrere Produkte gibt es in Modellen im Format des Activity Browser 3. Lege dafür ein Modell mit mehreren Produkten "
    "pro Prozess an und kopiere den Prozess hinein.":
        "Several products exist in models in the format of the Activity Browser 3. Create a model with several products "
        "per activity for this and copy the activity into it.",
    "«{name}» hat mehrere Produkte: kopiere eines davon.": "“{name}” has several products: copy one of them.",
    "Inputs gehören zum Prozess, nicht zum Produkt: öffne den Prozess.":
        "Inputs belong to the activity, not to the product: open the activity.",
    "«{name}» hat mehrere Produkte: wähle eines davon als Input.": "“{name}” has several products: choose one of them as input.",
    "Die Menge eines Produkts kann nicht null sein.": "The amount of a product cannot be zero.",
    "Produkt «{product}» zu «{name}» hinzugefügt": "Product “{product}” added to “{name}”",
    "Das ist kein Produkt.": "This is not a product.",
    "Ein Prozess braucht mindestens ein Produkt.": "An activity needs at least one product.",
    "Dieses Produkt wird noch verwendet von {names}. Entferne dort zuerst den Input.":
        "This product is still used by {names}. Remove the input there first.",
    "Produkt «{product}» aus «{name}» entfernt": "Product “{product}” removed from “{name}”",
    "«{label}» von «{product}» geändert": "“{label}” of “{product}” changed",
    "Bitte einen Namen für die Eigenschaft eingeben (nicht «equal» oder «manual»).":
        "Please enter a name for the property (not “equal” or “manual”).",
    "Eigenschaft «{label}» für die Produkte von «{name}»": "Property “{label}” for the products of “{name}”",
    "Nach «{label}» wird gerade alloziert. Wähle zuerst eine andere Allokation.":
        "The allocation uses “{label}” now. Choose another allocation first.",
    "Eigenschaft «{label}» der Produkte von «{name}» entfernt": "Property “{label}” removed from the products of “{name}”",
    "«{name}» im Format des Activity Browser 3 gespeichert (mehrere Produkte pro Prozess)":
        "“{name}” stored in the format of the Activity Browser 3 (several products per activity)",
    "«{name}» hat mehrere oder fremde Referenzflüsse und lässt sich so nicht umstellen.":
        "“{name}” has several or foreign reference flows and cannot be converted like this.",
    "Für Modelle im Format des Activity Browser 3 (mehrere Produkte pro Prozess) geht das noch nicht.":
        "This does not work yet for models in the format of the Activity Browser 3 (several products per activity).",
    "Allokationen vergleichen geht für eigene Modelle; Hintergrunddaten sind schon alloziert.":
        "Comparing allocations works for own models; background data are already allocated.",
    "Die Allokationsfaktoren von «{name}» ergeben zusammen {total} statt 1.":
        "The allocation factors of “{name}” add up to {total} instead of 1.",
    # excel
    "Die Datei ist leer.": "The file is empty.",
    "Die Datei ist zu gross (höchstens 25 MB).": "The file is too large (25 MB at most).",
    "Das ist keine Excel-Datei (.xlsx).": "This is not an Excel file (.xlsx).",
    "Die Excel-Datei lässt sich nicht lesen (erwartet wird das Format von bw2io / Activity Browser): {error}":
        "The Excel file cannot be read (expected is the bw2io / Activity Browser format): {error}",
    "{n} Austausch(e) lassen sich keinem Datensatz im Projekt zuordnen, zum Beispiel: {shown}. Das Modell wurde nicht importiert.":
        "{n} exchange(s) cannot be linked to any dataset in the project, for example: {shown}. The model was not imported.",
    "{n} Austausch(e) passen auf mehrere Datensätze im Projekt (gleicher Name, gleiche Einheit, gleicher Ort, "
    "z. B. bei Prozessen mit mehreren Produkten), zum Beispiel: {shown}. Das Modell wurde nicht importiert.":
        "{n} exchange(s) match several datasets in the project (same name, unit and location, e.g. multi-output "
        "activities), for example: {shown}. The model was not imported.",
    "Die Parameter in der Datei lassen sich nicht berechnen: {error} Das Modell wurde nicht importiert.":
        "The parameters in the file cannot be calculated: {error} The model was not imported.",
    # uncertainty
    "Die Anzahl Ziehungen muss zwischen {lo} und {hi} liegen.": "The number of iterations must be between {lo} and {hi}.",
    "Für dieses Produkt gibt es keine Daten mit Unsicherheit.": "There is no data with uncertainty for this product.",
    "Schritt 1 von 2: Streuung der Daten messen und die wichtigsten Kandidaten auswählen":
        "Step 1 of 2: measuring the spread of the data and selecting the most important candidates",
    "Abgebrochen.": "Cancelled.",
    "Bitte den Schlüssel für die Szenariodaten von premise angeben.": "Please enter the key for the scenario data of premise.",
    "Bitte die Datenbank der Stoffflüsse wählen, mit der EXIOBASE verknüpft wird.": "Please choose the database of elementary flows EXIOBASE is linked to.",
    "Bitte ein oder mehrere Jahre zwischen 2005 und 2100 angeben.": "Please enter one or more years between 2005 and 2100.",
    "Bitte eine Version und ein Jahr von EXIOBASE wählen, oder eine Datei angeben.": "Please choose a version and a year of EXIOBASE, or give a file.",
    "Bitte eine ecoinvent-Datenbank des Projekts als Ausgangspunkt wählen.": "Please choose an ecoinvent database of the project as the starting point.",
    "Bitte genau eine Hintergrund-Datenbank wählen.": "Please choose exactly one background database.",
    "Bitte mindestens eine Hintergrund-Datenbank wählen.": "Please choose at least one background database.",
    "Datenbanken lassen sich nur dem offenen Projekt hinzufügen.": "Databases can only be added to the open project.",
    "Die Gegenprobe mit bw2calc": "The cross-check with bw2calc",
    "Die Unsicherheitsrechnung": "The uncertainty analysis",
    "EXIOBASE herunterladen (Zenodo, 0.6 bis 1 GB) …": "Downloading EXIOBASE (Zenodo, 0.6 to 1 GB) …",
    "EXIOBASE lesen (mehrere Minuten) …": "Reading EXIOBASE (several minutes) …",
    "Für premise fehlt das Installationswerkzeug uv. Installiere LCA Wrench neu (Installationsskript), dann ist es dabei.": "premise needs the installer tool uv, which is missing. Install LCA Wrench again (installation script) to get it.",
    "Szenario anwenden: Strom, Stahl, Zement, Treibstoffe, Verkehr … (10 bis 40 Minuten)": "Applying the scenario: electricity, steel, cement, fuels, transport … (10 to 40 minutes)",
    "Szenario-Datenbanken schreiben …": "Writing the scenario databases …",
    "Unbekannte Wahl für die Hintergrunddaten.": "Unknown choice of background data.",
    "Unbekannter Pfad «{p}».": "Unknown pathway «{p}».",
    "Die Liste der Datenbanken von «{name}» (databases.json) ist beschädigt, die Daten selbst sind unversehrt. "
    "Reparieren mit: python -m lca_wrench.repair \"{name}\" --write (im Ordner von LCA Wrench, mit dessen Python).":
        "The list of databases of «{name}» (databases.json) is damaged; the data themselves are intact. Repair with: "
        "python -m lca_wrench.repair \"{name}\" --write (in the LCA Wrench folder, with its Python).",
    "Die Szenariodatei {f} gibt es im Archiv von premise bei Zenodo nicht. Bitte ein anderes Modell oder einen anderen Pfad wählen.":
        "The scenario file {f} is not in premise's archive on Zenodo. Please choose another model or pathway.",
    "Für {m} gibt es den Pfad «{p}» im Archiv von premise {v} nicht. Vorhanden: {list}.":
        "premise {v} has no pathway «{p}» for {m} in its archive. Available: {list}.",
    "Unbekanntes Modell «{m}».": "Unknown model «{m}».",
    "Wirkungsmethoden um die EXIOBASE-Flüsse ergänzen …": "Adding the EXIOBASE flows to the impact methods …",
    "premise einrichten: eigene Python-Umgebung mit premise (einmalig, etwa 1 GB) …": "Setting up premise: its own Python environment (once, about 1 GB) …",
    "premise ist noch nicht eingerichtet.": "premise is not set up yet.",
    "premise liess sich nicht starten. Einzelheiten in lca-wrench.log.": "premise could not be started. Details in lca-wrench.log.",
    "premise-Umgebung aktualisieren ({what}) …": "Updating premise's environment ({what}) …",
    "Die premise-Umgebung liess sich nicht aktualisieren: {e}": "premise's environment could not be updated: {e}",
    "premise starten und ecoinvent lesen (mehrere Minuten) …": "Starting premise and reading ecoinvent (several minutes) …",
    "premise {v} kann ecoinvent {ei} nicht verarbeiten (nur {ok}).": "premise {v} cannot process ecoinvent {ei} (only {ok}).",
    "{what} rechnet mit den Verknüpfungen, wie sie gespeichert sind. Die Modelle beziehen hier {n} Inputs aus einem anderen Hintergrund ({dbs}); wähle unter Start die Hintergrunddaten, mit denen die Modelle verknüpft sind, oder verschiebe die Modelle dorthin.": "{what} uses the links as they are stored. Here the models take {n} inputs from another background ({dbs}); under Start, choose the background data the models are linked to, or move the models there.",
    "Schritt 2 von 2: {n} Ziehungen mit {k} verfolgten Datenwerten": "Step 2 of 2: {n} iterations tracking {k} data values",
    "Für die Unsicherheitsrechnung braucht es mindestens ein Produkt und eine Methode.":
        "The uncertainty analysis needs at least one product and one method.",
    "Diese Unsicherheitsrechnung gibt es nicht (mehr).": "This uncertainty analysis does not exist (any more).",
    # models
    "«{name}» ist eine Hintergrund-Datenbank und bleibt unverändert. Kopiere den Prozess in ein eigenes Modell, um ihn zu ändern.":
        "“{name}” is a background database and stays unchanged. Copy the activity into your own model to change it.",
    "Bitte einen Namen eingeben.": "Please enter a name.",
    "Eine Datenbank «{name}» gibt es schon.": "A database “{name}” already exists.",
    "Modell «{name}» importiert": "Model “{name}” imported",
    "«{name}» wird noch von {n} Prozess(en) in anderen Datenbanken verwendet.": "“{name}” is still used by {n} activity(-ies) in other databases.",
    "Prozess «{name}» angelegt": "Activity “{name}” created",
    "«{name}» in «{database}» kopiert": "“{name}” copied into “{database}”",
    "«{name}» umbenannt oder beschrieben": "“{name}” renamed or described",
    "Dieser Prozess wird noch verwendet von {names}. Entferne dort zuerst den Input.":
        "This activity is still used by {names}. Remove the input there first.",
    "Prozess «{name}» gelöscht": "Activity “{name}” deleted",
    "Unbekannte Art von Austausch.": "Unknown exchange type.",
    "«{input}» zu «{name}» hinzugefügt": "“{input}” added to “{name}”",
    "Diese Art lässt sich hier nicht ändern.": "This type cannot be changed here.",
    "«{input}» in «{name}»: {old} → {new}": "“{input}” in “{name}”: {old} → {new}",
    "Den Referenzfluss kann man nicht entfernen, nur seine Menge ändern.": "The reference flow cannot be removed, only its amount changed.",
    "«{input}» aus «{name}» entfernt": "“{input}” removed from “{name}”",
    "Die Menge muss eine Zahl sein.": "The amount must be a number.",
    "GSD² muss grösser als 1 sein, z.B. 1.5.": "GSD² must be greater than 1, e.g. 1.5.",
    "Die Pedigree-Werte müssen ganze Zahlen von 1 bis 5 sein.": "The pedigree scores must be whole numbers from 1 to 5.",
    "Die Basisunsicherheit (GSD²) muss mindestens 1 sein.": "The basic uncertainty (GSD²) must be at least 1.",
    "Lauter 1 und eine Basisunsicherheit von 1 ergeben keine Streuung.":
        "All scores 1 and a basic uncertainty of 1 give no spread.",
    "Eine Lognormalverteilung braucht eine Menge, die nicht null ist.": "A lognormal distribution needs an amount that is not zero.",
    "Die Standardabweichung muss grösser als 0 sein.": "The standard deviation must be greater than 0.",
    "Das Minimum muss kleiner als das Maximum sein.": "The minimum must be smaller than the maximum.",
    "Die Menge muss zwischen Minimum und Maximum liegen.": "The amount must lie between minimum and maximum.",
    "Unbekannte Verteilung.": "Unknown distribution.",
    "Bitte für die Verteilung Zahlen eingeben.": "Please enter numbers for the distribution.",
    "Der Referenzfluss hat keine Unsicherheit.": "The reference flow has no uncertainty.",
    "Unsicherheit von «{input}» in «{name}»": "Uncertainty of “{input}” in “{name}”",
    "Es gibt nichts rückgängig zu machen.": "There is nothing to undo.",
    "Diesen Schritt gibt es nicht.": "This step does not exist.",
    # service
    "Projekt «{name}» gibt es nicht.": "There is no project “{name}”.",
    "{base} – Arbeitskopie": "{base} – working copy",
    "{base} – Arbeitskopie {n}": "{base} – working copy {n}",
    "Dieses Projekt ist ein Original und bleibt unverändert. Lege zuerst eine Arbeitskopie an oder kopiere den Prozess in ein eigenes Modell.":
        "This project is an original and stays unchanged. Create a working copy first, or copy the activity into your own model.",
    "Diese Änderung gibt es nicht.": "This change does not exist.",
    "Methode fehlt in diesem Projekt": "Method missing in this project",
    "Projekt im älteren Format von Brightway 2": "Project in the older Brightway 2 format",
    "Das Projekt «{name}» hat das ältere Format von Brightway 2 (Activity Browser 2). LCA Wrench öffnet "
    "es nicht direkt, sonst könnte der Activity Browser 2 es danach nicht mehr lesen. Lege eine Kopie an.":
        "The project “{name}” has the older Brightway 2 format (Activity Browser 2). LCA Wrench does not open it "
        "directly, otherwise the Activity Browser 2 could no longer read it afterwards. Create a copy.",
    "Das Projekt «{name}» hat schon das Format von LCA Wrench und braucht keine Kopie.":
        "The project “{name}” already has the LCA Wrench format and needs no copy.",
    "{base} (LCA Wrench)": "{base} (LCA Wrench)",
    "{base} (LCA Wrench {n})": "{base} (LCA Wrench {n})",
    "Der Ordner für die Kopie gibt es schon: {path}": "The folder for the copy already exists: {path}",
    "Nicht berechenbar": "Cannot be calculated",
    "«Warum anders?» gibt es nur in einer Arbeitskopie: dort wird mit dem Original verglichen.":
        "“Why different?” only exists in a working copy: it compares with the original.",
    # parameters
    "Formel «{formula}» ist nicht lesbar: {error}": "Formula “{formula}” cannot be read: {error}",
    "Formel «{formula}»: unbekannter Name {names}": "Formula “{formula}”: unknown name {names}",
    "Formel «{formula}» ergibt keine Zahl.": "Formula “{formula}” does not give a number.",
    "Projekt": "Project",
    "Modell «{name}»": "Model “{name}”",
    "Prozess-Parameter": "Activity parameters",
    "{where}: {error}": "{where}: {error}",
    "{where}, Parameter «{name}»: {error}": "{where}, parameter “{name}”: {error}",
    "Parameter «{name}» ({where}) = {value}": "Parameter “{name}” ({where}) = {value}",
    "Parameter «{name}» ({where}) gelöscht": "Parameter “{name}” ({where}) deleted",
    "Formel für «{input}» in «{name}»: {formula}": "Formula for “{input}” in “{name}”: {formula}",
    "Formel für «{input}» in «{name}» entfernt": "Formula for “{input}” in “{name}” removed",
    "Bitte einen Wert oder eine Formel eingeben.": "Please enter a value or a formula.",
    "«{name}» geht nicht als Name: nur Buchstaben, Ziffern und _, nicht mit einer Ziffer beginnen, kein reserviertes Wort (wie «sin» oder «pi»).":
        "“{name}” cannot be a name: only letters, digits and _, not starting with a digit, no reserved word (like “sin” or “pi”).",
    "Parameter gibt es hier nur für eigene Modelle.": "Here parameters exist only for your own models.",
    "Den Parameter «{name}» gibt es nicht.": "There is no parameter “{name}”.",
    "Den Namen «{name}» gibt es hier schon.": "The name “{name}” already exists here.",
    "«{name}» wird noch gebraucht: {error}": "“{name}” is still needed: {error}",
    "Der Referenzfluss bekommt keine Formel.": "The reference flow gets no formula.",
    "Das ist eine Zahl, keine Formel. Zahlen bitte direkt als Menge eingeben.": "This is a number, not a formula. Please enter numbers directly as the amount.",
    "Diese Menge kommt aus der Formel «{formula}». Ändere die Formel oder entferne sie.":
        "This amount comes from the formula “{formula}”. Change the formula or remove it.",
    # versions
    "Der Versionsvergleich geht für Hintergrunddaten (z.B. ecoinvent), nicht für eigene Modelle.":
        "The version comparison works for background data (e.g. ecoinvent), not for your own models.",
    "Die Methode fehlt im Projekt «{name}».": "The method is missing in the project “{name}”.",
    "«{name}» ({location}) gibt es in «{database}» nicht eindeutig.": "“{name}” ({location}) does not exist exactly once in “{database}”.",
    "Wähle eine andere Datenbank oder ein anderes Projekt als Vergleich.": "Choose another database or another project to compare with.",
    "Die Datenbank «{name}» gibt es in diesem Projekt nicht.": "The database “{name}” does not exist in this project.",
    "Der Preis muss grösser als 0 sein.": "The price must be greater than 0.",
    "Das Gegenstück gibt es in «{name}» nicht mehr. Rechne den Vergleich neu.": "The counterpart no longer exists in “{name}”. Run the comparison again.",
    "Diesen Vergleich gibt es nicht mehr. Bitte neu vergleichen.": "This comparison no longer exists. Please compare again.",
    # setups
    "Die Rechnung «{name}» gibt es nicht.": "There is no calculation setup “{name}”.",
    "Bitte der Rechnung einen Namen geben.": "Please give the calculation setup a name.",
    "Eine Rechnung «{name}» gibt es schon.": "A calculation setup “{name}” already exists.",
    # units
    "Stück": "unit",
    # projects, protection, undo
    "Brightway baut «{name}» beim ersten Öffnen um (alle Rechendaten neu). Lege lieber eine Testkopie an oder bestätige das Öffnen des Originals.": "Brightway converts “{name}” when it is first opened (all calculation data anew). Better make a test copy, or confirm opening the original.",
    "Brightway baut «{name}» beim ersten Öffnen um. Öffne es zuerst oben in der Projektauswahl.": "Brightway converts “{name}” when it is first opened. Open it first in the project choice at the top.",
    "«{name}» wurde nicht in LCA Wrench angelegt (z.B. im Activity Browser). Damit dort nichts verloren geht, ändert LCA Wrench sie nur in einer Kopie des Projekts: oben in der Projektauswahl eine Testkopie anlegen.": "“{name}” was not made in LCA Wrench (e.g. in the Activity Browser). So that nothing gets lost there, LCA Wrench changes it only in a copy of the project: make a test copy in the project choice at the top.",
    "«{label}» lässt sich nicht rückgängig machen: die Daten wurden inzwischen anders geändert (z.B. im Activity Browser). Der Verlauf ist geleert, damit kein alter Schritt diese Änderung überschreibt.": "“{label}” cannot be undone: the data has been changed differently in the meantime (e.g. in the Activity Browser). The history is cleared so that no old step overwrites that change.",
    "Datenbanken, die nicht in LCA Wrench angelegt wurden, verwenden Parameter dieses Projekts. Damit dort nichts verloren geht, ändert LCA Wrench Projekt-Parameter nur in einer Kopie des Projekts: oben in der Projektauswahl eine Testkopie anlegen.": "Databases not made in LCA Wrench use parameters of this project. So that nothing gets lost there, LCA Wrench changes project parameters only in a copy of the project: make a test copy in the project choice at the top.",
    "Bitte zuerst oben ein Projekt wählen.": "Please choose a project at the top first.",
    # bafu2026
    "Für den Import von BAFU 2026 fehlt das Paket sentier-brightway. Installiere LCA Wrench neu (Installationsskript), dann ist es dabei.": "The package sentier-brightway, needed to import BAFU 2026, is missing. Install LCA Wrench again (install script), then it is included.",
    "Die Daten für BAFU 2026 liessen sich nicht laden (github.com). Internetverbindung prüfen und nochmals versuchen. Details: {error}": "The data for BAFU 2026 could not be downloaded (github.com). Check the internet connection and try again. Details: {error}",
    "Der Import von BAFU 2026 ist fehlgeschlagen: {error}": "The import of BAFU 2026 failed: {error}",
    # new projects, ecoinvent
    "Das Projekt «{name}» hat schon Daten von BAFU 2026.": "The project “{name}” already has data from BAFU 2026.",
    "Anmeldung bei ecoinvent fehlgeschlagen. Benutzername und Passwort prüfen.": "Login at ecoinvent failed. Check user name and password.",
    "Anmeldung oder Download bei ecoinvent fehlgeschlagen: {error}": "Login or download at ecoinvent failed: {error}",
    "BAFU 2026 laden und schreiben (etwa eine Minute) …": "Loading and writing BAFU 2026 (about a minute) …",
    "Bei ecoinvent anmelden …": "Logging in at ecoinvent …",
    "Bitte Benutzername und Passwort von ecoinvent angeben.": "Please enter your ecoinvent user name and password.",
    "Bitte den Pfad zur ecoSpold02-Datei von ecoinvent angeben.": "Please enter the path to the ecoSpold02 file from ecoinvent.",
    "Bitte einen Projektnamen angeben (höchstens 100 Zeichen).": "Please enter a project name (at most 100 characters).",
    "Das Projekt «{name}» gibt es schon.": "The project “{name}” already exists.",
    "Das Projekt «{name}» hat schon Daten. Importiert wird nur in ein neues oder leeres Projekt; wähle einen anderen Namen.": "The project “{name}” already has data. Imports go only into a new or empty project; choose another name.",
    "Datei nicht gefunden: {path}": "File not found: {path}",
    "Datei oder Ordner nicht gefunden: {path}": "File or folder not found: {path}",
    "Bitte die zip-Datei wählen (EXIOBASE: IOT_….zip, REX: Year_….zip), oder den Pfad des ausgepackten Ordners "
    "eingeben.": "Please choose the zip file (EXIOBASE: IOT_….zip, REX: Year_….zip), or type the path of the unpacked "
                 "folder.",
    "«{name}» ist keine zip-Datei.": "“{name}” is not a zip file.",
    "Für REX fehlt das Paket h5py. Installiere LCA Wrench neu (Installationsskript), dann ist es dabei.":
        "REX needs the package h5py. Install LCA Wrench again (installation script), then it is there.",
    "REX braucht beim Import etwa 3 GB Arbeitsspeicher; dieser Computer hat {n} GB.":
        "REX needs about 3 GB of memory during the import; this computer has {n} GB.",
    "Bitte ein Jahr von REX wählen, oder eine Datei angeben.": "Please choose a year of REX, or give a file.",
    "Unbekannte Datenbank der Stoffflüsse: {name}": "Unknown database of elementary flows: {name}",
    "Diese Installation von bw2io enthält die Methoden von ecoinvent nicht ({file}).":
        "This installation of bw2io does not contain ecoinvent's methods ({file}).",
    "Unbekannte Methodenfamilie: {name}": "Unknown method family: {name}",
    "REX braucht beim Import etwa {need} GB freien Speicherplatz; frei sind {free} GB.":
        "REX needs about {need} GB of free disk space during the import; {free} GB are free.",
    "REX herunterladen (Zenodo, 4.9 GB, 5 bis 20 Minuten) …": "Downloading REX (Zenodo, 4.9 GB, 5 to 20 minutes) …",
    "REX auspacken (5.6 GB) …": "Unpacking REX (5.6 GB) …",
    "REX lesen: die Tabelle mit 30'807 Sektoren (etwa eine Minute) …":
        "Reading REX: the table of 30,807 sectors (about a minute) …",
    "Fussabdrücke aller Sektoren berechnen (1 bis 2 Minuten) …": "Calculating the footprints of all sectors (1 to 2 minutes) …",
    "Die wichtigsten Inputs jedes Sektors bestimmen (etwa eine Minute) …":
        "Finding the main inputs of every sector (about a minute) …",
    "REX-Datenbank schreiben …": "Writing the REX database …",
    "REX-Methoden schreiben, Klimamethoden um die REX-Flüsse ergänzen …":
        "Writing the REX methods, adding the REX flows to the climate methods …",
    # HESTIA's crops on BAFU 2026 (hestia.py, imports.py, api.py)
    "HESTIA lesen und die Verknüpfungen prüfen …": "Reading HESTIA and checking its links …",
    "HESTIA schreiben: {n} Datensätze …": "Writing HESTIA: {n} datasets …",
    "Die Datei «{name}» lässt sich nicht lesen: {error}": "The file “{name}” cannot be read: {error}",
    "Die Datei «{name}» ist zu gross (entpackt mehr als {n} GB).":
        "The file “{name}” is too large (more than {n} GB unpacked).",
    "«{name}» ist keine vorbereitete HESTIA-Datei ({detail}). Erwartet sind die Datensätze einer Datenbank «hestia…» im "
    "Schreibformat von Brightway, unter «Datenbank|Code».":
        "“{name}” is not a prepared HESTIA file ({detail}). Expected are the datasets of a database “hestia…” in "
        "Brightway’s write format, under “database|code”.",
    "HESTIA baut auf BAFU 2026 auf: die Datensätze nehmen ihre Inputs aus bafu-2026, und ihre Emissionen sind Flüsse von "
    "ef-3.1-biosphere. Diesem Projekt fehlt {missing}. Füge HESTIA einem Projekt mit BAFU 2026 hinzu (Neues Projekt → "
    "BAFU 2026 mit EF 3.1).":
        "HESTIA builds on BAFU 2026: its datasets take their inputs from bafu-2026, and their emissions are flows of "
        "ef-3.1-biosphere. This project lacks {missing}. Add HESTIA to a project with BAFU 2026 (New project → BAFU 2026 "
        "with EF 3.1).",
    "Die Datei verweist auf Datenbanken, die dieses Projekt nicht hat: {names}.":
        "The file links to databases this project does not have: {names}.",
    "{n} Verknüpfungen der Datei passen nicht zu diesem Projekt, zum Beispiel {examples}. Die Datei wurde für eine andere "
    "Fassung von BAFU 2026 vorbereitet, oder die Datenbanken des Projekts wurden geändert. Es wurde nichts geschrieben.":
        "{n} links of the file do not fit this project, for example {examples}. The file was prepared for another "
        "version of BAFU 2026, or the project’s databases were changed. Nothing was written.",
    "{n} Verknüpfungen mit «{target}» passen nicht zu diesem Projekt, zum Beispiel {examples}. Die "
    "Verknüpfungstabelle nennt Datensätze und Flüsse, die das «{target}» dieses Projekts nicht hat (anders importiert "
    "oder geändert). Es wurde nichts geschrieben.":
        "{n} links to “{target}” do not fit this project, for example {examples}. The link table names datasets and "
        "flows that this project’s “{target}” does not have (imported differently, or changed). Nothing was written.",
    "fehlt": "missing",
    "kein Elementarfluss": "not an elementary flow",
    "kein Prozess": "not a process",
    "im Projekt {field} {value}": "{field} {value} in the project",
    "Bitte die vorbereitete HESTIA-Datei wählen oder ihren Pfad eingeben (….json.gz).":
        "Please choose the prepared HESTIA file or type its path (….json.gz).",
    "Bitte die vorbereitete HESTIA-Datei wählen (….json.gz).": "Please choose the prepared HESTIA file (….json.gz).",
    "Die vorbereitete Datei von HESTIA herunterladen ({mb} MB) …": "Downloading HESTIA’s prepared file ({mb} MB) …",
    "«{name}» ist weder gzip noch JSON.": "“{name}” is neither gzip nor JSON.",
    "LCA Wrench hat keine Verknüpfung von HESTIA mit «{target}».": "LCA Wrench has no link table from HESTIA to “{target}”.",
    "Diese Fassung von HESTIA gibt es nicht: {name}.": "There is no such variant of HESTIA: {name}.",
    "Diesem Projekt fehlt {missing}, worauf die Verknüpfung zeigt.": "This project lacks {missing}, which the links point to.",
    "Die Verknüpfung mit «{target}» gilt für die vorbereitete Datei, für die sie gemacht wurde (nach ihrer Prüfsumme); "
    "«{name}» ist eine andere Datei.":
        "The links to “{target}” are for the prepared file they were made for (by its checksum); “{name}” is another "
        "file.",
    "Die Verknüpfung mit «{target}» kennt den Input {code} für {place} nicht.":
        "The links to “{target}” do not know the input {code} for {place}.",
    "Die Verknüpfung mit «{target}» kennt die Datenbank «{name}» nicht.":
        "The links to “{target}” do not know the database “{name}”.",
    "Datenbank schreiben (mehrere Minuten) …": "Writing the database (several minutes) …",
    "Datensätze lesen und verknüpfen (mehrere Minuten) …": "Reading and linking the datasets (several minutes) …",
    "Diesen Auftrag gibt es nicht (mehr).": "This job does not exist (any more).",
    "Es läuft schon ein Import. Bitte warten, bis er fertig ist.": "An import is already running. Please wait until it is done.",
    "Für den Import von ecoinvent fehlt das Paket ecoinvent_interface. Installiere LCA Wrench neu (Installationsskript), dann ist es dabei.": "The package ecoinvent_interface, needed to import ecoinvent, is missing. Install LCA Wrench again (install script), then it is included.",
    "In «{name}» fehlen die Ordner datasets und MasterData. Gebraucht wird die Datei ecoSpold02 von ecoinvent.org (z.B. «ecoinvent 3.10_cutoff_ecoSpold02.7z»).": "“{name}” lacks the folders datasets and MasterData. Needed is the ecoSpold02 file from ecoinvent.org (e.g. “ecoinvent 3.10_cutoff_ecoSpold02.7z”).",
    "In «{name}» ist keine LCIA-Datei (.xlsx).": "“{name}” holds no LCIA file (.xlsx).",
    "Projekt öffnen und die Rechnung vorbereiten …": "Opening the project and preparing the calculation …",
    "Unbekannte Datenquelle.": "Unknown data source.",
    "Unbekannte ecoinvent-Version «{v}» (erwartet z.B. 3.10).": "Unknown ecoinvent version “{v}” (expected e.g. 3.10).",
    "Unbekanntes Dateiformat: {name} (erwartet .7z, .zip oder einen Ordner).": "Unknown file format: {name} (expected .7z, .zip or a folder).",
    "Unbekanntes Systemmodell «{m}».": "Unknown system model “{m}”.",
    "Vorbereiten …": "Preparing …",
    "Wirkungsmethoden laden und zuordnen …": "Loading and matching the impact methods …",
    "ecoinvent herunterladen (beim ersten Mal ca. 1 GB, danach aus dem Zwischenspeicher) …": "Downloading ecoinvent (about 1 GB the first time, then from the cache) …",
    "ecoinvent ist nicht erreichbar. Internetverbindung prüfen.": "ecoinvent cannot be reached. Check the internet connection.",
    "ecoinvent-Daten auspacken …": "Unpacking the ecoinvent data …",
    "«{name}» ist ein Projekt des Activity Browsers 2. Importiere in ein neues Projekt.": "“{name}” is a project of the Activity Browser 2. Import into a new project.",
    # BAFU <-> ecoinvent
    "Die Datei ist kein JSON: {error}": "The file is not JSON: {error}",
    "In der Datei fehlen die Einträge «replace» (Format randonneur, wie in sentier-mappings).": "The file lacks the “replace” entries (randonneur format, as in sentier-mappings).",
    "Die Datei enthält keine Zuordnung nach «{name}».": "The file holds no matches into “{name}”.",
    "Im Projekt «{name}» gibt es keine passende Methode. Wähle sie bei «Methode dort».": "The project “{name}” has no matching method. Choose it under “Method there”.",
    # a model moved to another background database (relink.py)
    "«{name}» liegt im Projekt «{project}». Ein Modell lässt sich nur auf eine Hintergrund-Datenbank dieses Projekts "
    "verschieben: füge sie unter Start bei «Datenbank hinzufügen» hinzu und vergleiche hier mit ihr.":
        "“{name}” is in the project “{project}”. A model can only be moved to a background database of this project: "
        "add it under Start with “Add a database” and compare with it here.",
    "«{name}» hat Prozesse mit mehreren Produkten (Format des Activity Browser 3). Solche Modelle lassen sich noch nicht "
    "auf eine andere Hintergrund-Datenbank verschieben.":
        "“{name}” has activities with several products (format of the Activity Browser 3). Such models cannot be moved "
        "to another background database yet.",
    "«{name}» hat Parameter. Modelle mit Parametern lassen sich noch nicht auf eine andere Hintergrund-Datenbank "
    "verschieben.":
        "“{name}” has parameters. Models with parameters cannot be moved to another background database yet.",
    "Es gibt nichts zu verschieben: kein Input hat in «{name}» ein sicheres oder bestätigtes Gegenstück. Bestätige "
    "zuerst die Vorschläge.":
        "There is nothing to move: no input has a sure or confirmed counterpart in “{name}”. Confirm the suggestions "
        "first.",
    "Modell «{name}» auf «{target}» verschoben: «{new}»": "Model “{name}” moved to “{target}”: “{new}”",
    "Datenbank «{name}» auf «{target}» verschoben: «{new}»": "Database “{name}” moved to “{target}”: “{new}”",
    # example model (names in the UI language when it is made)
    "Vereinfachtes Lehrbeispiel von LCA Wrench mit geschätzten Mengen. Kein validierter Datensatz.": "Simplified teaching example of LCA Wrench with estimated amounts. Not a validated dataset.",
    "Beispiel – E-Bike": "Example – e-bike",
    "Beispiel – E-Bike ({n})": "Example – e-bike ({n})",
    "Rahmen, Aluminium": "Frame, aluminium",
    "Akku 500 Wh": "Battery 500 Wh",
    "Antrieb, Nabenmotor": "Drive, hub motor",
    "E-Bike, montiert": "E-bike, assembled",
    "Fahrt mit dem E-Bike": "Ride on the e-bike",
    "Beispiel – pro Kilometer": "Example – per kilometre",
    "Beispiel – pro Kilometer ({name})": "Example – per kilometre ({name})",
    # overview, export, regions
    "Alle Kategorien": "All categories",
    "Beiträge nach Prozess": "Contributions by activity",
    "Beiträge nach Stoff": "Contributions by flow",
    "Bitte einen Ort angeben, z.B. DE oder France.": "Please give a location, e.g. DE or France.",
    "Datenbank": "Database",
    "Einheit": "Unit",
    "Ergebnis": "Result",
    "Inventar": "Inventory",
    "Kategorie": "Category",
    "Kompartiment": "Compartment",
    "Lang": "Long",
    "Menge": "Amount",
    "Methode": "Method",
    "Ort": "Location",
    "Produkt": "Product",
    "Prozess": "Activity",
    "Stofffluss": "Flow",
    "Teil": "Section",
    "Wert": "Value",
    "Übrige": "Rest",
    "«{name}» hat Parameter. Modelle mit Parametern lassen sich noch nicht in eine andere Region verschieben; ändere den Strom dort von Hand.": "“{name}” has parameters. Models with parameters cannot be moved to another region yet; change the electricity there by hand.",
    "«{name}» ist kein Modell.": "“{name}” is not a model.",
    # removing a scenario, EXIOBASE, REX or HESTIA (service.remove_background)
    "«{name}» wurde nicht von LCA Wrench hinzugefügt (Szenario, EXIOBASE, REX oder HESTIA) und bleibt, wie sie ist.":
        "“{name}” was not added by LCA Wrench (scenario, EXIOBASE, REX or HESTIA) and stays as it is.",
    "Es läuft ein Import. Bitte warten, bis er fertig ist.": "An import is running. Please wait until it has finished.",
    "«{name}» liess sich nicht löschen. Einzelheiten in lca-wrench.log.": "“{name}” could not be deleted. Details in lca-wrench.log.",
    # factors: which flows a method assesses, completed factors (completion.py)
    "ja": "yes",
    "nein": "no",
    "ja, über Flusszuordnung": "yes, through the flow mapping",
    "ja, ergänzt": "yes, completed",
    "Charakterisiert": "Characterized",
    "Faktor": "Factor",
    "Gleichnamiger Fluss mit Faktor": "Flow of the same name with a factor",
    "Schätzung, falls gleich bewertet": "Estimate if assessed alike",
    "Ergänzte Faktoren": "Completed factors",
    "Übernommen von": "Taken from",
    # single scores (singlescore.py)
    "EF 3.1, normalisiert und gewichtet": "EF 3.1, normalized and weighted",
    "ReCiPe 2016 Endpoint ({p}), Punkte": "ReCiPe 2016 endpoint ({p}), points",
    "Ökologische Knappheit 2021, UBP gesamt": "Ecological Scarcity 2021, total UBP",
    "Diesen Einzelwert gibt es in diesem Projekt nicht.": "This single score does not exist in this project.",
    "Ohne {n} Kategorie(n), die in diesem Projekt fehlen: {names}.":
        "Without {n} category(ies) that this project lacks: {names}.",
    "Die Kategorien von «{area}» ergeben {part} statt {total}.": "The categories of “{area}” add up to {part} instead of {total}.",
    "Gewichtung {ws}: Menschliche Gesundheit {hh}, Ökosysteme {eq}, Ressourcen {res} (Panel von Eco-indicator 99, wie in SimaPro). Normalisierung: RIVM, ReCiPe 2016 v1.1, Welt 2010, pro Person.":
        "Weighting {ws}: human health {hh}, ecosystems {eq}, resources {res} (Eco-indicator 99 panel, as in SimaPro). Normalization: RIVM, ReCiPe 2016 v1.1, world 2010, per person.",
    "Die mineralischen Ressourcen machen fast die ganze Ressourcen-Normalisierung von RIVM aus (bitte prüfen).":
        "Mineral resources make up almost all of RIVM's resource normalization (please check).",
    "Die Kategorien ergeben {part} {unit}, die Methode «gesamt» {total} {unit}.": "The categories add up to {part} {unit}, the “total” method to {total} {unit}.",
    "EPS 2020d, monetarisiert gesamt": "EPS 2020d, monetized total",
    "{n} Kategorie(n) ohne Faktoren für die Elementarflüsse dieses Produkts: {names}. Die Methode ist auf einer anderen Liste von Elementarflüssen umgesetzt, und die Flusszuordnung deckt diese Wirkungen nicht ab. Sie zählen als 0, der Einzelwert ist also zu tief: besser einen Einzelwert auf der Flussliste des Produkts wählen.":
        "{n} category(ies) without factors for this product's elementary flows: {names}. The method is implemented on another list of elementary flows, and the flow mapping does not cover these impacts. They count as 0, so the single score is too low: better choose a single score on the product's flow list.",
    "Über die Flusszuordnung (ecoinvent ↔ EF 3.1) bewertet: {names}.": "Assessed through the flow mapping (ecoinvent ↔ EF 3.1): {names}.",
    "Menschliche Gesundheit": "Human health",
    "Ökosystemqualität": "Ecosystem quality",
    "Natürliche Ressourcen": "Natural resources",
    # factors by location (regional.py)
    "Beiträge nach Ort": "Contributions by location",
    "Land": "Country",
    "Effekt der Regionalisierung": "Regionalization effect",
    "Prozesse": "Activities",
    "Faktor des Orts": "Factor of the location",
    "Faktor des Landes": "Factor of the country",
    "Mittel der Länder": "Average of the countries",
    "normaler Faktor": "normal factor",
    # loading the JRC's EF 3.1 workbook (factor_files.py)
    "Das ist keine Excel-Datei, die sich lesen lässt ({error}).": "This is not an Excel file that can be read ({error}).",
    "In der Datei fehlt das Blatt «{sheet}». Erwartet wird die Excel-Datei der EF-3.1-Faktoren der JRC (EF-LCIAMethod_CF).":
        "The file has no sheet “{sheet}”. Expected is the JRC's Excel file of the EF 3.1 factors (EF-LCIAMethod_CF).",
    "Im Blatt «{sheet}» fehlen Spalten (FLOW_uuid, LCIAMethod_name, CF, LCIAMethod_location).":
        "Sheet “{sheet}” lacks columns (FLOW_uuid, LCIAMethod_name, CF, LCIAMethod_location).",
    "In der Datei stehen keine Faktoren, die vom Ort abhängen.": "The file has no factors that depend on the location.",
    "Die Datei ist zu gross (höchstens {n} MB).": "The file is too large (at most {n} MB).",
    "Diese Datei mit Faktoren nach Ort ist nicht geladen.": "This file with factors by location is not loaded.",
    # factors by spatial unit: the universal regionalization layer (spatial.py)
    "Flächenmittel der Einheiten": "Area mean of the units",
    "Faktor der Einheit am Punkt": "Factor of the unit at the point",
    "Faktor des Gewässertyps": "Factor of the freshwater type",
    # GLAM toxicity (glam.py)
    "Das ist keine Datei von GLAM (es fehlen die Blätter «CF_GLAM_midpoint» und «CF_GLAM_damage»).":
        "This is not a GLAM file (the sheets “CF_GLAM_midpoint” and “CF_GLAM_damage” are missing).",
    "In der Datei stehen keine Faktoren mit einem Fluss von EF 3.1.": "The file has no factors with an EF 3.1 flow.",
    "In der Datei stehen keine Faktoren nach Gewässertyp.": "The file has no factors by freshwater type.",
    "Diese Datei von GLAM ist nicht geladen.": "This GLAM file is not loaded.",
    # place search at OpenStreetMap (geocode.py) and the location of a process (models.location_info)
    "Die Ortssuche bei OpenStreetMap ist nicht erlaubt.": "The place search at OpenStreetMap is not allowed.",
    "Die Ortssuche bei OpenStreetMap hat nicht geantwortet ({error}).": "The place search at OpenStreetMap did not answer ({error}).",
    "Teil von {country}": "Part of {country}",
    "Region, {n} Länder": "Region, {n} countries",
    "weltweit": "worldwide",
    "übrige Welt (je Datensatz)": "rest of the world (per dataset)",
    "unbekannter Ort": "unknown location",
    # tables of factors by spatial unit (unit_tables.py)
    "Lade zuerst die Regionalisierungsschicht: die Faktoren gelten für ihre Einheiten.":
        "Load the regionalization layer first: the factors are for its units.",
    "Der Kopf der Tabelle ist nicht der von Oberschelp et al. (Zeilen {rows}).":
        "The table's head is not that of Oberschelp et al. (rows {rows}).",
    "In der Tabelle stehen keine Jahresmittel.": "The table has no annual averages.",
    "Die Tabelle passt nicht zur geladenen Regionalisierungsschicht (andere Einheiten).":
        "The table does not fit the loaded regionalization layer (other units).",
    "Die Tabelle braucht eine Spalte für die Einheit (z.B. BAS34S_ID oder eco_code), eine für den Fluss (flow) und eine für den Faktor (factor).":
        "The table needs a column for the unit (e.g. BAS34S_ID or eco_code), one for the flow (flow) and one for the factor (factor).",
    "In der Tabelle stehen keine Faktoren.": "The table has no factors.",
    "Erwartet wird CF_domain.csv oder CF_domain_global.csv von Scherer et al. (2023).":
        "Expected is CF_domain.csv or CF_domain_global.csv of Scherer et al. (2023).",
    "Diese Tabelle mit Faktoren nach räumlicher Einheit ist nicht geladen.": "This table of factors by spatial unit is not loaded.",
    # LC-IMPACT 1.3 and AWARE 2.0 from the site data (layer_methods.py)
    "Im Zip der Standortdaten fehlen Dateien ({files}).": "Files are missing in the zip of the site data ({files}).",
    "Die Standortdaten lassen sich nicht lesen ({error}).": "The site data cannot be read ({error}).",
    "«{v}» ist kein Gewässertyp (erlaubt: {values}).": "“{v}” is not a freshwater type (allowed: {values}).",
    "Die Koordinate {v} liegt ausserhalb von ±{limit:g}°.": "The coordinate {v} lies outside ±{limit:g}°.",
    "«{v}» ist keine Koordinate.": "“{v}” is not a coordinate.",
    "Die Regionalisierungsschicht ist nicht geladen.": "The regionalization layer is not loaded.",
    "Die Datei .shp ist kein Shapefile.": "The .shp file is not a shapefile.",
    "Das ist nicht das Shapefile der Regionalisierungsschicht (Spalten {cols} fehlen).":
        "This is not the shapefile of the regionalization layer (columns {cols} are missing).",
    "Das Shapefile ist projiziert; erwartet werden Längen und Breiten (WGS84).":
        "The shapefile is projected; longitudes and latitudes (WGS84) are expected.",
    "Im Blatt «{sheet}» stehen keine Länder.": "Sheet “{sheet}” lists no countries.",
    "Das ist weder das Shapefile (zip) noch die Beschreibung (xlsx) der Schicht.":
        "This is neither the layer's shapefile (zip) nor its description (xlsx).",
    "Im Zip steht kein Shapefile.": "The zip holds no shapefile.",
    "In der Datei fehlt das Blatt «{sheet}». Erwartet wird «Description shapefile layer.xlsx» der Regionalisierungsschicht.":
        "The file has no sheet “{sheet}”. Expected is “Description shapefile layer.xlsx” of the regionalization layer.",
    "Das Shapefile enthält keine Flächen (Typ {t}).": "The shapefile holds no polygons (type {t}).",
    "Zum Shapefile fehlt die Tabelle .dbf.": "The shapefile's .dbf table is missing.",
    "Im Blatt «{sheet}» fehlen Spalten ({error}).": "Sheet “{sheet}” lacks columns ({error}).",
    "Diese Datenquelle gibt es nicht.": "There is no such data source.",
    "Es läuft schon ein Download.": "A download is already running.",
    "Alle Daten sind schon geladen.": "All data are loaded already.",
    "Lade «{name}» herunter …": "Downloading “{name}” …",
    "Das Herunterladen von «{name}» ist fehlgeschlagen: {error}": "Downloading “{name}” failed: {error}",
    "{n} statt {size} Bytes": "{n} instead of {size} bytes",
    "andere Prüfsumme": "another checksum",
    "«{name}» ist nicht die veröffentlichte Datei ({what}). Nichts geladen.":
        "“{name}” is not the published file ({what}). Nothing loaded.",
    "Lese «{name}» …": "Reading “{name}” …",
    "Schreibe die Methoden …": "Writing the methods …",
    "Nur Modelle lassen sich so kopieren; einen Prozess der Hintergrunddaten übernimmt «In eigenes Modell kopieren».":
        "Only models can be copied this way; an activity of the background data is taken over with “Copy into your model”.",
    "{name} (Kopie)": "{name} (copy)",
    "{name} (Kopie {n})": "{name} (copy {n})",
    "Modell «{name}» kopiert als «{new}»": "Model “{name}” copied as “{new}”",
    # own impact methods (method_editor.py)
    "«{name}» ist keine eigene Methode und bleibt unverändert. Zum Ändern eine Kopie anlegen: «Zum Bearbeiten kopieren».":
        "“{name}” is not an own method and stays as it is. To change it, make a copy: “Copy to edit”.",
    "Der Faktor muss eine Zahl sein.": "The factor must be a number.",
    "Diesen Stofffluss gibt es in diesem Projekt nicht.": "This biosphere flow does not exist in this project.",
    "«{name}» ist kein Stofffluss (Emission oder Ressource).": "“{name}” is not a biosphere flow (emission or resource).",
    "Unbekannter Ort.": "Unknown location.",
    "Faktor von «{flow}» in «{method}»: {old} → {new}": "Factor of “{flow}” in “{method}”: {old} → {new}",
    "Faktor von «{flow}» für {loc} in «{method}»: {old} → {new}": "Factor of “{flow}” for {loc} in “{method}”: {old} → {new}",
    "«{flow}» zu «{method}» hinzugefügt: {new}": "“{flow}” added to “{method}”: {new}",
    "Faktor für {loc} zu «{flow}» in «{method}» hinzugefügt: {new}": "Factor for {loc} added to “{flow}” in “{method}”: {new}",
    "Diesen Faktor hat die Methode nicht.": "The method has no such factor.",
    "Eine Methode braucht mindestens einen Faktor. Lösche sonst die ganze Methode.":
        "A method needs at least one factor. Delete the whole method instead.",
    "«{flow}» aus «{method}» entfernt": "“{flow}” removed from “{method}”",
    "Faktor für {loc} von «{flow}» aus «{method}» entfernt": "Factor for {loc} of “{flow}” removed from “{method}”",
    "Eigene Methoden": "Own methods",
    "Methode «{name}» kopiert als «{new}»": "Method “{name}” copied as “{new}”",
    "Der Name braucht mindestens zwei Teile: Methode und Kategorie.": "The name needs at least two parts: method and category.",
    "Eine Methode «{name}» gibt es schon.": "A method “{name}” already exists.",
    "Methode «{name}» umbenannt in «{new}»": "Method “{name}” renamed to “{new}”",
    "Einheit von «{name}»: {old} → {new}": "Unit of “{name}”: {old} → {new}",
    "Methode «{name}» gelöscht": "Method “{name}” deleted",
    "Die Datei lässt sich nicht lesen: {error}": "The file cannot be read: {error}",
    "Die Datei hat keine Kopfzeile mit einer Spalte für den Faktor (amount oder factor) und einer für den Fluss (code oder "
    "name).": "The file has no header row with a column for the factor (amount or factor) and one for the flow (code or name).",
    "Unbekannte Art des Imports.": "Unknown kind of import.",
    "Keine Zeile der Datei passt zu einem Stofffluss dieses Projekts; nichts geändert ({lines}).":
        "No line of the file matches a biosphere flow of this project; nothing changed ({lines}).",
    "{n} Faktoren aus «{file}» in «{method}» übernommen": "{n} factors from “{file}” taken into “{method}”",
    "Unbekannte Wirkungsmethode.": "Unknown impact assessment method.",
    # climate over time (climate_time.py)
    "Klima über Zeit braucht eine Klimamethode in kg CO2-eq.": "Climate over time needs a climate method in kg CO2-eq.",
    "Der Zeithorizont muss zwischen 1 und {n} Jahren liegen.": "The time horizon must be between 1 and {n} years.",
    "Mit den Zeitpunkten ist das Modell nicht lösbar: in einem Jahr heben sich die Produktionsmengen auf.":
        "With the timing the model cannot be solved: in one year the production amounts cancel each other out.",
    "Die Modelle wurden {n} Jahre weit verfolgt; ein Kreislauf mit Verzögerung läuft noch weiter.":
        "The models were followed for {n} years; a loop with a delay goes on beyond that.",
    "Ohne Angabe der Herkunft als fossiles Methan gerechnet: {names}.":
        "Counted as fossil methane, as the origin is not stated: {names}.",
    "Der Referenzfluss hat keinen eigenen Zeitpunkt: er ist der Prozess selbst.":
        "The reference flow has no timing of its own: it is the process itself.",
    "Verzögerung und Dauer sind ganze Jahre von 0 bis {n}.": "Delay and duration are whole years from 0 to {n}.",
    "Zeitpunkt von «{input}» in «{name}» geändert": "Timing of “{input}” in “{name}” changed",
}
