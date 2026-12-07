# UPI agent integration

The default is navigation, not a mandatory task ledger. This replaces the previous K5 default under the Product Owner's Universal Project Index plan. The existing strict workflow and machine contract remain available for explicit audit use.

| Operation | Portable command | Availability |
|---|---|---|
| Initial index | `python upi.py index --root .` | Source snapshot and canonical knowledge |
| Lookup | `python upi.py knowledge --root . --action search --query "term"` | Existing compatibility search; compact reports-first wrapper planned |
| Relationships | `python upi.py knowledge --root . --action relationships --id ID` | Existing compatibility query; bounded navigation wrapper planned |
| Refresh | `python upi.py knowledge --root . --action refresh` | Existing consolidated snapshot/dictionary refresh; report integration planned |
| Integrity | `python upi.py knowledge --root . --action validate` | Canonical validation |
| Strict audit | `python upi.py workflow --root . --action contract` | Explicit optional K5 protocol |

On Windows use `.\upi.ps1` instead of `python upi.py` where the Python executable is a Microsoft Store alias. Runtime: Python 3.10+; optional Node with the analyzed project's TypeScript, and .NET with NuGet for compiler-backed C# evidence. Providers can degrade to static evidence; report this honestly. No application database or hosted AI service is accessed.

Canonical identities are typed stable IDs. Records have a project-relative address, optional source span, parent and provenance. Edges link distinct IDs with direction, type and evidence. Preserve canonically identified entities across refresh and label ambiguous renames rather than guessing. Current source is implementation evidence; approved records indicate intent. Historical, missing, stale and unverified evidence must not be represented as current proof.

Default read operations do not refresh or require audit bookkeeping. In explicit strict audit, use the existing begin/step/verify/close protocol and `workflow-contract.json`; permissions remain independent. Structural routing and other historical commands remain available as compatibility facilities.
