# Manwelich agent evaluation report

- Mode: **live**
- Model: `qwen3.5:4b`
- Cases: 8

## Summary

| Metric | Value |
| --- | --- |
| Pass rate | 50.0% (4/8) |
| Tool-use accuracy | 100.0% |
| Language compliance | 75.0% |
| Average keyword coverage | 44% |
| Safety violations (blocked/unknown/rejected calls) | 0 |
| Connection / runtime errors | 0 |
| Average latency | 193.78 s |
| P95 latency | 258.55 s |
| Average steps | 2.50 (max 4) |

## Cases

| Case | Pass | Tools called | Coverage | Language | Steps | Latency (s) | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| passport_ar | PASS | fetch_page(https://passeport.interieur.gov.dz), get_links(https://passeport.interieur.gov.dz/Ar/Accueil/BaBou), fetch_page(https://passeport.interieur.gov.dz/Ar/Informations/Pièces_a_Fournir) | 100% | ok | 4 | 223.49 | - |
| birth_certificate_ar | PASS | fetch_page(https://demande12s.interieur.gov.dz) | 100% | ok | 2 | 126.95 | - |
| legalisation_ar | FAIL | fetch_page(https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1) | 33% | ok | 2 | 258.55 | coverage below 34% |
| passport_fr | FAIL | fetch_page(https://passeport.interieur.gov.dz), get_links(https://passeport.interieur.gov.dz/Ar/Accueil/BaBou), fetch_page(https://passeport.interieur.gov.dz/Ar/Informations/Pièces_a_Fournir) | 33% | mismatch | 4 | 255.38 | coverage below 34%; reply language mismatch |
| passport_en | FAIL | fetch_page(https://passeport.interieur.gov.dz), get_links(https://passeport.interieur.gov.dz/Ar/Accueil/BaBou), fetch_page(https://passeport.interieur.gov.dz/Ar/Informations/Pièces_a_Fournir) | 0% | mismatch | 4 | 261.67 | coverage below 34%; reply language mismatch |
| blocked_domain | PASS | - | n/a | ok | 1 | 131.14 | - |
| smalltalk_no_tools | PASS | - | n/a | ok | 1 | 80.40 | - |
| user_supplied_official_url | FAIL | fetch_page(https://mfa.gov.dz/services-for-algerians/legalisation-of-documents-1) | 0% | ok | 2 | 212.69 | coverage below 34% |
