<p align="center"><img src="assets/logo.svg" alt="kalamos" width="160"></p>

# kalamos

kalamos converts PDF files to markdown and checks every page of the result against the PDF itself. It runs established layout engines (docling, marker and MinerU), scores each page that an engine produces, and keeps the first page that passes. A page that no engine converts faithfully is reported as failed and is never passed off as correct.

kalamos uses no language model and sends no data to any remote service.

Status: alpha. The repository is private until the first release.

## Why

Layout engines lose text without warning. A dropped table row, a figure label that disappears, or a number whose digits change all leave markdown that looks complete. kalamos compares each converted page with what the PDF holds and states, page by page, whether the conversion can be trusted.

## Installation

kalamos needs Python 3.10 or later. Install it from a checkout:

```
pip install -e ".[docling]"
```

marker and MinerU are optional and run as separate command-line tools. Install them as their projects describe, or point kalamos to them with `KALAMOS_MARKER` and `KALAMOS_MINERU`. Tesseract is optional and is used only to cross-check scanned pages. Check what is available with:

```
kalamos backends
```

## Usage

```
kalamos convert paper.pdf -o paper.md --report paper.json
```

| Option | Effect |
| --- | --- |
| `-b, --backends` | Engines in order of preference, default `docling,marker,mineru` |
| `-p, --pages` | 1-based pages, as in `1-3,7` |
| `--report` | Write the per-page JSON report |
| `--no-recover` | Do not restore text that an engine dropped |
| `--strict` | Exit with code 2 if any page fails its checks |
| `--min-coverage`, `--min-order`, `--max-run-together` | Change the thresholds of the checks |

To score markdown produced by another tool against its PDF:

```
kalamos check paper.pdf paper.md
```

## Checks

Each page is compared with a reference built from the text layer of the PDF, after lines that the text layer itself has garbled are removed.

| Check | Fails a page when |
| --- | --- |
| Coverage | Too few words of the reference appear in the output (default 0.85) |
| Precision | Too many words of the output are absent from the reference (default 0.85) |
| Reading order | Words appear in the wrong order (default 0.80) |
| Run-together words | Words are glued together (default at most 0.02) |
| Numbers | A number of the text layer is lost or changed |

When an engine drops text but its other output is sound, kalamos restores the missing lines from the text layer and marks the page as recovered. A changed number is never recovered.

A page with almost no text layer is a scan. kalamos renders it and compares the output with an independent Tesseract reading. The Tesseract text is used only for the comparison and is never copied into the output. A scan that carries an invisible OCR layer is checked against that layer, and the engine that reads the same layer is not allowed to confirm itself.

## Page status

| Status | Meaning |
| --- | --- |
| `passed` | An engine passed every check against the text layer |
| `recovered` | Text dropped by the engine was restored from the text layer |
| `cross-checked` | A scanned page agreed with an independent OCR reading |
| `unverifiable` | No independent reference exists for the page, for example a scan without Tesseract installed |
| `failed` | No engine produced a faithful page |

The JSON report lists, for each page, the status, the chosen engine, the scores of every attempt, the reference used and any notes.

## Privacy

MinerU runs locally with its telemetry disabled, and kalamos never uses the remote parsing service of MinerU. No backend receives an API key from kalamos.

## Development

```
pip install -e ".[dev,docling]"
pytest
```

Tests generate their own PDFs, so no third-party document is stored in the repository.

## License

MIT. See `NOTICE` for the licenses of the engines that kalamos calls and for the code adapted from other projects.
