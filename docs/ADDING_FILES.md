# Adding files to CAVT

Folder imports are local and offline. Imported documents go to a separate
PostgreSQL database and use extractive answers. The importer never sends their
contents to Gemini, Azure, or another external service.

## 1. Prepare the folder

Place only the files to import under the ignored repository-root `incoming/`
directory. Supported formats are PDF, DOCX, and UTF-8 TXT; scanned PDFs use
local Poppler and Tesseract with Arabic and English data.

Generate a synthetic example set with `make sample-files`. The command refuses
to overwrite a non-empty `incoming/` directory. For a real dataset, prepare
`manifest.csv` yourself; if it is missing, `make import DIR=incoming` creates a
blank-permission `manifest.draft.csv` and imports nothing.

## 2. Describe each file in the manifest

The CSV header is:

```csv
id,source,path,title,kind,department,status,version,supersedes,date,due_date,reply_id,reply_required,allowed_users,allowed_roles
```

Copyable example (replace the placeholder ACL values with actual existing
account or role names before importing):

```csv
id,source,path,title,kind,department,status,version,supersedes,date,due_date,reply_id,reply_required,allowed_users,allowed_roles
<unique-record-id>,shared,shared/procedure-v1.pdf,Records procedure,procedure,Records,approved,1,,2026-01-15,,,,<existing-username>,
<unique-reply-id>,diwan,diwan/correspondence.txt,Response required,correspondence,Records,pending,1,,,,,true,<existing-username>,
```

Use a distinct `id` for every version, and point `supersedes` to the preceding
version's ID in the same `source`. `reply_id`, when present, must identify a
record in that same source. Set `reply_required=true` for correspondence that
needs a reply and has no `reply_id`. Dates use `YYYY-MM-DD`; leave optional
dates blank when unknown. `kind` is the business document kind, not the file
extension.

`allowed_users` contains existing usernames; `allowed_roles` contains existing
role names. Separate multiple names with semicolons. Check the configured
database for the exact names. CAVT denies access by default: if both fields are
blank, no one can read the record. Never guess permissions. The current
installation has `staff` and `reviewer` roles; it has no `finance` role, so the
synthetic finance example is granted to one existing staff account instead.

## 3. Validate and import

From the repository root, run:

```bash
make import DIR=incoming ARGS=--dry-run
make import DIR=incoming
make import DIR=incoming
```

The dry run writes nothing to the database and reports malformed rows, files
that would be imported, skipped, low-confidence OCR pages, and blank ACL rows.
Review every warning and permission before the normal import. Re-running is
safe: identical files and metadata are skipped; changed permissions or
metadata are reconciled, and changed file contents for the same identity and
version are rejected as a conflict.

Select the imported dataset in the root `.env` with
`CAVT_DATASET=imported`, then restart only the app:

```bash
sudo env HOME=/home/yocto docker compose up -d app
```

Do not use `docker compose down -v` to switch datasets. To return to the
synthetic demo, set `CAVT_DATASET=synthetic` and run the same app restart
command. Both databases and the Docker volume remain intact.

## 4. Check access and remove imported data

Sign in as each intended account and check that the file appears in its library,
search results, and citations. Confirm that users without a grant cannot see
the title, search result, answer citation, or follow-up. A blank-ACL row must be
invisible to every account. For scanned PDFs, confirm OCR text is usable; low
confidence is reported, not silently treated as accurate.

Remove imported records, without affecting the synthetic database, with:

```bash
make import-remove
```

This removes imported documents and their dependent records, while retaining
the copied accounts and roles. Switch back to `CAVT_DATASET=synthetic` if the
demo should be active afterward.
