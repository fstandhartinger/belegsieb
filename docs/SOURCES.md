# Sources for public claims (read on 28 December 2026)

- Dext UK price page: GBP 24.17 a month billed annually (250 documents, 5 users, excl. VAT); US page USD 25.21.
- Klippa SpendControl price page: EUR 95 a month (4,000 invoices a year, 10 users), EUR 275 a month (12,000 a year, 30 users); approval workflow EUR 50 extra; accounting integration from EUR 50.
- Stampli: price on request only.
- DATEV posting batch: developer.datev.de, header 700, category 21, version 13.
- E-invoicing dates: DIHK, 16 December 2026 (mandatory issue from 1 January 2027 above EUR 800,000 turnover in 2026, others may use PDF with consent until the end of 2027, receiving mandatory since 2025).
- Accuracy: `tests/eval/results/set2_blind_live_20261228.json`. 60 invented invoices written without knowledge of the code, one single run: 34 of 35 planted defects found, 28 of 30 correct invoices without a flag. Later changes were tuned on this set, so it must not be quoted for newer versions as a blind result.
