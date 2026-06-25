# IELTS Reading — Desktop Build

A packaged (PyInstaller) version of the IELTS Reading practice app.

## Run

Open `dist/IELTS-Reading/IELTS-Reading.exe`.

A console window opens, the local server starts, and your browser opens to
`http://127.0.0.1:8000`. Closing the console window stops the app.

## API key

The **shared build ships a placeholder key**, so the app will return a 401
("Incorrect API key") until you set your own. Edit:

```
IELTS-Reading/_internal/.env
```

Put your real key on the `OPENAI_API_KEY=` line (no quotes), save as plain UTF-8
**without a BOM** (Notepad's "ANSI" or VS Code "UTF-8" — not "UTF-8 with BOM"),
then **restart the app** — the key is read once at startup, so a running instance
won't pick up the change. If you use Drive sync, set your real key *before* the
first sync so the placeholder never gets uploaded.

## Data persistence

The databases and generated passages live inside
`dist/IELTS-Reading/_internal/` (`words.db`, `grammar.db`, `newwords.db`,
`passages/`). New passages, discovered words, cached questions, and per-passage
quiz state (`*.state.json`) are written there and persist between runs. Back up
that folder to keep your progress.

## Google Drive sync (optional)

The app can mirror your data to your own Google Drive so it survives reinstalls
and moves between machines.

**To enable:** click **☁ Sign in to Drive** (top-right in the app). Your browser
opens to Google; sign in and approve. Sync progress is shown in the app
(bottom-left). This writes the credentials to `_internal/drive_config.conf`.

The app starts on **local data only** — Drive interaction is explicit, in the
**Config** tab. There you seed an empty Drive (first time), or, on another computer,
**compare** this machine's data with the Drive backup and choose which to keep;
you can also load your API key from the backup, and sign out / switch account.
Once set up, boosting/decaying words, generating a passage, or submitting answers
triggers a background upload — the UI never waits. A key loaded from Drive applies
live, no restart.

Synced items: `words.db`, `grammar.db`, `newwords.db`, `.env`, and the `passages/`
folder, under `appdrive:IELTS-Reading-data/`. Because `.env` (your OpenAI key) is
included, keep this Drive folder **private** — do not share it.

Until you click Connect Drive, the app simply runs on local data with sync off.

## Rebuild

From the project root:

```powershell
python -m PyInstaller exe/app.spec --distpath exe/dist --workpath exe/build --noconfirm
# Place the readme next to the exe (it can't be bundled into _internal):
Copy-Item "exe/READ ME FIRST.txt" exe/dist/IELTS-Reading/ -Force
```

The three paths hard-coded in `app.spec` (project root, the NLTK `wordnet.zip`
location, and the `rclone.exe` location) must be valid on the build machine.
