// Shared helpers of the gateway pages: language, JSON requests with the session's CSRF token, the header.
'use strict';
export const $ = id => document.getElementById(id);
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// The same setting as the app (lca_wrench/static/js/i18n.js, 'wb-lang'): switching here switches there too.
// Without one: the browser's language, stored so that the app follows.
const stored = (() => { try { return localStorage.getItem('wb-lang'); } catch (_) { return null; } })();
export const LANG = stored === 'de' || stored === 'en' ? stored : ((navigator.language || '').toLowerCase().startsWith('de') ? 'de' : 'en');
if (!stored) { try { localStorage.setItem('wb-lang', LANG); } catch (_) { /* storage unavailable */ } }
document.documentElement.lang = LANG === 'de' ? 'de-CH' : 'en';
export function setLang(l) { try { localStorage.setItem('wb-lang', l); } catch (_) { /* storage unavailable */ } location.reload(); }

// German for the gateway pages; the pages are written in English. {name} is replaced by vars.name.
const DE = {
  'Log in': 'Anmelden',
  'Logging in …': 'Anmelden …',
  'LCA Wrench on this server. Accounts are managed by your administrator.': 'LCA Wrench auf diesem Server. Die Konten verwaltet deine Administration.',
  'User name': 'Benutzername',
  'Password': 'Passwort',
  'Log out': 'Abmelden',
  'Administration': 'Administration',
  'Workspaces': 'Arbeitsbereiche',
  'Loading …': 'Lädt …',
  'Please log in.': 'Bitte melde dich an.',
  'The request failed.': 'Die Anfrage ist fehlgeschlagen.',
  // home
  'Choose your own password': 'Wähle dein eigenes Passwort',
  'Change password': 'Passwort ändern',
  'Your administrator set a temporary password. Choose your own before you start (at least 10 characters).': 'Die Administration hat ein vorläufiges Passwort gesetzt. Wähle vor dem Start dein eigenes (mindestens 10 Zeichen).',
  'Current password': 'Bisheriges Passwort',
  'New password': 'Neues Passwort',
  'New password again': 'Neues Passwort nochmals',
  'Save': 'Speichern',
  'Password changed.': 'Passwort geändert.',
  'The two new passwords differ.': 'Die beiden neuen Passwörter sind verschieden.',
  'editor': 'bearbeiten',
  'viewer · read only': 'nur ansehen',
  'My projects': 'Meine Projekte',
  'Private: only you see them.': 'Privat: nur du siehst sie.',
  'You are not in a team yet. Your administrator adds you to team projects.': 'Du bist noch in keinem Team. Die Administration nimmt dich in Teamprojekte auf.',
  'New private project': 'Neues privates Projekt',
  'New project': 'Neues Projekt',
  'Kind of project': 'Art des Projekts',
  'Private': 'Privat',
  'Only you see it.': 'Nur du siehst es.',
  'Team project': 'Teamprojekt',
  'Shared with the members you choose next.': 'Geteilt mit den Mitgliedern, die du danach wählst.',
  'Create and choose members': 'Anlegen und Mitglieder wählen',
  'A copy of a background project installed on the server. Your models go into your copy; the original stays as it is.': 'Eine Kopie eines Hintergrundprojekts auf dem Server. Deine Modelle kommen in deine Kopie, das Original bleibt, wie es ist.',
  'Background': 'Hintergrunddaten',
  'Empty project': 'Leeres Projekt',
  'Name of the new project': 'Name des neuen Projekts',
  'Create and open': 'Anlegen und öffnen',
  'No background project is installed on this server yet. Ask your administrator (see SERVER.md), or create an empty project.': 'Auf diesem Server ist noch kein Hintergrundprojekt installiert. Frag die Administration (siehe SERVER.md) oder lege ein leeres Projekt an.',
  'Copying … (large databases take a minute)': 'Kopiere … (grosse Datenbanken dauern eine Minute)',
  'Your projects use {size} on the server.': 'Deine Projekte belegen {size} auf dem Server.',
  // admin
  'Accounts': 'Konten',
  'User': 'Benutzer',
  'Role': 'Rolle',
  'Status': 'Status',
  'Last login': 'Letzte Anmeldung',
  'Storage': 'Speicher',
  'temporary password': 'vorläufiges Passwort',
  'Role of {name}': 'Rolle von {name}',
  'user': 'Benutzer',
  'administrator': 'Administrator',
  'disabled': 'gesperrt',
  'active': 'aktiv',
  'Enable': 'Entsperren',
  'Disable': 'Sperren',
  'Reset password': 'Passwort zurücksetzen',
  'Delete': 'Löschen',
  'New user name': 'Neuer Benutzername',
  'Create account': 'Konto anlegen',
  'Manage members': 'Mitglieder verwalten',
  'Add a group': 'Eine Gruppe hinzufügen',
  'Paste the email addresses of a group: a column copied from Excel, a CSV or an email distribution list. Or choose an Excel or CSV file. Each address becomes a user name with its own temporary password; the server sends no emails.': 'Füge die E-Mail-Adressen einer Gruppe ein: eine aus Excel kopierte Spalte, ein CSV oder eine Verteilerliste. Oder wähle eine Excel- oder CSV-Datei. Jede Adresse wird ein Benutzername mit eigenem vorläufigem Passwort; der Server verschickt keine E-Mails.',
  'or a file': 'oder eine Datei',
  'Check list': 'Liste prüfen',
  '{n} addresses: {new} new, {existing} with an account already, {invalid} not usable as user names.': '{n} Adressen: {new} neu, {existing} haben schon ein Konto, {invalid} als Benutzername nicht brauchbar.',
  'New ({n})': 'Neu ({n})',
  'Existing ({n})': 'Bestehend ({n})',
  'Not usable ({n})': 'Nicht brauchbar ({n})',
  'Add everyone to a team project': 'Alle einem Teamprojekt hinzufügen',
  'no team': 'kein Team',
  'Role in the team': 'Rolle im Team',
  'Create {n} accounts': '{n} Konten anlegen',
  'Add to the team': 'Dem Team hinzufügen',
  'Creating …': 'Wird angelegt …',
  '{n} accounts created.': '{n} Konten angelegt.',
  'Everyone is in the team {team}.': 'Alle sind im Team {team}.',
  'The temporary passwords are shown only now: download the list and send each person their password privately (e.g. by a mail merge). They must choose their own at the first login.': 'Die vorläufigen Passwörter werden nur jetzt angezeigt: Lade die Liste herunter und schicke jeder Person ihr Passwort einzeln (z. B. per Serienbrief). Bei der ersten Anmeldung wählt jede ihr eigenes.',
  'Download list (CSV)': 'Liste herunterladen (CSV)',
  'User names and temporary passwords': 'Benutzernamen und vorläufige Passwörter',
  'Already had an account (unchanged): {names}': 'Hatten schon ein Konto (unverändert): {names}',
  'Temporary password': 'Vorläufiges Passwort',
  'Address': 'Adresse',
  'Temporary password for {name}: {pw} (pass it on privately; it must be changed at the next login).': 'Vorläufiges Passwort für {name}: {pw} (persönlich weitergeben; muss bei der nächsten Anmeldung geändert werden).',
  'Account {name} created. Temporary password: {pw} (pass it on privately; it must be changed at the first login).': 'Konto {name} angelegt. Vorläufiges Passwort: {pw} (persönlich weitergeben; muss bei der ersten Anmeldung geändert werden).',
  'Delete the account {name} with all its private projects ({size})? This cannot be undone; team projects stay. Type the user name to confirm:': 'Das Konto {name} mit allen seinen privaten Projekten ({size}) löschen? Das lässt sich nicht rückgängig machen; Teamprojekte bleiben. Zum Bestätigen den Benutzernamen eintippen:',
  'Account {name} deleted.': 'Konto {name} gelöscht.',
  'The name did not match; nothing was deleted.': 'Der Name stimmte nicht; nichts wurde gelöscht.',
  'Team projects': 'Teamprojekte',
  'A team project is one Brightway project shared by its members. Editors change it, viewers read and calculate. All members work in the same project at the same time; changes of one appear for the others.': 'Ein Teamprojekt ist ein Brightway-Projekt, das sich die Mitglieder teilen. Wer bearbeitet, darf ändern; wer ansieht, darf lesen und rechnen. Alle arbeiten gleichzeitig im selben Projekt; Änderungen sehen die anderen sofort.',
  'from {name}': 'aus {name}',
  'empty project': 'leeres Projekt',
  'Remove team': 'Team löschen',
  'Role of {name} in {team}': 'Rolle von {name} in {team}',
  'viewer': 'ansehen',
  'Remove': 'Entfernen',
  'No members yet.': 'Noch keine Mitglieder.',
  'Add member': 'Mitglied hinzufügen',
  'Add': 'Hinzufügen',
  'New team project': 'Neues Teamprojekt',
  'Create team': 'Team anlegen',
  'Creating … (copying the background)': 'Lege an … (kopiere die Hintergrunddaten)',
  'Delete the team {name} with its project ({size})? Its members lose access and the project is removed from the server; this cannot be undone. Type the team name to confirm:': 'Das Team {name} mit seinem Projekt ({size}) löschen? Die Mitglieder verlieren den Zugang, und das Projekt wird vom Server entfernt; das lässt sich nicht rückgängig machen. Zum Bestätigen den Teamnamen eintippen:',
  'Background projects': 'Hintergrundprojekte',
  'None installed yet.': 'Noch keine installiert.',
  'Installed by the administration into the templates folder (SERVER.md, «Background data»). They are read-only for everyone; users copy them into their own projects. ecoinvent may only be installed with a licence that covers every user of this server.': 'Von der Administration in den Vorlagenordner installiert (SERVER.md, «Background data»). Für alle nur lesbar; die Benutzer kopieren sie in eigene Projekte. ecoinvent darf nur mit einer Lizenz installiert werden, die alle Benutzer dieses Servers abdeckt.',
  'Storage and backups': 'Speicher und Backups',
  'Disk: {used} of {total} used, {free} free.': 'Festplatte: {used} von {total} belegt, {free} frei.',
  'Private projects {users} · team projects {teams}': 'Private Projekte {users} · Teamprojekte {teams}',
  'Less than 10 % of the disk is free.': 'Weniger als 10 % der Festplatte sind frei.',
  'Backups are not set up. Set LCA_WRENCH_BACKUP_DIR (SERVER.md, «Backups»); until then nothing is backed up automatically.': 'Backups sind nicht eingerichtet. LCA_WRENCH_BACKUP_DIR setzen (SERVER.md, «Backups»); bis dahin wird nichts automatisch gesichert.',
  'Every night after {hour}:00 into {folder}; the newest {keep} are kept. Unchanged files are shared between backups.': 'Jede Nacht nach {hour}:00 Uhr nach {folder}; die neuesten {keep} bleiben. Unveränderte Dateien teilen sich die Backups.',
  'Last backup: {when} ({count} kept, {size} in all).': 'Letztes Backup: {when} ({count} vorhanden, zusammen {size}).',
  'No backup yet.': 'Noch kein Backup.',
  'The last backup failed: {error}': 'Das letzte Backup ist fehlgeschlagen: {error}',
  'The last backup is older than two days.': 'Das letzte Backup ist älter als zwei Tage.',
  'Back up now': 'Jetzt sichern',
  'Backup running …': 'Backup läuft …',
  'Copy the backups off this server as well (restic, borg, the institution\'s backup): a backup on the same disk does not help when the disk fails.': 'Die Backups zusätzlich ausserhalb dieses Servers ablegen (restic, borg, Backup der Institution): ein Backup auf derselben Festplatte hilft nicht, wenn sie ausfällt.',
  'Running calculation processes': 'Laufende Rechenprozesse',
  '{n} of {max}': '{n} von {max}',
  'Workspace': 'Arbeitsbereich',
  'Memory': 'Arbeitsspeicher',
  'Idle': 'Untätig',
  'Stop': 'Stoppen',
  'None.': 'Keine.',
  'Recent events': 'Letzte Ereignisse',
  'Claude Desktop': 'Claude Desktop',
  'Download the extension': 'Erweiterung herunterladen',
  'Your new access token, shown only now:': 'Dein neues Zugangstoken, nur jetzt sichtbar:',
  'Access token': 'Zugangstoken',
  'Copy': 'Kopieren',
  'Copied': 'Kopiert',
  'Version': 'Version',
  'running': 'läuft',
  'failed': 'fehlgeschlagen',
  'deploying …': 'wird eingespielt …',
  'Branch {branch} · {author} · {when}': 'Branch {branch} · {author} · {when}',
  'Log': 'Protokoll',
  // messages of scripts/server-autodeploy.sh
  'Deployed.': 'Eingespielt.',
  'Deployed, with a new Claude Desktop extension.': 'Eingespielt, mit neuer Claude-Desktop-Erweiterung.',
  'Deployed; the Claude Desktop extension did not build, the previous one is still offered.': 'Eingespielt; die Claude-Desktop-Erweiterung liess sich nicht bauen, die bisherige wird weiter angeboten.',
  'The backup before the update failed; nothing was changed.': 'Das Backup vor dem Update ist fehlgeschlagen; nichts wurde geändert.',
  'git reset failed.': 'git reset ist fehlgeschlagen.',
  'The image did not build; the previous version keeps running.': 'Das Image liess sich nicht bauen; die bisherige Version läuft weiter.',
  'The new version did not start (health check); the previous version runs again.': 'Die neue Version ist nicht gestartet (Health-Check); die bisherige Version läuft wieder.',
  'The new version did not start (health check), and there is no previous image to go back to.': 'Die neue Version ist nicht gestartet (Health-Check), und es gibt kein bisheriges Image zum Zurückgehen.',
  'The new version did not start (health check), and the previous one does not come up either.': 'Die neue Version ist nicht gestartet (Health-Check), und die bisherige startet auch nicht.',
  'Copying is blocked in this browser. The token is selected: copy it with Cmd+C or Ctrl+C.': 'Kopieren ist in diesem Browser gesperrt. Das Token ist markiert: mit Cmd+C bzw. Ctrl+C kopieren.',
  'Paste it into the extension settings in Claude Desktop. Keep it like a password.': 'Füge es in den Einstellungen der Erweiterung in Claude Desktop ein. Behandle es wie ein Passwort.',
  'Revoke': 'Widerrufen',
  'Name of the new token': 'Name des neuen Tokens',
  'Create access token': 'Zugangstoken erstellen',
  'Revoke the access token {name}? Programs using it stop working.': 'Das Zugangstoken {name} widerrufen? Programme, die es benutzen, funktionieren dann nicht mehr.',
  'Access tokens for Claude Desktop': 'Zugangstoken für Claude Desktop',
  '{n} access tokens': '{n} Zugangstoken',
  'private': 'privat',
  'Team project: shared with the members of the team.': 'Teamprojekt: geteilt mit den Mitgliedern des Teams.',
  'Without background data': 'Ohne Hintergrunddaten',
  'e.g. Bicycle frame 2027': 'z. B. Velorahmen 2027',
  'Welcome, {name}': 'Willkommen, {name}',
  'Choose a workspace, or start a new project.': 'Wähle einen Arbeitsbereich oder lege ein neues Projekt an.',
  'The background databases (BAFU, ecoinvent) are installed once on the server and stay unchanged for everyone.': 'Die Hintergrunddaten (BAFU, ecoinvent) sind einmal auf dem Server installiert und bleiben für alle unverändert.',
  'Account': 'Konto',
  'Signed in as {name}': 'Angemeldet als {name}',
  'and open it with Claude Desktop.': 'und mit Claude Desktop öffnen.',
  'Install the LCA Wrench extension in Claude Desktop (from your administrator).': 'Die LCA-Wrench-Erweiterung in Claude Desktop installieren (von der Administration).',
  'Create an access token below.': 'Unten ein Zugangstoken erstellen.',
  "In the extension's settings: server address {url} and the token.": 'In den Einstellungen der Erweiterung: Serveradresse {url} und das Token eintragen.',
  'Let Claude search processes, build models and calculate in your projects and team projects, with your rights there.': 'Claude sucht Prozesse, baut Modelle und rechnet in deinen Projekten und Teamprojekten, mit deinen Rechten dort.',
  'created {date}': 'erstellt {date}',
  'last used {date}': 'zuletzt benutzt {date}',
  'not used yet': 'noch nicht benutzt',
  'The token can do what you can do in your workspaces, nothing in your account. Data Claude reads goes to Anthropic; mind the licences of the background data.': 'Das Token kann in deinen Arbeitsbereichen, was du dort kannst, aber nichts an deinem Konto. Was Claude liest, geht an Anthropic; beachte die Lizenzen der Hintergrunddaten.',
};
export const t = (s, vars) => {
  let out = LANG === 'de' ? (DE[s] ?? s) : s;
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
  return out;
};

export const bytes = n => {
  if (n == null) return '–';
  const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0, v = n;
  while (v >= 1000 && i < u.length - 1) { v /= 1000; i++; }
  return `${v.toLocaleString(LANG === 'de' ? 'de-CH' : 'en-GB', { maximumFractionDigits: v < 10 && i > 1 ? 1 : 0 })} ${u[i]}`;
};

const csrf = () => (document.cookie.match(/(?:^|; )lcaw_csrf=([^;]*)/) || [])[1] || '';
export async function api(path, body) {
  const headers = { 'X-Lang': LANG };
  const init = body === undefined ? { headers } : { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json', 'X-CSRF-Token': decodeURIComponent(csrf()) }, body: JSON.stringify(body) };
  const r = await fetch(path, init);
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && !location.pathname.startsWith('/login')) { location.href = '/login'; throw new Error(t('Please log in.')); }
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map(x => x.msg).join(', ') : t('The request failed.'));
  return data;
}
export async function logout() { try { await api('/gw/api/logout', {}); } finally { location.href = '/login'; } }
export const when = s => s ? new Date(s * 1000).toLocaleString(LANG === 'de' ? 'de-CH' : 'en-GB') : '–';
export const LOGO = '<svg viewBox="0 0 120 120" aria-hidden="true"><path d="M60 8 L105 34 L105 86 L60 112 L15 86 L15 34 Z" fill="#15201B"/><circle cx="60" cy="60" r="14" fill="#F3F6F4"/><path d="M56.2 20.2 A40 40 0 0 1 98.5 70.7 L85.8 78.9 L83.1 66.4 A24 24 0 0 0 57.7 36.1 L68.4 29.1 Z" fill="#4CC2A6"/><path d="M96.4 76.6 A40 40 0 0 1 31.5 88.0 L30.7 73.0 L42.9 76.8 A24 24 0 0 0 81.8 70.0 L82.6 82.7 Z" fill="#F4C95D"/><path d="M27.4 83.2 A40 40 0 0 1 50.0 21.3 L63.4 28.2 L54.0 36.8 A24 24 0 0 0 40.5 73.9 L29.1 68.2 Z" fill="#E8664A"/></svg>';
export function header(user) {
  const lang = `<button class="btn small" id="langBtn" lang="${LANG === 'de' ? 'en' : 'de'}">${LANG === 'de' ? 'English' : 'Deutsch'}</button>`;
  return `<header class="top"><a class="brand" href="/">${LOGO}<span>LCA Wrench</span></a>
    ${user ? `<span class="chip">${esc(user.username)}${user.role === 'admin' ? ' · admin' : ''}</span>
    ${user.role === 'admin' ? `<a class="btn small" href="/admin">${t('Administration')}</a>` : ''}` : ''}
    ${lang}${user ? `<button class="btn small" id="logoutBtn">${t('Log out')}</button>` : ''}</header>`;
}
export function wireHeader() {
  const b = $('logoutBtn'); if (b) b.onclick = logout;
  const l = $('langBtn'); if (l) l.onclick = () => setLang(LANG === 'de' ? 'en' : 'de');
}
