<p align="center"><img src="https://raw.githubusercontent.com/nashid/kalamos/main/assets/logo.svg" alt="kalamos" width="160"></p>

# kalamos

kalamos converts PDF files to markdown and checks every page of the result against the PDF itself. It runs established layout engines (MinerU, marker and docling), scores each page that an engine produces, and keeps the first page that passes. A page that no engine converts faithfully is reported as failed and is never passed off as correct.

The checks use no machine learning model. The engines run neural models locally, and MinerU runs a vision-language model. Engines download their model weights on first use, and kalamos sends no document content to a remote service.

Status: alpha.

## Why

Layout engines lose text without warning. A dropped table row, a figure label that disappears, or a number whose digits change all leave markdown that looks complete. kalamos compares each converted page with what the PDF holds and states, page by page, whether the conversion can be trusted.

## Installation

kalamos needs Python 3.10 or later.

```
pip install kalamos
```

kalamos tries MinerU first, then marker, then docling. MinerU and marker run as separate command-line tools, and docling runs inside the kalamos process. Install the engines you want:

```
uv tool install "mineru[core]"
uv tool install marker-pdf
pip install "kalamos[docling]"
```

kalamos finds `mineru-kit` and `marker_single` on the `PATH`, or at the paths given in `KALAMOS_MINERU` and `KALAMOS_MARKER`. An engine that is not installed is skipped. Tesseract is optional and is used only to cross-check scanned pages. Check what is available with:

```
kalamos backends
```

## Usage

```
kalamos convert paper.pdf -o paper.md --report paper.json
```

| Option | Effect |
| --- | --- |
| `-b, --backends` | Engines in order of preference, default `mineru,marker,docling` |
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

Each engine runs on the local machine. kalamos never passes `--remote` to MinerU, disables its telemetry, and clears `MINERU_MODEL_VLM_SERVER_URL`, so the vision-language model of MinerU runs locally even when the MinerU configuration names a remote server. No backend receives an API key from kalamos.

The engines download their model weights on first use, from Hugging Face or ModelScope. These downloads send no document content.

## Development

```
pip install -e ".[dev,docling]"
pytest
```

Tests generate their own PDFs, so no third-party document is stored in the repository.

## License

kalamos is released under the MIT License. `src/kalamos/garble.py` is adapted from marker under the Apache License 2.0, and the number pattern in `src/kalamos/checks.py` is adapted from pdfmux under the MIT License. `NOTICE` records the changes, and `LICENSES` holds both license texts.

kalamos does not bundle or download any engine, model or weight. Each engine carries its own license, which applies to whoever installs it:

| Engine | License |
| --- | --- |
| [MinerU](https://github.com/opendatalab/MinerU) | Apache 2.0 with additional terms. An organization above 100 million monthly active users or USD 20 million monthly revenue needs a commercial license, and an online service built on MinerU must state that it uses MinerU. |
| [marker](https://github.com/datalab-to/marker) | Code under Apache 2.0. Model weights under a modified AI Pubs OpenRAIL-M license, free for research, personal use and startups under USD 5 million in funding or revenue. Other commercial use needs a license from Datalab. |
| [docling](https://github.com/docling-project/docling) | MIT |

The JSON report names the engine that produced each page, so a service built on kalamos can state which engines it used.
