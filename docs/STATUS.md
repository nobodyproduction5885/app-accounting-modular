# Modular Accounting · Current scope

Explore ledger and closing workflows with sample financial records in a local accounting workspace.

Use fictional ledgers. The React client lives in apps/react-ui and has its own package scripts. Verify balancing, imports and recovery separately.

## Validation boundaries

Start with the [source instructions](../README.md) and the [example or implementation](../src/apps/api/routers/ledger.py). Compare the observed result with the expected behavior before relying on it.

The UI commands run from `apps/react-ui`. From the root use `python scripts/dependencies/verify_container_lock.py` to verify the container inputs. Container resolution targets Linux x86-64 with Python 3.14.

Run `python scripts/check-public-source.py` with Python 3.10 or later for an offline link and inventory check. It does not install dependencies, start a service or validate application behavior.

## Roadmap and limits

The status labels below come from source or project notes. A TODO records an idea without a delivery date or commitment.

- **Source TODO** · Validate account code uniqueness before delegating to the service layer. [Source](../src/apps/api/routers/ledger.py)
- **Source TODO** · Emit metrics or alerts when refresh cadence falls behind schedule. [Source](../src/apps/api/scheduler.py)
- **Source TODO** · Externalize refresh cadence into configuration per organization. [Source](../src/apps/api/scheduler.py)
- **Source TODO** · Implement provider-specific tax rule upsert logic. [Source](../src/apps/api/services/tax_service.py)

## Test references

- [`tests/test_accountant_close_pilot.py`](../tests/test_accountant_close_pilot.py)
- [`tests/test_application_telemetry.py`](../tests/test_application_telemetry.py)
- [`tests/test_arap_service.py`](../tests/test_arap_service.py)

## Reporting results

Record the commit, operating system, tool versions, exact command and observed output. Distinguish source checks from interactive use, installation and release qualification. Mark checks that require unavailable inputs as unverified.
