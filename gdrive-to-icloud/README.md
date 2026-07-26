# Google Drive → iCloud Drive migration

A command-line tool that copies your Google Drive files and folders into iCloud
Drive, preserving the folder structure and converting Google-native documents
into Office/PDF formats along the way.

- **Google Docs** → `.docx`
- **Google Sheets** → `.xlsx`
- **Google Slides** → `.pptx`
- **Google Drawings** → `.pdf`
- Everything else (photos, PDFs, zips, …) is copied byte-for-byte.

Runs are **resumable**: progress is recorded in a manifest, so if the transfer
is interrupted you can run the same command again and it picks up where it left
off. Access to Google Drive is **read-only** — nothing in your Drive is
modified or deleted.

## How it works

1. Authenticate to Google Drive (OAuth) and iCloud.
2. Walk the Drive tree, folders first.
3. Recreate each folder in iCloud, download each file to a temp location, then
   upload it to iCloud and delete the temp copy.
4. Record every completed file in `migration_manifest.json`.

> **Note on iCloud:** Apple publishes no official API for iCloud Drive, so this
> tool uses the community [`pyicloud`](https://github.com/picklepete/pyicloud)
> library, which talks to the same private endpoints as the iCloud web app. It
> works well but is unofficial and can break if Apple changes those endpoints.

## Setup

### 1. Install dependencies

```bash
cd gdrive-to-icloud
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Get Google Drive API credentials

1. Go to the [Google Cloud Console](https://console.cloud.google.com/).
2. Create (or pick) a project and **enable the Google Drive API**.
3. Under **APIs & Services → Credentials**, create an **OAuth client ID** of
   type **Desktop app**.
4. Download the JSON and save it as `credentials.json` next to this README.

On first run a browser window opens for you to grant read-only Drive access; the
resulting token is cached in `token.json`.

### 3. iCloud credentials

Provide your Apple ID with `--apple-id you@icloud.com` (or set
`ICLOUD_APPLE_ID`). You'll be prompted for the password (or set
`ICLOUD_PASSWORD`) and, on first login, a **two-factor code** from your Apple
devices. The trusted session is cached so you won't be asked every run.

## Usage

Preview everything that would be migrated (no downloads, no uploads):

```bash
python -m gdrive_to_icloud --dry-run
```

Migrate all of *My Drive* into an iCloud folder called `Google Drive Migration`:

```bash
python -m gdrive_to_icloud --apple-id you@icloud.com
```

Migrate just one top-level Drive folder to a custom destination:

```bash
python -m gdrive_to_icloud \
  --apple-id you@icloud.com \
  --source-folder "Work Documents" \
  --dest-folder "From Google/Work"
```

### Options

| Flag | Description | Default |
| --- | --- | --- |
| `--apple-id` | Apple ID email (or `ICLOUD_APPLE_ID`) | — |
| `--source-folder` | Name of a top-level Drive folder to migrate | all of My Drive |
| `--dest-folder` | Destination folder inside iCloud Drive | `Google Drive Migration` |
| `--credentials` | Google OAuth client secrets JSON | `credentials.json` |
| `--token` | Where to cache the Google token | `token.json` |
| `--manifest` | Resumable-progress file | `migration_manifest.json` |
| `--work-dir` | Temp directory for downloads | system temp dir |
| `--dry-run` | List what would be migrated, do nothing | off |

## Finding duplicate photos

A companion tool finds duplicates — great to run on a Google Takeout export (or
any downloaded folder) *before* uploading, so you don't fill iCloud with copies.

Two levels:

- **Exact** — byte-for-byte identical files (e.g. the same photo in both Google
  Drive and Google Photos). Uses SHA-256; zero false positives. No extra
  dependencies.
- **Near** — the same picture resized or re-compressed so the bytes differ but
  it looks identical. Uses a perceptual hash (needs `Pillow` + `imagehash`).

It's **read-only by default** (reports groups). Add an action to reclaim space,
keeping one file per group:

```bash
# Report exact duplicates in a folder
python -m gdrive_to_icloud.dedupe ~/Takeout --images-only

# Also catch resized/re-compressed near-duplicates
python -m gdrive_to_icloud.dedupe ~/Takeout --images-only --mode both

# Actually reclaim space: move duplicates into a quarantine folder (reversible)
python -m gdrive_to_icloud.dedupe ~/Takeout --mode both --action move \
  --quarantine ~/duplicate_photos
```

| Flag | Description | Default |
| --- | --- | --- |
| `--mode` | `exact`, `near`, or `both` | `exact` |
| `--images-only` | Only consider image files | off |
| `--threshold` | Near-duplicate sensitivity (max differing bits) | `4` |
| `--action` | `report` (read-only), `move`, or `delete` | `report` |
| `--quarantine` | Where `move` relocates duplicates (layout preserved) | `duplicates_quarantine` |

`move` mirrors each duplicate's path under the quarantine folder, so you can
inspect and restore before committing to deletion.

## A note on Google Photos vs. Google Drive

Google Photos is a **separate service** from Google Drive with its own storage,
so the main migration tool (which reads Drive) does not see your Google Photos
library. And iCloud **Photos** is not the same as iCloud **Drive** — copying
image files into iCloud Drive gives you files in a folder, not entries in your
Photos library (no albums, faces, or Memories).

For a true Google Photos → iCloud Photos move, the most reliable route is the
**official transfer**: takeout.google.com → *"Transfer to another service"* →
iCloud Photos. Export your library with Google Takeout, run the dedupe tool on
it, and either use that official transfer or import the cleaned folder into
Photos via the Apple Photos app / iCloud for Windows.

## Limitations

- **Shared Drives / "Shared with me"** are not included — only files you own in
  My Drive. (The Drive query can be extended if you need them.)
- Google Drive allows two files with the same name in one folder; iCloud does
  not. The second upload may overwrite or be renamed by iCloud.
- Very large libraries take a long time and use temporary local disk equal to
  the largest single file at any moment.
- Google file *revisions* and comments are not carried over — only the current
  exported version.
