# Modular Accounting

**Application** · Source under review

Explore ledger and closing workflows with sample financial records in a local accounting workspace.

[Current scope](docs/STATUS.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Notices](NOTICE)

## Try a small example

Start with [`src/apps/api/routers/ledger.py`](src/apps/api/routers/ledger.py).

Compare two entries with the same account code using a disposable ledger. Confirm the expected balance and recovery procedure. [The SDK](packages/provider-sdk/README.md) is packaged separately from the UI.

## Scope and data

Use fictional ledgers. The React client lives in apps/react-ui and has its own package scripts. Verify balancing, imports and recovery separately.

Use fictional inputs in a separate workspace. Keep credentials, personal data, exports and backups outside the checkout.

## Check the source

Use Node 24.18 or a compatible later 24.x release and npm. See [package scripts](apps/react-ui/package.json) for the available checks. Start in a clean checkout at the repository root.

```sh
cd apps/react-ui
npm ci --ignore-scripts
npm run build
```

The UI commands run from `apps/react-ui`. From the root use `python scripts/dependencies/verify_container_lock.py` to verify the container inputs. Container resolution targets Linux x86-64 with Python 3.14.

These checks cover selected components. See [validation boundaries](docs/STATUS.md) before using the results to assess a release.

## License

[Apache-2.0](LICENSE) applies to the original project material. Third-party components retain their own terms.
