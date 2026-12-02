# UPI Execution Graph Verification — Phase 2

**Scope:** HTTP and cross-layer execution graph in engine 1.3.0 (`execution_graph.py`, `upi.py` graph builders).
**Verdict:** endpoint extraction and `API_CLIENT_TO_ENDPOINT` bridging are **verified by regression tests**; the full UI → hook → API client → HTTP endpoint → controller → service → repository → domain chain is **verified on synthetic fixtures** and **agent-observed, not re-run, on the PMO corpus**.
**Tests:** `tests/test_phase2_execution_graph.py` (12 tests, all passing).

---

## 1. What was wrong (Phase 1 finding SEM-10)

The frontend→controller bridge matched only an exact literal method+path string. Template URLs (`${orderId}`), route placeholders (`{orderId:guid}`), empty `{}` placeholders, base-URL prefixes (`/api` omitted by the client) and stale normalized keys all failed to bridge, so real execution chains were truncated at the API-client hop. There was no evidence tier for a prefix/suffix match and no guard against ambiguous matches.

## 2. What changed

- `_path_segments()` / `_has_literal_segment()` / `_endpoint_matches()` (`execution_graph.py` lines 131–160): segment-wise comparison, literal segments outweigh placeholders, method must match, exact matches precede prefix/suffix matches, and suffix-only matches are accepted only when exactly one declared route has the same tail.
- `_build_endpoint_index()` tags each endpoint entry with its declaration source (`index` = controller attribute, `semantic` = provider record) and provider, so provenance survives the merge.
- `ENDPOINT_TO_ACTION` records the endpoint identity (`endpoint_path`, method) rather than a bare controller symbol.
- `API_CLIENT_TO_ENDPOINT` direction is client → controller by construction (`layer_from = api-client`, `layer_to = api`); no reverse edge is emitted.
- `execution_flow.py` delegates reachability to `reachability.py` (+81 lines) with a graceful empty fallback.

## 3. Verified behaviours (test evidence)

| Behaviour | Test | Result |
|---|---|---|
| Literal method+path bridge, client→controller direction, distinct layers | `test_literal_method_and_path_bridge`, `test_direction_is_client_to_controller` | PASS |
| Template literal path (`${id}`) matches controller placeholder route | `test_template_literal_path_matches_route_placeholder` | PASS |
| Empty `{}` placeholder normalises and matches, including a stale normalized key | `test_empty_placeholder_path_normalizes` | PASS |
| Wrong HTTP method is rejected (no edge at all) | `test_wrong_method_is_rejected` | PASS |
| Base-URL prefix omitted → single suffix match accepted at `inferred` tier with suffix evidence | `test_base_prefix_suffix_match_is_inferred` | PASS |
| Two routes share the tail → ambiguous match is **not** bridged | `test_ambiguous_suffix_is_not_bridged` | PASS |
| Rootless placeholder (`${fn(id)}/lines`) is not pinned to an arbitrary controller | `test_rootless_placeholder_path_is_not_bridged` | PASS |
| Endpoint index keeps declaration provenance (`index` vs `semantic`, provider name) | `test_endpoint_index_tags_declaration_source` | PASS |
| `ENDPOINT_TO_ACTION` carries the endpoint identity | `test_endpoint_to_action_records_the_endpoint_identity` | PASS |
| Full chain: rendered component → hook (`compiler-confirmed`) → API client (`statically-extracted`) → endpoint → action → service (`inferred`, "invocation not resolved") → repository → domain, correct layers, deterministic sorted output | `test_full_cross_layer_chain` | PASS |
| Unrelated type reference does not fabricate a layer hop | `test_type_reference_does_not_bridge_unrelated_type` | PASS |

The chain test asserts **direction and correctness, not edge counts**. Confidence tiers are asserted per hop: a compiler-resolved hook call stays `compiler-confirmed`; a static URL/method match is `statically-extracted`; a constructor/type-only service reference is `inferred` and says so in its evidence.

## 4. Corpus observation (agent-reported, not reproduced by integration)

The independent verification agent ran a read-only check against `C:\Projects\pmo` and reported 28 `CALLS_API_ENDPOINT` edges from client files to controllers and 0 in the reverse direction. This is consistent with the fixture tests but is **not** re-run here: routing the PMO tree would write index artifacts into a repository declared read-only. Treat the figure as an observation, not a benchmark; the sealed Phase-3 386-edge count was not re-measured.

## 5. Classification of work (as required by the brief)

- **Evidence extraction:** controller attributes → endpoints; client requests → method + raw path; both retained with provenance.
- **Graph construction:** normalization, matching, confidence assignment, direction, synthesis of `API_CLIENT_TO_ENDPOINT` / `ENDPOINT_TO_ACTION` / `ACTION_TO_SERVICE` / `SERVICE_TO_REPOSITORY` / `REPOSITORY_TO_DBSET`.
- **Traversal:** bounded BFS in `execution_flow.py` (unchanged semantics) plus reachability in `reachability.py`.
- **Context selection:** router consumes merged edges under the existing per-route cap (`semantic_edges_used = 31` on the canonical repo); no ranking change.

## 6. Residuals

- A chain is only as complete as the evidence: constructor-injected services without a resolvable call remain `inferred` (`ACTION_TO_SERVICE`), which is labelled rather than hidden.
- Suffix-only bridging is deliberately conservative; a client that omits a version prefix that exists on two routes gets no hop.
- `REFERENCES_TYPE` can still connect same-layer files (issue tracked); it is not allowed to fabricate cross-layer hops across unrelated types (test above).
- Runtime dispatch (delegates, DI containers, reflection) is outside static extraction.
