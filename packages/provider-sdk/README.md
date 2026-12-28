# Modular Accounting provider SDK

This Python package defines interfaces for accounting providers. Start with its [project metadata](pyproject.toml) and the [evidence types](src/modular_accounting_provider_sdk/evidence.py). Work against a fictitious ledger and keep all external services disconnected while testing.

Build from this directory with `python -m build --wheel` in a disposable environment with the build frontend installed. A successful package build does not validate provider credentials, tax rules or ledger accuracy.
