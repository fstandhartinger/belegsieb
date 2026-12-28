# Sources for public claims (read on 28 December 2026)

- Dext UK price page: GBP 24.17 a month billed annually (250 documents, 5 users, excl. VAT); US page USD 25.21.
- Klippa SpendControl price page: EUR 95 a month (4,000 invoices a year, 10 users), EUR 275 a month (12,000 a year, 30 users); approval workflow EUR 50 extra; accounting integration from EUR 50.
- Stampli: price on request only.
- DATEV posting batch: developer.datev.de, header 700, category 21, version 13.
- E-invoicing dates: DIHK, 16 December 2026 (mandatory issue from 1 January 2027 above EUR 800,000 turnover in 2026, others may use PDF with consent until the end of 2027, receiving mandatory since 2025).
- Accuracy: `tests/eval/results/set2_blind_live_20261228.json`. 60 invented invoices written without knowledge of the code, one single run: 34 of 35 planted defects found, 28 of 30 correct invoices without a flag. Later changes were tuned on this set, so it must not be quoted for newer versions as a blind result.

## E-invoice page (read 28 Dec 2026)
- Validator 1.6.3 and configuration 2026-08-31: releases on github.com/itplr-kosit (Apache-2.0). Coverage of profiles: `scenarios.xml` of the configuration.
- Error types and their effect: DATEV "E-Rechnung validieren"; IHK Köln and Ebner Stolz on the BMF letters of 15 Oct 2025 and 15 Oct 2026.
- ZUGFeRD from 2.0.1 without MINIMUM and BASIC-WL, XML decisive: Sage on the BMF letter of 2024 (Rn. 25, 30 to 32), IHK Oldenburg. Exceptions (EUR 250, small businesses) and duty to receive: IHK Oldenburg.
- Measured 28 Dec 2026: 86 of 86 files of the official XRechnung test suite 2026-08-31 pass the format check as expected.
