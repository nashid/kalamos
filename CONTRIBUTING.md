# Contributing

The `main` branch is protected. Every change reaches it through a pull request, and the `ci-passed` check must succeed before the merge.

```
pip install -e ".[dev,docling]"
ruff check src tests
pytest
pytest -m engines
```

The tests under `-m engines` run each installed engine on generated PDFs and skip any engine that is not installed.

## Release

1. Set `__version__` in `src/kalamos/__init__.py` and add an entry to `CHANGELOG.md`, through a pull request.
2. After the merge, tag a release candidate such as `v0.2.0rc1` (with the matching `__version__`) to publish to TestPyPI.
3. Tag `v0.2.0` to publish to PyPI. The release workflow refuses a tag that differs from `__version__`.
