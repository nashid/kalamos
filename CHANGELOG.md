# Changelog

## 0.1.1

- MinerU runs its vision-language model locally even when its own configuration names a remote VLM server.
- The README states that the engines run neural models, that MinerU runs a vision-language model, and that the engines download their weights on first use.

## 0.1.0

First release.

- Converts a PDF to markdown with MinerU, marker or docling, tried in that order, and checks every page against the text layer of the PDF.
- Checks coverage, precision, reading order, run-together words and numbers, and reports the status of each page in a JSON report.
- Restores lines that an engine dropped from the text layer, and never restores a changed number.
- Checks scanned pages against an embedded OCR layer or an independent Tesseract reading.
- Provides the `kalamos convert`, `kalamos check` and `kalamos backends` commands.
