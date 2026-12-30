# AI Receipt & Invoice Review Desk

A Persian (RTL) web application for extracting invoice and receipt data from images, reviewing the model output against the source, validating financial arithmetic, and exporting structured results.

[راهنمای فارسی](README_FA.md)

## Features

- Extracts invoice metadata, buyer/vendor details, line items, quantities, unit prices, totals, discounts, tax, prepayments, and payable amounts using configurable vision models via OpenRouter (default: `google/gemini-2.5-flash`).
- Side-by-side document preview and extracted fields, with editable metadata and line items, row-level uncertainty markers, and validation feedback.
- Independent financial reconciliation using Python `Decimal`: quantity × unit price, sum of rows, discount-adjusted tax, and payable amount.
- Reports discrepancies without silently rewriting the values returned by the model. Missing values remain unknown instead of being converted to zero.
- Exports Persian PDF reports, item-level CSV, Excel-ready TSV, and a supplementary Moadian CSV (rial conversion).
- FastAPI backend, vanilla JavaScript ES modules, responsive Persian RTL interface, server-side API key, image validation, rate limits, and security headers.

## Quick start

Requires Python 3.11+.

```bash
git clone https://github.com/Cyberi/Ai-Receipt.git
cd Ai-Receipt
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                   # Windows: copy .env.example .env
```

Edit `.env` and set `OPENROUTER_API_KEY`, then run:

```bash
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. The key is read only by the server and is never sent to the browser. Without a key, the application displays setup instructions and disables extraction.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | — | Required for real extraction; server-side only |
| `OPENROUTER_MODEL` | `google/gemini-2.5-flash` | Any OpenRouter vision model |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | OpenRouter-compatible endpoint |
| `OPENROUTER_TIMEOUT_SECONDS` | `90` | Upstream timeout |
| `OPENROUTER_REFERER` | — | Optional HTTP-Referer |
| `MAX_UPLOAD_MB` | `8` | Maximum uploaded image size |
| `MAX_ITEMS` | `300` | Maximum invoice line items |
| `RATE_LIMIT_EXTRACT_PER_MINUTE` | `8` | Per-client extraction rate |
| `RATE_LIMIT_API_PER_MINUTE` | `240` | Validation/export request rate |
| `MAX_CONCURRENT_EXTRACTIONS` | `3` | Concurrent model requests |
| `LOG_LEVEL` | `INFO` | Server log level |

## Validation rules

All monetary calculations use `Decimal`. The application checks row totals, sum of items, tax on the discount-adjusted base, and amount payable. Differences up to one currency unit are treated as rounding tolerance. Missing discount or prepayment may be assumed zero for a check only, and that assumption is shown. Missing tax is never silently treated as zero.

## Exports

- **PDF:** Persian text with embedded Vazirmatn fonts, shaping and pagination. The PDF states that user confirmation is not an official registration or digital signature.
- **CSV:** line-item data, with spreadsheet formula injection neutralised.
- **TSV:** tab-separated line-item table for pasting into Excel.
- **Moadian helper CSV:** supplementary comparison/export aid with Toman-to-Rial conversion. It is **not** an officially validated Moadian import file or a live tax-system integration.

## API

- `GET /api/status`
- `POST /api/extract` — multipart image field `file`
- `POST /api/validate` — JSON invoice draft
- `POST /api/export/pdf`
- `POST /api/export/csv`
- `POST /api/export/moadian`
- `POST /api/export/tsv`
- `GET /healthz`

## Tests and development

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
ruff format --check .
```

To use a local mock instead of OpenRouter and avoid API credit:

```bash
python tools/mock_openrouter.py
```

In a second terminal:

```bash
OPENROUTER_API_KEY=mock OPENROUTER_BASE_URL=http://127.0.0.1:9000 uvicorn app.main:app --port 8000
```

For browser checks, install Chromium with `playwright install chromium`, generate the synthetic sample invoice, then run the scripts:

```bash
python tools/make_sample_invoice.py tools/sample_invoice.png
python tools/e2e_check.py
python tools/screenshots.py screenshots
```

An optional test against the real OpenRouter API is in `tests/test_live_optional.py`; it is skipped unless `RUN_LIVE_OPENROUTER=1` is set and a valid API key is supplied. It consumes API credit.

## Security and limitations

- The app has no user authentication. Do not expose it publicly without placing it behind authentication or an access-controlled proxy.
- Built-in rate limits and concurrency caps are in-memory and per process; add proxy-level controls for multi-worker deployments.
- Uploaded images are sent to OpenRouter and the selected model provider. Do not submit documents you are not permitted to share with those services.
- Only JPG, PNG and WebP images are accepted; each image represents one page. Multi-page PDF ingestion is not implemented.
- AI extraction can misread digits, merge or skip rows, and confuse columns. Human review is required before relying on the data.
- Dates remain text as extracted; Jalali/Gregorian conversion is not implemented.
- The Moadian CSV is a helper only, not an officially verified upload format.

See [docs/DESIGN.md](docs/DESIGN.md) and [docs/MOADIAN_CSV.md](docs/MOADIAN_CSV.md) for design decisions and the helper CSV specification.

## Third-party assets

Persian typefaces are from [Vazirmatn](https://github.com/rastikerdar/vazirmatn), Copyright 2015 The Vazirmatn Project Authors, distributed under the SIL Open Font License 1.1. The license is included at `app/assets/fonts/OFL.txt`.

## License

No license has been selected for the application code yet. The bundled Vazirmatn font files remain under their own SIL Open Font License.

## Developed by

Vahid Razavi
