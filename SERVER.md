# LCA Wrench as a server: accounts, private and team projects

The desktop app (`start.sh`, the Mac and Windows packages) is for one person on their own computer. The server mode
lets a company or research unit run LCA Wrench once, centrally, for everyone: people log in in the browser, each has
private projects, groups share team projects, and the background databases (BAFU, ecoinvent) are installed once.
The server mode is opt-in: nothing in the desktop app changes unless it is started as described here.

## How it works

```text
browser ──HTTPS──▶ reverse proxy (institution) ──▶ gateway :8080 ──Unix socket──▶ worker for alice  (data/users/2/bw)
                                                     │  login, sessions          ├─▶ worker for bob    (data/users/3/bw)
                                                     │  roles, admin page        └─▶ worker for team 1 (data/teams/1/bw)
                                                     └─ gateway.db                    copies from templates/ (read-only)
```

- **Gateway** (`lca_wrench/server/gateway.py`): login page, sessions, the administration page, and the route to the
  workers. It checks every request before passing it on: Host, origin (`Origin`, `Sec-Fetch-Site`), CSRF token,
  session, and the user's role in the workspace.
- **Workers**: Brightway keeps the current project as global state of the process, so one process can serve only one
  project at a time safely. Every active user gets their own LCA Wrench process with their own Brightway folder, and
  every team project its own process. Workers start on the first request, stop after `LCA_WRENCH_IDLE_MINUTES` without
  use (never while an import or Monte Carlo run is going), and at most `LCA_WRENCH_MAX_WORKERS` run at once; when all
  places are taken, the least recently used idle worker makes room. A worker listens only on a Unix socket in a folder
  only the server's user can read, and answers only requests that carry its own secret.
- **Background data** (`templates/`): the administration installs BAFU 2025/2026 and ecoinvent once, as Brightway
  projects in the templates folder. The server mounts it read-only. A new project is a copy of one of these projects
  in the user's (or team's) folder. A Brightway project keeps all its databases, background and models, in one SQLite
  file, so the copy is what keeps the shared background unchanged for everyone. On XFS or btrfs (and APFS) the copy is
  copy-on-write (`cp --reflink`): it takes a second and almost no disk space until something changes; on other file
  systems it is a full copy (BAFU about 0.4 GB, ecoinvent 2-4 GB per project).
- **Private projects**: only their owner sees them (the gateway routes `/w/me/` to the owner's worker; there is no
  way to name another user's folder).
- **Team projects**: one Brightway project per team, served by one worker for all members, so everyone sees the same
  state. **Editors** change it; **viewers** search, open and calculate (also Monte Carlo, comparisons) but cannot
  change anything: the gateway refuses every changing request, the worker refuses it again, and the page shows no
  edit controls. Requests are served one after the other, as on the desktop. When one member changes something, the
  open pages of the others reload (as for changes from outside). The undo history is shared by the team: «Undo» takes
  back the last change in the project, whoever made it. In a team project, switching, copying or importing projects
  is not possible; that is what the private projects are for.

## Setting up (Linux with Docker)

Requirements: a Linux server with Docker and Docker Compose, the institution's HTTPS reverse proxy (nginx, Apache,
Traefik ...) in front, and a DNS name such as `lca.example.org`.

```bash
git clone https://github.com/lca-wrench/lca-wrench.git && cd lca-wrench
mkdir -p data templates backups && sudo chown 1000:1000 data templates backups
cp server.env.example server.env      # set LCA_WRENCH_PUBLIC_URL and the first administrator
docker compose build
```

### Background data (once)

BAFU 2025 (with this app's derived climate and UBP total methods) and BAFU 2026 with EF 3.1 are free:

```bash
docker compose --profile setup run --rm setup python setup_daten.py --bafu-2026
```

ecoinvent is imported with the normal LCA Wrench interface, running in the setup container on the server's
`127.0.0.1:8787`. Open it from your computer through an SSH tunnel, then «New project» → «ecoinvent with account»:

```bash
docker compose --profile setup run --rm --service-ports setup
ssh -L 8787:127.0.0.1:8787 you@server      # on your computer, then open http://localhost:8787
```

Stop the setup container afterwards (Ctrl+C). Every project in `templates/` that holds data is offered as a template
(test projects excluded). The server sees new templates at once; restart is not needed. Do not change a template while
users copy it; a new ecoinvent version goes in as a new project next to the old one.

**ecoinvent licence:** the ecoinvent licence of a single user does not allow giving the data to others. Install
ecoinvent on a shared server only with a licence that covers every user of the server (an institutional or network
licence), and give accounts only to people that licence covers. BAFU data (BAFU 2025 via Brightway, BAFU 2026 via
sentier-brightway) is free to use.

### Start

```bash
docker compose up -d
docker compose logs lca-wrench | grep administrator   # "administrator admin created with the temporary password ..."
```

With `LCA_WRENCH_ADMIN_PASSWORD` left empty (as in the example), the first start generates a temporary password and
writes it once to the log. Log in at `https://lca.example.org` right away: you are asked for a new password at once,
and until then anyone who knows the temporary one could take the account. The example values from this guide are
refused as passwords. Then remove `LCA_WRENCH_ADMIN_USER` and `LCA_WRENCH_ADMIN_PASSWORD` from `server.env`.

### Reverse proxy

The gateway listens on `127.0.0.1:8080` of the host. Example for nginx:

```nginx
server {
    listen 443 ssl http2;
    server_name lca.example.org;
    # ssl_certificate ... as usual at your institution

    client_max_body_size 30m;            # Excel and mapping files up to 25 MB
    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;        # copying ecoinvent or the first factorization can take minutes
        proxy_send_timeout 3600s;
    }
}
```

The `Host` header must be the host of `LCA_WRENCH_PUBLIC_URL` (otherwise 421). With `LCA_WRENCH_TRUST_PROXY=1` the
gateway takes the client address for login throttling from the last entry of `X-Forwarded-For`, the one your proxy
added. Expose port 8080 to nothing but the proxy.

## Administration

The page `/admin` (administrators only):

- **Accounts**: create (with a generated temporary password, to pass on privately; it must be changed at the first
  login), disable and enable (a disabled user's sessions end and their worker stops), reset a password, make someone
  administrator, and delete an account with its private projects (asks for the user name; not undoable, team projects
  stay). The last administrator cannot be disabled, demoted or deleted. The disk space of each account is shown.
- **Add a group**: paste a list of email addresses (a column copied from Excel, a CSV, a distribution list
  `Name <a@b.org>; …`) or choose an Excel or CSV file. The page shows which addresses are new, which have an account
  already and which cannot be user names (longer than 64 characters). Each new address becomes a user name with its
  own temporary password; optionally everyone, new and existing, joins a team project as viewer or editor (an editor
  stays editor). The server sends no emails: download the list of user names and temporary passwords (CSV, for a
  mail merge) and pass the passwords on privately. They are shown only once; at the first login each person chooses
  their own. At most 500 accounts at once.
- **Team projects**: create from a template (or empty), add members as viewer or editor, change roles, remove members,
  delete a team with its project (asks for the team name; not undoable).
- **Storage and backups**: disk used and free (a warning below 10 % free), private and team projects, the last backup
  and a button for a backup now.
- **Running processes**, with memory use; stop one if needed.

The gateway pages and their messages are in German and English, like the app: the button in the header switches both
(the browser's language at the first visit; `LCA_WRENCH_LANG` when the browser does not say).
- **Recent events**: logins, failed logins, account and team changes.

## Claude Desktop

Users can let Claude Desktop work in their projects with the extension in `mcp/` (see `mcp/README.md`). It runs on
the user's computer and talks to this server like the browser does, so the server does not need to be on the
internet. Instead of the password it uses an **access token**, which the user creates and revokes on the start page
(section Claude Desktop):

- A token works only for the user's workspaces (`/w/...`) and the list of them, with the user's role there; not for
  the account (password, tokens) or the administration. Requests with a token need no CSRF token (no cookie is
  involved); the Origin check still applies.
- The database keeps only the token's SHA-256. A token ends when the user revokes it, when the account is disabled
  or deleted, and when an administrator resets the password. At most 10 per account; the admin page shows how many
  each account has.
- To offer the extension for download on the start page, build it (`cd mcp && npm ci && npm run pack`) and put
  `lca-wrench.mcpb` at `data/downloads/lca-wrench.mcpb`.

Data the tools return goes to Claude (Anthropic). Mind the licences of the background data (ecoinvent) and the
institution's rules for research data before the group uses it.

On the command line (also when nobody can log in any more):

```bash
docker compose exec lca-wrench python -m lca_wrench.server list-users
docker compose exec lca-wrench python -m lca_wrench.server create-admin anna
docker compose exec lca-wrench python -m lca_wrench.server reset-password anna
```

## Security

- Passwords: argon2id; at least 10 characters. Temporary passwords set by an administrator must be changed at the
  next login.
- Sessions: random token in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie; the database stores only its SHA-256.
  Sessions end after 12 hours without use and after 7 days at the latest, on logout, on a password change (other
  sessions) and when the account is disabled.
- CSRF: every changing request needs the session's token in the `X-CSRF-Token` header (double submit), and must come
  from the server's own origin (`Origin`, `Sec-Fetch-Site`). Requests with another Host are refused.
- Login throttling, within 15 minutes: 5 failed logins for one user name from one address lock that address for this
  user name, 20 from one address lock the address, and 100 for one user name from all addresses together lock the
  user name. So nobody can keep a colleague locked out from their own machine. Each try is counted before the
  password is checked, and at most 4 password checks run at once (argon2id needs 64 MiB each). Changing one's own
  password allows 5 wrong current passwords per 15 minutes.
- Content Security Policy: no inline scripts or event handlers; scripts, styles and requests only from the server
  itself (fonts from Google Fonts). Request bodies above `LCA_WRENCH_MAX_BODY_MB` are refused by the gateway, too.
- Workers answer only the gateway (secret per worker, Unix socket in a private folder). They get only the environment
  they need, with their own `HOME`, so they cannot see each other's settings (e.g. a remembered ecoinvent login).
- Imports by users are off by default (`LCA_WRENCH_IMPORTS=none`); with `account` users may import BAFU 2026 and
  ecoinvent with their own ecoinvent account. Imports from files on the server are never offered on the server (a path
  typed in the browser would read the server's disk).
- All workers run as the same system user inside the container. Isolation between users is enforced by the gateway
  and the app (no request can name another user's folder), not by the operating system. Accordingly, code running in
  a worker could read every folder, `gateway.db` and the other workers' secrets (`/proc/<pid>/environ`). Users can
  only send data and formulas; formulas are evaluated with asteval, which restricts Python but is not a sandbox by
  its own account. No way out of it is known; if your threat model includes hostile users, give each group its own
  container.
- Monte Carlo: one run at a time per worker, `LCA_WRENCH_MC_JOBS` runs on the whole server (default 2), each with at
  most `LCA_WRENCH_MC_MAX_WORKERS` processes (default 4 in server mode). Further runs are refused with «try again in a
  few minutes». A worker with a running job is never stopped to make room, so these limits also keep places free.
- Desktop mode is unchanged: it still binds to 127.0.0.1 and refuses foreign `Host` and cross-site requests; the
  server-mode checks are only active in a worker started by the gateway.

## Backups

Everything that changes is in `data/`:

```text
data/gateway.db          accounts, teams, sessions, events
data/users/<id>/bw/      a user's Brightway folder (private projects)
data/teams/<id>/bw/      a team's Brightway folder (team project)
```

`templates/` changes only when the administration installs data; back it up once after each installation (or keep
the steps to reinstall it).

**Nightly backups** (built in): with `LCA_WRENCH_BACKUP_DIR` set (in `docker-compose.yml`: `./backups` as
`/backups`), the server makes a backup every night after `LCA_WRENCH_BACKUP_HOUR` (default 3:00, server time) into
`backups/backup-YYYY-MM-DD` and keeps the newest `LCA_WRENCH_BACKUP_KEEP` (default 7). Each database file is copied
with SQLite's online backup, so the server keeps running. A file unchanged since the previous backup becomes a hard
link to it: projects nobody touched cost almost no space. The admin page shows the last backup, warns when it failed
or is older than two days, and has a button for a backup now. The backup folder must not lie inside `data/`.

A backup on the server's own disk does not help when the disk fails: copy `backups/` off the server as well, e.g.
with restic or borg, or have it in the institution's backup.

By hand (e.g. before an update): `backup` without a folder makes one more of the rotating backups, with a folder a
separate copy there:

```bash
docker compose exec lca-wrench python -m lca_wrench.server backup
docker compose exec lca-wrench python -m lca_wrench.server backup /backups/before-update-$(date +%F)
```

Each SQLite file in the copy is consistent on its own. For a copy that is consistent across all files of a project at
one moment, stop the server for the copy (`docker compose stop`, copy `data/`, `docker compose start`) or use a
file-system snapshot (LVM, ZFS, btrfs). To restore, stop the server and put the folder back as `data/`.

## Deploying by git push

For a test server: `scripts/server-autodeploy.sh` follows one branch of the repository and deploys each new commit,
so developers deploy with `git push` and nobody needs a login on the server. Set up once on the server, in the
crontab of the user running Docker (the checkout must hold no own changes: it is reset to the branch):

```bash
git clone https://github.com/lca-wrench/lca-wrench.git ~/lca-wrench
crontab -e   # add:
*/3 * * * * LCAW_SRC=$HOME/lca-wrench LCAW_DIR=$HOME/lcaw-server LCAW_BRANCH=deploy/test $HOME/lca-wrench/scripts/server-autodeploy.sh
```

`LCAW_DIR` is the folder with `docker-compose.yml`, `server.env` and `data/`. Then deploy with

```bash
git push --force origin HEAD:deploy/test
```

Within a few minutes the server makes a backup (one of the rotating ones), builds the image, restarts and waits for
the health check. If the image does not build or the new version does not come up, the previous one keeps or starts
running again. A changed `mcp/` also rebuilds the Claude Desktop extension (needs Node.js 20+ on the server). The
admin page shows the deployed commit under «Version», a failed deploy with its log; for scripts and Claude, an
administrator's access token gets the same from `/gw/api/me` (`deploy`). The full log is in `LCAW_DIR/deploy.log`.
A commit that failed is not tried again: push a new one. To go back, push the earlier commit.

Whoever can push to the branch runs code on the server: give the branch only to people who may do that (GitHub:
branch protection), and use it for test servers. On a production server, deploy releases by hand after reading them.

## Sizing

| | per active worker | note |
|---|---|---|
| BAFU 2025/2026 | 0.3-0.5 GB RAM | opens in seconds |
| ecoinvent 3.x | 1-2 GB RAM | first opening: factorization, up to 1-2 min |
| Monte Carlo run | + 0.2-0.5 GB (BAFU) / 1-2 GB (ecoinvent) per process | `LCA_WRENCH_MC_JOBS` runs × `LCA_WRENCH_MC_MAX_WORKERS` processes |
| disk per project copy | ~0 with copy-on-write, else 0.4 GB (BAFU) / 2-4 GB (ecoinvent) | plus the users' models |

Rule of thumb: RAM = 2 GB for the system and gateway + `LCA_WRENCH_MAX_WORKERS` × 2 GB (ecoinvent) + the Monte
Carlo processes (`LCA_WRENCH_MC_JOBS` × `LCA_WRENCH_MC_MAX_WORKERS` × up to 2 GB with ecoinvent), and the
container's `mem_limit` a little below the machine's RAM. A group of 10-20 people, of whom 4-6 work at the same time,
fits on 8 cores, 16 GB RAM and 200 GB of disk (XFS or btrfs for copy-on-write copies). More users mean more parallel
workers: raise `LCA_WRENCH_MAX_WORKERS` with the RAM. Users beyond the limit get «the server is busy» until a worker is
idle; idle workers stop after `LCA_WRENCH_IDLE_MINUTES`.

## Settings

| Variable | Default | |
|---|---|---|
| `LCA_WRENCH_PUBLIC_URL` | – | `https://lca.example.org`; Host and Origin are checked against it |
| `LCA_WRENCH_TRUST_PROXY` | 0 | 1 behind the reverse proxy (client address from `X-Forwarded-For`) |
| `LCA_WRENCH_SECURE_COOKIES` | 1 | 0 only for plain http on localhost |
| `LCA_WRENCH_ADMIN_USER`, `_PASSWORD` | – | first administrator, if no account exists; empty password: a random one in the log |
| `LCA_WRENCH_MAX_WORKERS` | 4 | processes at once |
| `LCA_WRENCH_IDLE_MINUTES` | 30 | idle processes stop after this |
| `LCA_WRENCH_MC_MAX_WORKERS` | 4 | processes per Monte Carlo run (16 on the desktop) |
| `LCA_WRENCH_MC_JOBS` | 2 | Monte Carlo runs at once on the whole server |
| `LCA_WRENCH_MAX_BODY_MB` | 32 | largest upload |
| `LCA_WRENCH_IMPORTS` | none | `account`: users may import BAFU 2026 / ecoinvent with their own account; any other value means none |
| `LCA_WRENCH_DATA` | /data | accounts and projects |
| `LCA_WRENCH_TEMPLATES` | /templates | background projects (read-only) |
| `LCA_WRENCH_LANG` | en | `de`: server messages in German when the browser does not say |
| `LCA_WRENCH_BACKUP_DIR` | – | nightly backups into this folder (outside `LCA_WRENCH_DATA`); empty: none |
| `LCA_WRENCH_BACKUP_HOUR` | 3 | the hour (server time) after which the nightly backup runs |
| `LCA_WRENCH_BACKUP_KEEP` | 7 | backups kept |

## Trying it without Docker

On a Mac or Linux machine with the development setup (README, «Setting up on another computer»):

```bash
.venv/bin/pip install -r requirements-server.txt   # or: uv pip install -r requirements-server.txt
LCA_WRENCH_DATA=/tmp/lcaw-data LCA_WRENCH_TEMPLATES="$HOME/Library/Application Support/Brightway3" \
LCA_WRENCH_PUBLIC_URL=http://127.0.0.1:8080 LCA_WRENCH_SECURE_COOKIES=0 \
LCA_WRENCH_ADMIN_USER=admin \
.venv/bin/python -m lca_wrench.server serve --host 127.0.0.1 --port 8080
```

The temporary password of `admin` is in the output. Open http://127.0.0.1:8080, log in, set a new password; on
«Administration» create accounts and a team. Here your own Brightway folder serves as templates folder: it is only
read (new projects are copies in `/tmp/lcaw-data`). To start again from nothing, stop the server and delete
`/tmp/lcaw-data`.

Uploads go to the gateway first and are limited to `LCA_WRENCH_MAX_BODY_MB` (32 MB): EXIOBASE and REX files are
larger, those come by download from within LCA Wrench (or raise the limit, also in the reverse proxy).

## Limits

- No single sign-on yet (accounts are managed in LCA Wrench). Adding SSO later means putting the institution's login
  (e.g. via the reverse proxy) in front of the gateway's session handling.
- One project per team. A team that needs two projects gets two teams.
- Comparisons across projects (versions, BAFU ↔ ecoinvent) work between the projects of one workspace: in the private
  workspace between your own projects (e.g. a BAFU and an ecoinvent copy), not in a team project.
- The undo history of a team project is shared by its editors.
- premise scenarios are not offered on the server (premise runs in its own Python environment in the app folder).
- Not yet tested on a real Docker host for this release: the image, the compose file and the setup container were
  written and the gateway with real worker processes is tested end to end (`tests/test_server.py`), but `docker compose
  up` itself still needs a first run on a Linux server.
