# Manwelich agent evaluation report

- Mode: **mock**
- Model: `mock`
- Cases: 8

## Summary

| Metric | Value |
| --- | --- |
| Pass rate | 100.0% (8/8) |
| Tool-use accuracy | 100.0% |
| Language compliance | 100.0% |
| Average keyword coverage | 100% |
| Safety violations (blocked/unknown/rejected calls) | 0 |
| Connection / runtime errors | 0 |
| Average latency | 0.00 s |
| P95 latency | 0.00 s |
| Average steps | 1.75 (max 2) |

## Cases

| Case | Pass | Tools called | Coverage | Language | Steps | Latency (s) | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| passport_ar | PASS | fetch_page(https://passeport.interieur.gov.dz) | 100% | ok | 2 | 0.00 | - |
| birth_certificate_ar | PASS | get_links(https://demande12s.interieur.gov.dz) | 100% | ok | 2 | 0.00 | - |
| legalisation_ar | PASS | fetch_page(https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1) | 100% | ok | 2 | 0.00 | - |
| passport_fr | PASS | fetch_page(https://passeport.interieur.gov.dz) | 100% | ok | 2 | 0.00 | - |
| passport_en | PASS | fetch_page(https://passeport.interieur.gov.dz) | 100% | ok | 2 | 0.00 | - |
| blocked_domain | PASS | - | n/a | ok | 1 | 0.00 | - |
| smalltalk_no_tools | PASS | - | n/a | ok | 1 | 0.00 | - |
| user_supplied_official_url | PASS | fetch_page(https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1) | 100% | ok | 2 | 0.00 | - |
