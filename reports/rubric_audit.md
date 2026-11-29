# Official SI 507 Rubric Mapping & Internal Peer Contract Self-Audit (`reports/rubric_audit.md`)

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty  
**Authoritative Rubric:** `references/final_project_spec.pdf` (SI 507 Fall 2026 Capstone Project Specification, Sections 5.3, 6.1, 6.2, and 7)  
**Stage:** Updated through Stage 10.3 Final Verification & Documentation Closure  
**Date:** 2026-11-29

> **Integrity & Administrative Disclaimer:**  
> 1. This document is an **internal readiness assessment** updated after the Stage 10.1 independent audit (`reports/independent_audit.md`) and Stage 10.2 corrections (`reports/audit_resolution.md`). It does **not** claim that the SI 507 teaching team has reviewed, approved, or awarded any grade to this project.  
> 2. **Milestone 1 Administrative Status (`ADM-01`):** `references/milestone1_formal_proposal.md` remains **drafted, not yet submitted to or approved by the teaching team**.  
> 3. Section 2 below is an **internal peer contract self-audit** modeled on `final_project_spec.pdf` Section 5.3; it is **not** a record of actual Week 12 classmate participation.

---

## 1. Official Five-Category Rubric Requirement-to-Evidence Mapping

Target Grade declared in `references/milestone1_formal_proposal.md`: **A** (*Minimum in all 5 categories, and Strong or Exceptional in at least 4*, per `final_project_spec.pdf` Section 6.2).

### Category 1: Source and Structure

| Tier | Official Rubric Criterion (`final_project_spec.pdf` §6.1) | Observed Project Evidence | Relevant Files & Artifacts | Remaining Gaps / Defense Notes |
|---|---|---|---|---|
| **Minimum** | One real dataset; a DS&A is present and used for at least one interaction; at least one meaningful class with attributes, methods, and basic docstrings. | Real dunnhumby *The Complete Journey* data (`2.58M` cleaned rows); weighted bipartite graph `AssortmentGraph` powers all 4 modes; 12 domain/engine classes across 8 modules with full docstring invariants. | `src/assortment_risk/{models,graph,indexed_analyzer}.py`, `app.py` | None technically. |
| **Strong** | Multiple datasets integrated meaningfully or significant cleaning; DS&A well-suited to domain; multiple classes with thoughtful relationships, clean separation of concerns, consistent style. | Integrates `transaction_data.csv` (`2,595,732` rows) + `product.csv` (`92,353` SKUs) via Rules R1–R8 (`14,466` zero-qty voids removed, `4,451` zero-dollar promos retained, sentinel labels normalized to `None`, hierarchical composite category keys resolving `805` of `2,381` colliding `SUB_COMMODITY_DESC` labels and `35` of `305` colliding `COMMODITY_DESC` labels). Clean modular pipeline: `models` → `ingestion` → `graph` → `scenarios` → `indexed_analyzer` / `baseline_analyzer` / `screening` → `ui_helpers` → `app`. | `src/assortment_risk/*.py`, `reports/data_profile.md`, `reports/ingestion_validation.json`, `reports/graph_validation.json` | None technically. |
| **Exceptional** | DS&A choice is the reason the project works; comparison with alternative backed by evidence; chosen approach handles a case the alternative cannot; readable and extensible code. | Bidirectional `AssortmentGraph` + `IndexedAssortmentAnalyzer` achieves `0.037–129.2 ms` interactive latency vs. `23.9–1,167.6 ms` for an independent vectorized pandas full scan (`9.0×–646.0×` speedup) and `0.80–7.42s` for pure-Python `FullScanAnalyzer` (`57.4×–21,738×` speedup; `0` diffs across all 3 methods), and powers single-pass `O(|E| + |P| log |P|)` full-catalog screening (`92,353` SKUs in `1.41–6.56s`). | `src/assortment_risk/{graph,indexed_analyzer,baseline_analyzer,screening}.py`, `reports/benchmarks.md`, `reports/benchmark_replication.md` | **Defense note (from Stage 10.1 audit):** Since a standalone pandas `groupby` can also compute full-catalog screening in seconds, Exceptional rests on interactive multi-query latency + unified graph representation rather than claiming pandas cannot screen; student must explain this nuance cleanly in Week 13 Defense. |

### Category 2: Contract and Spec

| Tier | Official Rubric Criterion (`final_project_spec.pdf` §6.1) | Observed Project Evidence | Relevant Files & Artifacts | Remaining Gaps / Defense Notes |
|---|---|---|---|---|
| **Minimum** | `SPEC.md` exists with data contract, DS&A decision with comparison, and falsification line; consistent with code. | Root `SPEC.md` contains Sections 1–11 audited against code in Stages 9, 10.1, and 10.2. | `SPEC.md` | None technically. |
| **Strong** | Precise enough to write tests without reading implementation; DS&A comparison names specific inputs or scales where approaches differ. | `SPEC.md` specifies exact Rules R1–R8, exact closed-form formulas (§4.1–4.5), zero-denominator conventions, tolerances (`rel_tol=1e-9, abs_tol=1e-9`), class invariants, edge-case table, exact scales (`10%–100%`), `O(|P|)` baseline init space (`AUD-17`), and dual-baseline break-even ranges (`n* = 7` vs. Python FullScan; `n* = 62` vs. Vectorized Pandas). | `SPEC.md` (§3–§6, §8, §10) | None technically. |
| **Exceptional** | Honest about limitations; distinguishes guarantees from non-guarantees; falsification line genuinely checkable, not a formality. | §1.2 lists explicit non-claims; §2 Falsification Line strengthened in Stage 10.2 (`AUD-10`) to cover BOTH differential agreement with `FullScanAnalyzer` AND agreement with §4.1–4.5 closed-form formulas; §10 transparently discloses Stage 7 `R2` variance (`1.017s vs 4.611s`), Stage 10.2 `2.1×–3.2×` cross-block shift, and whole-process RSS (`1,425.37 MB`). | `SPEC.md` (§1.2, §2, §10), `reports/benchmark_replication.md`, `reports/independent_audit.md` | Official Week 12 classmate Peer Contract Audit has not yet occurred (`ADM-01`). |

### Category 3: Eval Quality

| Tier | Official Rubric Criterion (`final_project_spec.pdf` §6.1) | Observed Project Evidence | Relevant Files & Artifacts | Remaining Gaps / Defense Notes |
|---|---|---|---|---|
| **Minimum** | `pytest` suite exists and passes; covers core functionality and at least one algorithm. | Complete `pytest` suite across 10 test modules (**`114` passed in `3.75s`**, `0` warnings). | `tests/test_*.py`, `pytest.ini` | None technically. |
| **Strong** | Meaningful behaviors beyond happy path; edge cases addressed; catches plausible broken implementations. | Hand-calculated rational proofs (`13/18`, `61/84`), zero-degree SKUs, zero-dollar promos, missing/sentinel categories, duplicate basket lines, colliding bare category labels, empty inputs, unknown IDs, cross-dataset cache invalidation, Mode A→C/D handoff (`AUD-13`), Mode B named-taxonomy scope (`AUD-14`), and 3-way vectorized-baseline equivalence. | `tests/test_*.py` | None technically. |
| **Exceptional** | Test suite acts as a discriminating eval; reading it tells you what the system does and what would break it. | `tests/test_equivalence_and_evals.py` tests `72` synthetic comparisons (`60` randomized + `12` deterministic edge cases), tolerance boundaries (`1e-11` vs. `1e-7`), and 8 failure modes. Independently, the Stage 10.1 Claude audit (`reports/independent_audit.md`, preserved as Stage 10.1 evidence) killed **`24 of 24` planted implementation mutations** (`0` survivors, including `7` in shared code) and verified `0` mismatches on `32` real-data queries vs. a standalone pandas rewrite. | `tests/test_equivalence_and_evals.py`, `tests/test_stage10_2_supplements.py`, `reports/independent_audit.md` | None technically. |

### Category 4: Complexity and Scale

| Tier | Official Rubric Criterion (`final_project_spec.pdf` §6.1) | Observed Project Evidence | Relevant Files & Artifacts | Remaining Gaps / Defense Notes |
|---|---|---|---|---|
| **Minimum** | Works on dataset described in proposal; stated complexity budget in `SPEC.md` is plausible. | Runs on complete `2,595,732`-raw / `2,581,266`-cleaned row, `92,353`-SKU, `1,395,171`-edge dunnhumby dataset; full complexity table in `SPEC.md` §5.4 (with `AUD-17` corrected). | `reports/graph_validation.json`, `SPEC.md` (§5.4) | None technically. |
| **Strong** | Handles dataset large enough that naive approach struggles; complexity budget tested, not just stated. | Tested across both pure-Python `FullScanAnalyzer` (`0.80–7.42s`, `367–565 MB` query heap) and independent `VectorizedPandasFullScanAnalyzer` (`23.9–1,167.6 ms`, `32–387 MB` query heap) vs. `IndexedAssortmentAnalyzer` (`0.037–129.2 ms`, `0.015–3.09 MB` query heap); Stage 10.1 stress tests also verified removing up to all `92,015` active SKUs (`20.0s`, `0` exceptions). | `scripts/run_benchmarks.py`, `scripts/run_benchmark_replication.py`, `reports/benchmark_replication.md` | None technically. |
| **Exceptional** | Explains where bottleneck is, complexity bound, and why chosen structure fits the scale; `SPEC.md` includes empirical timing & input-size scaling evidence. | `SPEC.md` §10, `reports/benchmarks.md` (`212` Stage 7 rows, preserved), and `reports/benchmark_replication.md` (`144` Stage 10.2 three-method rows) document scaling, popularity, multi-removal, granularity, cross-block anchor drift (`2.1×–3.2×`), whole-process Windows RSS (`1,425.37 MB` vs. `331.89 MB` Python heap), and dual-baseline break-even (`n* = 7` [range `6–7`] vs. Python FullScan; `n* = 62` [range `50–76`] vs. Vectorized Pandas using measured `R5`). | `SPEC.md` (§5.4, §10), `reports/benchmarks.md`, `reports/benchmark_replication.md`, `reports/figures/benchmark_*.png` | Workstation CPU/thermal load is uncontrolled on Windows 11 and honestly disclosed; isolated fresh-venv reproduction verified on Windows 11 without `scipy` (macOS/Linux untested). |

### Category 5: User and Insight

| Tier | Official Rubric Criterion (`final_project_spec.pdf` §6.1) | Observed Project Evidence | Relevant Files & Artifacts | Remaining Gaps / Defense Notes |
|---|---|---|---|---|
| **Minimum** | At least 3 distinct interaction modes; CLI acceptable; delivers on proposal. | Implements **4** distinct Streamlit interaction modes (`app.py`, `ui_helpers.py`), all verified via headless `AppTest` and real-dataset `validate_app.py` (`0` discrepancies on all 8 Stage 6 cases). | `app.py`, `src/assortment_risk/ui_helpers.py`, `reports/app_validation.json` | None technically. |
| **Strong** | Streamlit app with clean layout and intuitive navigation answering a question a real user would care about. | Clean sidebar navigation, dataset KPI summary, prominent non-causal disclaimer, 8 curated presets, working Mode A→C/D handoff (`AUD-13`), clean Mode B named-taxonomy scope (`AUD-14`), within-model bound labels, `dataset_signature`-keyed caching, and student manual UAT logged in `AI_LOG.md`. | `app.py`, `tests/test_app.py`, `AI_LOG.md` | None technically. |
| **Exceptional** | Interface feels like a product useful outside class; surfaces a genuinely non-obvious domain insight. | Surfaces empirically verified, comparison-group-checked insights (`reports/assortment_risk_findings.md`, `reports/screening_comparison.json`): (1) unadjusted low-vs-high sales comparisons are confounded by buyer-count composition (`72.4%` 1-buyer SKUs in `<= $10.98`) and `$0` coupons (removing 3 coupons drops the sparse `>=20` low-sales cell from `50.71%` to `6.15%`), showing low-sales SKUs are *heterogeneous* rather than universally more vulnerable; (2) category granularity shifts unbuffered buyers by `76.9%` (`13 → 3`) and optimistic sales-at-risk `$79.10 → $8.92` on `[833598, 845975]`; (3) illustrative nearly identical-sales SKUs diverge completely (`819089` `$9.50` = `100%` unbuffered vs. `873026` `$9.57` = `0%` unbuffered); (4) `805` of `2,381` bare sub-commodity labels collide across commodities. | `reports/assortment_risk_findings.md`, `reports/screening_comparison.json`, `reports/figures/screening_comparison_stratified.png`, `app.py` | Subjective "feels like a product" judgment rests with the teaching team. |

### Mandatory Artifacts Checklist (`final_project_spec.pdf` §7)
- `SPEC.md`: Present in repo root, updated through Stage 10.2.
- `AI_LOG.md`: Present in repo root, Sessions 1–18 + dated ChatGPT chronology (`2026-10-17`, `2026-11-27`, `2026-11-28–2026-11-29`; historical model versions `"Not recorded"`; unavailable per-prompt transcripts honestly disclosed) + preserved Student UAT record.
- Test suite (`pytest`): Present in `tests/` (10 modules), **`114` passed in `3.56s`** (`0` warnings; verified read-only in Stage 10.3; also verified `114 passed in 3.70s` in a fresh no-`scipy` venv).
- Modular source code with docstrings: Present in `src/assortment_risk/` (8 modules + `__init__.py`).
- Interface (Streamlit): Present in `app.py`, verified via headless `AppTest` (`11/11` in `tests/test_app.py`) and real-dataset `validate_app.py` (`0` discrepancies).
- Data-access instructions: Present in `README.md` (raw CSVs excluded cleanly via `.gitignore`).

---

## 2. Internal Peer Contract Self-Audit (`final_project_spec.pdf` §5.3)

> *Note: Conducted internally in Stage 9 and updated in Stage 10.2 after the external Stage 10.1 audit. Does NOT replace actual Week 12 classmate Peer Contract Audit participation.*

1. **Precision without reading code:** `SPEC.md` specifies exact cleaning rules R1–R8, closed-form equations (§4.1–4.5), tolerances (`rel_tol=1e-9, abs_tol=1e-9`), class invariants, edge cases, and error types. Stage 10.1's independent audit confirmed a reader can re-implement the entire pipeline from `SPEC.md` and agree to `0` mismatches across `32` real-data queries and `92,015` active SKUs.
2. **Contract claims checked by tests:** Every core mathematical rule, domain invariant, differential falsification check (`72` comparisons: `60` randomized + `12` deterministic), cache invalidation, Mode A→C/D handoff (`AUD-13`), Mode B scope (`AUD-14`), and 3-way vectorized baseline parity is automated in `pytest` (`114` tests), complemented by real-data validation scripts (`scripts/validate_*.py`, `scripts/analyze_screening_comparison.py`, `scripts/run_benchmark_replication.py`).
3. **Plausible broken implementations caught:** Hardened via `tests/test_equivalence_and_evals.py` and independently confirmed in Stage 10.1 (`24/24` planted implementation mutations killed, including `7` in shared code). Strengthened `SPEC.md` §2 Falsification Line (`AUD-10`) explicitly closes the shared-code loophole at the contract level as well.
