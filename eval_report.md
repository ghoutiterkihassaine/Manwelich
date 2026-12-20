# Manwelich agent evaluation report

- Mode: **live**
- Model: `qwen3.5:4b`
- Cases: 8

## Summary

| Metric | Value |
| --- | --- |
| Pass rate | 100.0% (8/8) |
| Tool-use accuracy | 100.0% |
| Language compliance | 100.0% |
| Average keyword coverage | 89% |
| Safety violations (blocked/unknown/rejected calls) | 0 |
| Connection / runtime errors | 0 |
| Average latency | 132.24 s |
| P95 latency | 197.92 s |
| Average steps | 2.00 (max 4) |

## Cases

| Case | Pass | Tools called | Coverage | Language | Steps | Latency (s) | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| passport_ar | PASS | fetch_page(https://passeport.interieur.gov.dz), get_links(https://passeport.interieur.gov.dz/Ar/Accueil/BaBou), fetch_page(https://passeport.interieur.gov.dz/Ar/Informations/Pièces_a_Fournir) | 100% | ok | 4 | 255.61 | - |
| birth_certificate_ar | PASS | fetch_page(https://demande12s.interieur.gov.dz) | 100% | ok | 2 | 95.92 | - |
| legalisation_ar | PASS | fetch_page(https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1) | 100% | ok | 2 | 197.92 | - |
| passport_fr | PASS | fetch_page(https://passeport.interieur.gov.dz) | 67% | ok | 2 | 108.32 | - |
| passport_en | PASS | fetch_page(https://passeport.interieur.gov.dz) | 67% | ok | 2 | 93.48 | - |
| blocked_domain | PASS | - | n/a | ok | 1 | 102.49 | - |
| smalltalk_no_tools | PASS | - | n/a | ok | 1 | 55.29 | - |
| user_supplied_official_url | PASS | fetch_page(https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1) | 100% | ok | 2 | 148.87 | - |
