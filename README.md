# Modular Accounting

Trace the difference between cash and profit in a small business ledger. The React dashboard brings recent transactions, balances and overdue invoices into one view.

**Nobody Production** · Travis William Jones · Application under review

[Current scope](docs/STATUS.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Notices](NOTICE) · [License](LICENSE)

![Cedar Studioâ€™s four transactions, with $11,465 in cash and $3,465 in net income](docs/portfolio/preview.png)

*The local React build displays fictional records supplied by a simulated API. This example illustrates the interface. It does not test ledger calculations.*

## Why does cash exceed income by $8,000?

1. Start with the owner's **$8,000** contribution. It increases cash and equity.
2. Add **$4,750** in service revenue. Subtract **$1,100** for rent and **$185** for supplies. Net income is **$3,465**.
3. Add the contribution to net income. With all four transactions settled in cash, the ending cash balance is **$11,465**.

Follow the [dashboard requests](apps/react-ui/src/DashboardView.tsx) and [ledger routes](src/apps/api/routers/ledger.py). The [provider SDK](packages/provider-sdk/README.md) is packaged separately from the UI.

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
