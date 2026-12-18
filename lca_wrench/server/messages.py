"""German for the gateway's messages (the gateway writes English; the app's own messages come from lca_wrench/i18n.py).

`translate(text, "de")` gives the German text; a message not listed here stays English. tests/test_server.py checks
that every message the gateway and the accounts can send is listed.
"""

from __future__ import annotations

import re

DE = {
    "A backup is running already.": "Es läuft schon ein Backup.",
    "Backups are not set up (LCA_WRENCH_BACKUP_DIR).": "Backups sind nicht eingerichtet (LCA_WRENCH_BACKUP_DIR).",
    "The backup must not go into the data folder (the next backup would copy it again).":
        "Das Backup darf nicht in den Datenordner (das nächste Backup würde es nochmals kopieren).",
    "Access tokens work only for the workspaces.": "Zugangstoken gelten nur für die Arbeitsbereiche.",
    "Token names have 1 to 80 characters.": "Namen von Zugangstoken haben 1 bis 80 Zeichen.",
    "Unknown access token.": "Unbekanntes Zugangstoken.",
    "Choose a new password, not the current one.": "Wähle ein neues Passwort, nicht das bisherige.",
    "Not found.": "Nicht gefunden.",
    "Only administrators can do this.": "Das dürfen nur Administratoren.",
    "Please choose a new password first.": "Bitte wähle zuerst ein neues Passwort.",
    "Please log in.": "Bitte melde dich an.",
    "Requests from other websites are not accepted.": "Anfragen von anderen Websites werden nicht angenommen.",
    "Team names have 2 to 80 characters.": "Teamnamen haben 2 bis 80 Zeichen.",
    "Team roles are viewer and editor.": "Rollen im Team: ansehen oder bearbeiten.",
    "The calculation process ended unexpectedly. Reload the page to start it again.":
        "Der Rechenprozess wurde unerwartet beendet. Lade die Seite neu, dann startet er wieder.",
    "The current password is wrong.": "Das bisherige Passwort stimmt nicht.",
    "The last administrator cannot be deleted.": "Der letzte Administrator kann nicht gelöscht werden.",
    "The last administrator cannot be disabled.": "Der letzte Administrator kann nicht gesperrt werden.",
    "The last administrator cannot lose this role.": "Der letzte Administrator kann diese Rolle nicht verlieren.",
    "The page is out of date (CSRF token). Reload it.": "Die Seite ist veraltet (CSRF-Token). Bitte neu laden.",
    "The password is too long.": "Das Passwort ist zu lang.",
    "The server is busy: all calculation places are taken. Try again in a few minutes.":
        "Der Server ist ausgelastet: alle Rechenplätze sind belegt. Versuche es in ein paar Minuten nochmals.",
    "The upload is too large.": "Die Datei ist zu gross zum Hochladen.",
    "Too many failed tries. Try again in 15 minutes.": "Zu viele Fehlversuche. Versuche es in 15 Minuten nochmals.",
    "Unknown host.": "Unbekannter Host.",
    "Unknown role.": "Unbekannte Rolle.",
    "Unknown team or user.": "Unbekanntes Team oder unbekannter Benutzer.",
    "Unknown team.": "Unbekanntes Team.",
    "Unknown template.": "Unbekannte Vorlage.",
    "Unknown user.": "Unbekannter Benutzer.",
    "User name or password is wrong, or the account is disabled.":
        "Benutzername oder Passwort falsch, oder das Konto ist gesperrt.",
    "User names have 2 to 64 characters: letters, digits and . _ @ + -":
        "Benutzernamen haben 2 bis 64 Zeichen: Buchstaben, Ziffern und . _ @ + -",
    "You can only view this team project, not change it.": "Du kannst dieses Teamprojekt nur ansehen, nicht ändern.",
    "No email addresses found.": "Keine E-Mail-Adressen gefunden.",
    "The Excel file could not be read.": "Die Excel-Datei liess sich nicht lesen.",
    "You cannot delete your own account.": "Dein eigenes Konto kannst du nicht löschen.",
    "You cannot disable yourself or take away your own administrator role.":
        "Du kannst dich nicht selbst sperren oder dir die Administratorrolle wegnehmen.",
}

# messages with a value in them
PATTERNS = [
    (re.compile(r"^The password needs at least (\d+) characters\.$"), r"Das Passwort braucht mindestens \1 Zeichen."),
    (re.compile(r"^The team project could not be created: (.*)$", re.S), r"Das Teamprojekt liess sich nicht anlegen: \1"),
    (re.compile(r"^The team (.+) exists already\.$", re.S), r"Das Team \1 gibt es schon."),
    (re.compile(r"^The user (.+) exists already\.$", re.S), r"Den Benutzer \1 gibt es schon."),
    (re.compile(r"^At most (\d+) accounts at once\.$"), r"Höchstens \1 Konten auf einmal."),
    (re.compile(r"^At most (\d+) access tokens per account\. Revoke one first\.$"),
     r"Höchstens \1 Zugangstoken pro Konto. Widerrufe zuerst eines."),
]


def translate(text: str, lang: str) -> str:
    if lang != "de" or not isinstance(text, str):
        return text
    if text in DE:
        return DE[text]
    for pattern, repl in PATTERNS:
        if pattern.match(text):
            return pattern.sub(repl, text)
    return text
