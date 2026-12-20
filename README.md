# web-vault-mcp

**English** · [Deutsch](README.de.md)

A local MCP server (stdio) that keeps credentials for websites and web APIs (Jira, Confluence, GitHub, GitLab, Wrike, ...) in the Windows Credential Manager. Claude Code reaches the sites through three tools (`list_sites`, `web_read`, `web_write`) but never sees the tokens.

## Threat model

Tokens are only entered, hidden, in your own window or terminal, are stored in the Credential Manager and are inserted by the server only when it sends a request. Responses and error messages are scrubbed of token variants, and `site`/`path` cannot point to another address (no token leaks to other hosts). Every write must be confirmed individually. You are **not** protected against a deliberately malicious program running as the same Windows user: the Credential Manager is readable by every process of that user. The deny rules below are a hurdle against that, not a lock; real separation would need a separate Windows user.

## Installation

Requirements: Windows 10/11 (x64). Python is not needed; it is included in the setup.

1. Download `web-vault-setup-<version>.exe` from the [releases page](https://github.com/WolfTasks/web-vault-mcp/releases). Optionally compare the checksum: `certutil -hashfile web-vault-setup-<version>.exe SHA256` against the `.sha256` file.
2. Run the setup. It is not signed (yet), so Windows SmartScreen shows "Windows protected your PC": **More info → Run anyway**.
3. It installs for your user only, without admin rights, to `%LOCALAPPDATA%\Programs\web-vault-mcp`.
4. If Claude Code is installed, the setup offers **"Register with Claude Code"**. It runs:
   ```bat
   claude mcp add --scope user web-vault -- "%LOCALAPPDATA%\Programs\web-vault-mcp\python\python.exe" -m web_vault serve
   ```
   Without the checkbox (or if it fails), run this command yourself. In PowerShell write `"$env:LOCALAPPDATA\Programs\web-vault-mcp\python\python.exe"` instead, since PowerShell does not expand `%LOCALAPPDATA%`.

   The checkbox replaces an existing user-scope entry named `web-vault` (for example a development install). It is ticked by default, so a silent install (`/VERYSILENT`) registers too unless you pass `/TASKS=""`. An update or uninstall ends the web-vault server of a running Claude Code; afterwards reconnect it with `/mcp` or restart Claude Code.
5. You set the [permissions](#permissions) yourself; the setup does not change `~/.claude/settings.json`.

**Updating:** install the new setup over the old one. Saved sites are kept.

**Uninstalling:** via Windows Settings → Apps or the Start menu entry. The uninstaller asks whether to delete all saved sites and their tokens too (default: No) and removes the Claude Code entry if the setup created it.

## Managing sites

**Only in your own window or terminal, not through Claude and not via `!` in Claude Code**, otherwise your input ends up in the conversation.

### Site manager window

Start menu → **web-vault** (or `python -m web_vault gui`). Add sites, edit them, replace tokens, test the connection and remove sites. A **template** (Jira Data Center, Jira Cloud, Confluence, GitHub, GitLab, Wrike) fills in the authentication type and read POST paths and tells you what goes into user and token.

The token field is always masked and cannot be copied. When editing it stays empty; leaving it empty keeps the stored token. At least 8 characters, no leading or trailing spaces, no line breaks (typical paste errors are rejected, not silently fixed).

Window, setup and command line follow the Windows display language (German, otherwise English); `WEB_VAULT_LANG=de` or `en` forces a language.

### Command line

With the setup: `"%LOCALAPPDATA%\Programs\web-vault-mcp\python\python.exe" -m web_vault ...`; in a development install `web-vault ...`.

```bat
web-vault add NAME --url URL --auth bearer|basic|header [--user U] [--header-name H]
        [--description TEXT] [--read-only] [--read-post-path PATH]... [--ca-file PEM] [--proxy URL]
        [--preset jira-dc|jira-cloud|confluence|github|gitlab|wrike]
web-vault list              :: sites without tokens
web-vault test NAME         :: GET /, status code only
web-vault set-secret NAME   :: replace the token
web-vault remove NAME
web-vault purge [--yes]     :: delete all sites including tokens
web-vault gui               :: site manager window
```

`--preset` only sets the `read_post_paths` (POST endpoints that `web_read` allows as reads, e.g. search); `--read-post-path` sets them yourself. `--read-only` blocks `web_write` for the site.

### Recipes

```bat
:: Jira Data Center / Server: personal access token (Bearer)
web-vault add jira --url https://jira.example.com --auth bearer --preset jira-dc --description "Jira DC"

:: Atlassian Cloud (Jira): email + API token (Basic)
web-vault add jira-cloud --url https://YOUR-SITE.atlassian.net --auth basic --user you@example.com --preset jira-cloud

:: Confluence Data Center: PAT (Bearer); Cloud: like Jira Cloud with --auth basic --user
web-vault add confluence --url https://confluence.example.com --auth bearer --preset confluence

:: GitHub: token (Bearer), API host
web-vault add github --url https://api.github.com --auth bearer --preset github

:: GitLab: personal access token as a header ...
web-vault add gitlab --url https://gitlab.example.com --auth header --header-name PRIVATE-TOKEN --preset gitlab
:: ... or as Bearer
web-vault add gitlab --url https://gitlab.example.com --auth bearer --preset gitlab

:: Wrike: permanent token (Bearer)
web-vault add wrike --url https://www.wrike.com --auth bearer --preset wrike
```

Notes: the proxy must not contain credentials in its URL (`user:pass@` is rejected); http, https and socks5 are allowed. Internal certificate authorities with `--ca-file`, a corporate proxy with `--proxy`. For read-only sites, preferably use a token with read rights only and also set `--read-only`.

## Using it from Claude Code

Changing Claude Code's settings and creating the tokens are **your own steps**; Claude does not perform them. The setup creates the MCP entry if you want (see [Installation](#installation)).

### Permissions

In `~/.claude/settings.json`: reads may run without asking, writes may not (`web_write` is deliberately **not** in `allow`; the server asks for confirmation on top of that):

```json
{
  "permissions": {
    "allow": [
      "mcp__web-vault__list_sites",
      "mcp__web-vault__web_read"
    ]
  }
}
```

Note: `web_read` also allows POST to the site's `read_post_paths` (e.g. search), which is then allowed without asking too.

### Deny rules as a hurdle

Against Claude itself reading the Credential Manager. The syntax was checked against the official documentation (https://code.claude.com/docs/en/permissions): `Bash(...)`/`PowerShell(...)` with `*` as a wildcard anywhere, `Bash(cmd:*)` is equivalent to `Bash(cmd *)`; deny is evaluated before ask and allow. The choice of patterns is a suggestion.

```json
{
  "permissions": {
    "deny": [
      "Bash(cmdkey *)",
      "Bash(vaultcmd *)",
      "Bash(*keyring*)",
      "PowerShell(*CredentialManager*)",
      "PowerShell(*Get-StoredCredential*)",
      "PowerShell(*keyring*)",
      "PowerShell(cmdkey *)",
      "PowerShell(vaultcmd *)"
    ]
  }
}
```

- Syntax confirmed: all forms above are valid rule syntax. `Bash(cmdkey:*)` is equivalent to `Bash(cmdkey *)`.
- Unverified suggestion: the two extra `PowerShell(cmdkey *)`/`PowerShell(vaultcmd *)` rules, and how well the patterns hold against concrete bypasses (e.g. `cmdkey.exe` via a path, `sh -c '...'`, Python one-liners without the word `keyring`, access via `ctypes`/`advapi32`).
- The documentation itself says Bash deny rules stop the usual spelling of a command but are **not a security boundary** (other spellings, `bash -c`, absolute paths get around them). The same Windows account can always read the store: **a hurdle, not a lock.**

## Writes and confirmation

`web_write` (POST/PUT/PATCH/DELETE) asks every time before anything is sent:

1. If the client supports elicitation (Claude Code), a form shows site, method, URL and the (scrubbed) body; confirm or decline.
2. Otherwise a Windows dialog opens; the default is "No".
   In container mode it is always the Windows dialog: a process in the container can read the connection key and could otherwise answer the form itself.
3. Decline, cancel or error: nothing is sent. Every attempt that reached the confirmation is logged (one line without body in `%LOCALAPPDATA%\web-vault-mcp\audit.log`), except when the elicitation itself fails with an error. Rejections before that (site read-only, path, header or method not allowed) are not logged.
4. The server follows redirects (3xx) only for GET (same origin, within the base path). After a write it never follows them: Claude gets the status, the Location and a note and can make a new request, which is confirmed again.

This is covered by the tests but must be verified **once live in Claude Code**: a first write against a harmless target, e.g. a comment on a test ticket.

## Container mode (company PCs)

For PCs where Claude Code runs inside an Incus container in WSL and cannot reach Windows directly (WSL in `nat` mode). web-vault then runs as a small local HTTP service on Windows (`127.0.0.1:8765`, protected by a connection key as bearer token) and a reverse SSH tunnel carries it through WSL into the container. Claude in the container sees the same three tools; the site tokens stay in the Windows Credential Manager.

Requirements: WSL with a running `sshd` (key login for your WSL user), an Incus container you can manage (`incus-admin`), and `claude` installed in the container. No admin rights or `sudo` are needed.

Setup: in the web-vault window click **"Container mode ..."** and follow the wizard. It checks the requirements, creates an SSH key and the connection key, adds the key to `~/.ssh/authorized_keys` in WSL, adds an Incus proxy device `web-vault` and registers the `web-vault` MCP server in the container (user scope). Afterwards the service starts at Windows sign-in (autostart value `web-vault-container`). The service never starts WSL itself; it waits until WSL is running and reconnects after a WSL restart. Running the wizard twice is safe. For troubleshooting: `web-vault container run | stop | status`; the log is `%LOCALAPPDATA%\web-vault-mcp\container.log`.

Known limit: the connection key is stored in the container's Claude configuration, so everything running in that container as that user can read it and can call the three tools (write requests still need your confirmation on Windows). Treat the container as part of the trusted side.

Removal: **"Remove container mode"** in the same dialog removes the proxy device, the MCP entry, the `authorized_keys` line, the autostart and the stored key. Run it before uninstalling web-vault; the uninstaller only stops the service and shows the manual cleanup commands.

A checklist for the first test on a real company PC is in [docs/firmenrechner-container-modus-test.md](docs/firmenrechner-container-modus-test.md) (German).

## Development

Requirements: Python >= 3.12 (tested with 3.14).

```bat
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
.venv\Scripts\python -m pytest -q
```

Register a development install with `claude mcp add --scope user web-vault -- C:\ABSOLUTE\PATH\web-vault-mcp\.venv\Scripts\web-vault.exe serve`.

**Smoke test:** `.venv\Scripts\python scripts\smoke_stdio.py [COMMAND ARGS...]` starts the server (without arguments the venv's `web-vault.exe serve`) with an empty test keyring (`PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`), runs `initialize` and `tools/list` and checks that exactly `list_sites`, `web_read`, `web_write` exist.

**Building the setup:** `powershell -File installer\build.ps1` (needs [Inno Setup 6](https://jrsoftware.org/isinfo.php), e.g. `winget install JRSoftware.InnoSetup`). The script downloads the official Python MSI packages from python.org (SHA256 checked), extracts them without installing, installs the dependencies from `installer\requirements.txt` (with hashes) and builds `dist\web-vault-setup-<version>.exe`. `-SkipInstaller` builds only `build\app`. To update dependencies: `pip-compile --generate-hashes --strip-extras --allow-unsafe -o installer\requirements.txt installer\requirements.in`.

**Release:** bump the version in `pyproject.toml`, push the tag `v<version>`; GitHub Actions tests, builds, test-installs and publishes the setup and its checksum as a release.

## Known limitations

- The setup is not signed (SmartScreen warning on first run).
- If the elicitation itself fails with an error, no audit line is written (nothing is sent either way).
- Responses are cut off at 80,000 characters.
- Tokens/passwords only; browser sign-in (OAuth/SSO) is not supported yet.
- GitHub GraphQL is deliberately not provided as a read POST.
- Protection against processes of the same Windows user is only a hurdle (see threat model).

## License

MIT, see [LICENSE](LICENSE).
