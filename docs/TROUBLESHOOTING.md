# CAVT troubleshooting

Run `make doctor` for read-only checks. It reports each check as `PASS` or
`FAIL`, hides environment values, never sends a request to Gemini, and does
not print imported file contents. A manifest failure is reported by row number.

| Symptom | Likely cause | Fix to suggest |
| --- | --- | --- |
| Docker permission denied, or sudo needs a terminal | The current shell cannot authenticate to the Docker daemon. | Run `sudo env HOME=/home/yocto docker compose up --build -d` from the repository root. |
| App exits or reranker unavailable | `sudo` changed `HOME`, so the Hugging Face model cache is not mounted. | Keep `HOME=/home/yocto`: `sudo env HOME=/home/yocto docker compose up --build -d`. |
| Port 5433 refused | The local PostgreSQL service is stopped. | `sudo env HOME=/home/yocto docker compose up -d postgres` |
| Extractive answers only | `ANSWER_MODE`, `GEMINI_ENABLED`, or the API key is unset/disabled. Imported data also blocks external processing unless explicitly approved. | Check the root `.env`; `make doctor` prints only whether values are set/missing. If using an approved synthetic dataset, set `ANSWER_MODE=gemini`, `GEMINI_ENABLED=true`, and a non-empty `GEMINI_API_KEY`, then run `sudo env HOME=/home/yocto docker compose up -d app`. Never paste the key into logs or chat. |
| Gemini returns 429 | The provider quota or rate limit was reached. | Wait for quota reset. CAVT falls back to extractive answers; do not retry in a loop. |
| Imported files are not visible | The app may use the wrong `CAVT_DATASET`; the manifest may have blank permissions or ACL names that do not match existing users/roles. | Run `make doctor`. It reports affected manifest row numbers without displaying titles, IDs, ACL names, or file contents. Correct those rows and run `make import DIR=incoming ARGS=--dry-run`, then `make import DIR=incoming`. |
| A scanned page is empty | Tesseract, Poppler, or Arabic/English language data is missing. | Install locally with `sudo apt-get update && sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng`. The Docker image includes these packages; rebuild with `sudo env HOME=/home/yocto docker compose build app`. |
| Import fails | The manifest may have invalid columns, a bad row, an escaping/missing path, or an unsupported file type. | Run `make import DIR=incoming ARGS=--dry-run`; the report identifies the failing row. Fix the manifest/path/file type and dry-run again. |

## Return to the synthetic demo dataset

Set `CAVT_DATASET=synthetic` in the root `.env`, then restart only the
application:

```bash
sudo env HOME=/home/yocto docker compose up -d app
```

This selects the synthetic database again without deleting either database or
the Docker volume. Do not use `docker compose down -v` to switch datasets.
