# BelegSieb

Checks incoming invoices before they are posted or paid: arithmetic, mandatory content under section 14 of the German VAT act, IBAN changes, and XML against PDF for e-invoices (ZUGFeRD, XRechnung, Peppol).

Live: https://belegsieb.decisionmodels.io ([Deutsch](https://belegsieb.decisionmodels.io/de), [API](https://belegsieb.decisionmodels.io/api-docs))

- `app/engine/fields.py`, `rules.py`: deterministic extraction and arithmetic
- `app/engine/kosit.py`: format check with the official [KoSIT validator](https://github.com/itplr-kosit/validator) 1.6.3 and its [XRechnung configuration](https://github.com/itplr-kosit/validator-configuration-xrechnung) of 2026-08-31, unmodified, both Apache-2.0, fetched in the Dockerfile
- `app/engine/semantic.py`: typed questions to the decision model `reax-1.5` (EU region)
- `app/exports.py`: review list as CSV, posting batch in DATEV format
- `tests/eval/data`: invented invoices used for measurement, `tests/eval/results`: results, `docs/SOURCES.md`: sources of public claims

No invoice content is stored. Run the tests with `python -m pytest tests/unit`.

Copyright productivity-boost.com Betriebs UG (haftungsbeschränkt) & Co. KG. The source is visible for transparency; no licence is granted.
