# UPI neutral benchmark — orders-demo

Regression baseline over the **exposed** synthetic fixture `benchmarks/fixtures/orders-demo`. It is not a blinded acceptance result and cannot establish generalization. Expected file sets live only in `benchmarks/scenarios.json`; the shipped `upi_config.json` keeps empty `critical_flows`, so no router answer is configured.

- Engine `upi.py` SHA-256: `666f3c5fa43a3c8001be77115d35350efd87b6181fcd13cb01e52ff36422293f`
- Fixture tree SHA-256: `e252444f59bb2822024245231c174bbb916dd15382e00e53b22197e8eb0e2d14`
- Indexed fixture files: 27
- Planning budget: 16000 tokens (hard source cap 9600); `--no-write`; no critical flows active
- Retrieval SHA-256: `c6225842e43a87fe55f502c71490a4ac361383c80e608464da2c8b58666aec90`

| Scenario | Module | Planning state | Selected | Expected | Found | Recall | Precision | Source tokens |
|---|---|---|---:|---:|---:|---:|---:|---:|
| invoice-issue | billing | focused | 3 | 3 | 3 | 100.0% | 100.0% | 81 |
| order-placement | orders | needs-targeted-discovery | 13 | 7 | 7 | 100.0% | 53.8% | 682 |
| order-report | orders | needs-targeted-discovery | 13 | 6 | 6 | 100.0% | 46.2% | 791 |
| order-status | orders | needs-targeted-discovery | 14 | 5 | 5 | 100.0% | 35.7% | 869 |
| product-pricing | catalog | focused | 5 | 5 | 5 | 100.0% | 100.0% | 186 |

## Aggregate

- Weighted recall: **100.0%** (26/26)
- Weighted precision: **54.2%** (26/48)
- Macro recall / precision: 100.0% / 67.1%
- Primary-module accuracy: 5/5
- Budget violations: 0; zero-recall routes: 0
- Selected source-reading tokens (sum): 2609

## Per-scenario misses

- `invoice-issue` missing: none
- `order-placement` missing: none
- `order-report` missing: none
- `order-status` missing: none
- `product-pricing` missing: none

## Reproduction

```bash
python benchmarks/run_benchmark.py --python <path-to-python-3.10+>
# or on Windows:
python benchmarks/run_benchmark.py --use-ps1
```

The harness copies the fixture to a temporary directory before every run; it never writes `docs/architecture/` inside this repository. Two consecutive runs produce an identical `retrieval` payload (same SHA-256); only the `runtime` block (wall clock, route seconds, interpreter path) differs.

Route seconds: invoice-issue=0.437s, order-placement=0.500s, order-report=0.586s, order-status=0.600s, product-pricing=0.589s
