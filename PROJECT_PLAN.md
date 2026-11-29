# Project Plan (`PROJECT_PLAN.md`)

**Project Title:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty  
**Course:** SI 507 Fall 2026 — Capstone Project  
**Target Grade:** **A** (Minimum in all 5 rubric categories, and Strong or Exceptional in at least 4; aiming for Strong/Exceptional across all 5)  
**Stage:** Stage 10.3 Final Verification & Pre-Upload Documentation Closure Complete (Technical GitHub Upload Ready — Formal Course Milestones Pending) — `114/114` pytest passing (`0` warnings) in both `.venv` (`3.56s` read-only Stage 10.3 verification) and an isolated fresh no-`scipy` temporary virtual environment (`3.70s`), Stage 10.1 independent audit (`reports/independent_audit.md`) & Stage 7 benchmarks preserved, `AUD-01`–`AUD-18` closed in `reports/audit_resolution.md`; awaiting explicit student approval of the finalized GitHub upload inventory prior to targeted `git add` / `git commit` / `git push`.  
**Administrative Status:** Milestone 1 Formal Proposal (`references/milestone1_formal_proposal.md`) is **drafted**, **not yet submitted or approved** by the teaching team. Do **not** submit the formal Milestone 2 Checkpoint before obtaining teaching-team approval of Milestone 1 per `references/final_project_spec.pdf` Section 5.1.  
**Date:** 2026-11-29

---

## 1. Course Requirements Analysis

All official requirements below are extracted directly from `references/final_project_spec.pdf` (SI 507 Fall 2026 Capstone Project Specification, 9 pages), which is treated as **authoritative** over `references/proposal.md` and `AGENTS.md`.

### 1.1 Mandatory Requirements Summary
1. **DS&A Decision (Section 2.1):** Choose and justify a data structure or algorithm that materially affects correctness or performance; compare it with a straightforward alternative and provide evidence that the decision matters.
2. **Object-Oriented Design (Section 2.2):** Define at least one meaningful domain class (multiple classes with thoughtful relationships and clean separation of concerns for Strong tier) with purposeful attributes/methods and **invariants stated in docstrings**.
3. **Real Data (Section 2.3):** Work with real-world data demonstrating complexity via volume or access difficulty (`Strong`: multiple datasets integrated meaningfully or significant cleaning). Synthetic data is permitted only for testing/controlled experiments unless justified in the proposal.
4. **`SPEC.md` (Section 2.4):** Ship in repository root containing: (a) what the system claims to do, (b) data contract, (c) DS&A decision with expected time complexity for chosen vs. alternative approaches, and (d) a **one-sentence concrete, checkable Falsification Line**. Graded as its own rubric line item.
5. **Test Suite (Section 2.5):** Written in `pytest`; must verify meaningful behaviors and edge cases. At Strong/Exceptional tiers, must act as a **discriminating eval** capable of catching plausible broken implementations.
6. **`AI_LOG.md` (Section 2.6):** Ship in repository root recording each LLM session: date, what you asked the model to do, and what you kept, changed, and why. **AI usage policy:** AI tools are explicitly permitted as collaborators with **no penalty for heavy model use**, but there is a penalty for an empty log when model-generated code is present.
7. **Interface & Interaction Modes (Sections 2.7–2.8):** Working CLI or Streamlit interface (Streamlit encouraged; required for Strong/Exceptional in *User and Insight*) providing **at least three distinct interaction modes**, with at least one exercising the justified DS&A.
8. **Course Milestones & Defense (Section 5):**
   - Pre-Proposal: Project Ideas (5% of capstone; Oct 17, 2026)
   - Milestone 1: Formal Proposal (15%; Week 10 — must be approved before Checkpoint)
   - Milestone 2: Checkpoint (20%; Week 11 — runnable ingestion + core DS&A code, draft `SPEC.md`, ≥3 passing property tests, 1-paragraph status note)
   - Peer Contract Audit (Participation; Week 12 — classmate audit of `SPEC.md` + test suite)
   - Milestone 3: Final Submission & Defense (60%; Week 13 — complete GitHub repository + 2–3 short 100–150 word defense questions anchored to the project and `SPEC.md`).

### 1.2 Grading Rubric & Requirement-to-Deliverable Mapping

| Rubric Category | Requirement for Strong / Exceptional Tier | Planned Project Evidence & Deliverables | Target Tier |
|---|---|---|---|
| **1. Source and Structure** | Multiple real datasets integrated meaningfully with real cleaning; DS&A choice central to the project; multiple well-structured OOP classes with docstring invariants and clean separation of concerns. | Integration of `transaction_data.csv` (2.58M cleaned rows) + `product.csv` (92,353 SKUs) with documented cleaning rules; `AssortmentGraph`, `IndexedAssortmentAnalyzer`, `FullScanAnalyzer`, `ProductRecord`, `SubstitutionScenario`, `RemovalAnalysisResult` in `src/assortment_risk/`. | Strong / Exceptional |
| **2. Contract and Spec** | `SPEC.md` precise enough to write tests without reading code; honest about guarantees vs. non-guarantees; concrete, genuinely checkable Falsification Line; DS&A comparison cites specific scales/inputs. | Root `SPEC.md` with full Data Contract, mathematical definitions, explicit non-causal limitations, complexity analysis, checkable Falsification Line, and Stage 7 timing evidence. | Strong / Exceptional |
| **3. Eval Quality** | `pytest` suite acts as a discriminating eval covering edge cases and catching plausible broken implementations (not just happy path). | `tests/` suite with unit, integration, data-validation, edge-case, differential (`Indexed` vs. `FullScan`), and targeted discriminating mutation/bug-catching tests. | Strong / Exceptional |
| **4. Complexity and Scale** | Handles dataset large enough that naive approach struggles; complexity budget empirically tested with timing and scaling data in `SPEC.md`. | Full 2.58M-row, 1.40M-edge sparse bipartite graph (`99.39%` sparse) + reproducible `scripts/run_benchmarks.py` and results embedded in `SPEC.md` and `reports/benchmarks.md`. | Strong / Exceptional |
| **5. User and Insight** | Clean, intuitive Streamlit app with ≥3 distinct interaction modes answering a real question and surfacing non-obvious domain insight. | `app.py` Streamlit app with 4 interaction modes surfacing low-sales products with high/unbuffered household exposure overlooked by sales rankings alone. | Strong / Exceptional |
| **Mandatory Artifacts** | `SPEC.md`, `AI_LOG.md`, `pytest` suite, modular source code with docstrings, CLI/Streamlit interface, data or data-access instructions, plus Week 13 Defense readiness. | All root deliverables + `README.md` with dunnhumby acquisition instructions + clear student-defensible documentation. | Complete |

### 1.3 Conflicts, Proposal Reconciliation, and Administrative / Technical Issues

1. **Milestone 1 Formal Proposal Administrative Gate (`references/milestone1_formal_proposal.md` — Drafted, Not Yet Submitted/Approved):**
   - `references/milestone1_formal_proposal.md` satisfies all Milestone 1 Formal Proposal requirements (Target Grade `A`, Domain & Dataset, DS&A Decision, Draft Contracts, Draft Falsification Line, and Scope) and is consistent with actual Stage 1 EDA findings (`~2.6M` published vs. `2,595,732` raw / `2,581,266` cleaned rows; `~92,000` published vs. `92,353` catalog / `92,015` active products; `2,500` households; `~2 years` vs. `711` days / `102` weeks).
   - Minor terminology and scope refinements between the draft proposal and finalized `SPEC.md` are explicitly reconciled: draft class names `PurchaseGraph` / `AssortmentAnalyzer` → `AssortmentGraph`, `IndexedAssortmentAnalyzer`, and `FullScanAnalyzer` (plus 5 validated domain dataclasses); 3 consolidated modes → **4 distinct interaction modes** (exceeding the minimum of 3); full-scan complexity refined to account explicitly for duplicate-safe basket aggregation and $O(T_{E(R)})$ temporary memory.
   - **Administrative Issue:** The formal proposal has **not yet been submitted or approved** by the teaching team. Per `references/final_project_spec.pdf` Section 5.1 (*"All proposals must be approved before you proceed to the checkpoint"*), Stage 2 is strictly limited to contract finalization and local pre-checkpoint domain models (`models.py` + `test_models.py`); Stage 3+ ingestion and core graph implementation await student submission and teaching-team approval of Milestone 1.
2. **LaTeX/Overleaf Final Report (`AGENTS.md`) vs. Repository + Defense (`final_project_spec.pdf`):** Confirmed by student that the authoritative submission consists of the GitHub repository (`SPEC.md`, `AI_LOG.md`, `pytest` suite, source code, Streamlit interface, data-access instructions) and the Week 13 Defense; any separate LaTeX/Overleaf report is treated as optional unless additional official requirements establish otherwise.
3. **Hierarchical Category Label Collisions (Resolved in Stage 2 `SPEC.md`):** Direct inspection of `data/raw/product.csv` revealed that **805 of 2,381** valid `SUB_COMMODITY_DESC` labels appear under multiple `COMMODITY_DESC`s (e.g., `"SEASONAL"` across 20 commodities, `"MISC"` across 14) and **35 of 305** valid `COMMODITY_DESC` labels appear under multiple `DEPARTMENT`s. Resolved by mandating hierarchical composite category keys — `(department, commodity, sub_commodity)` (`3,842` keys) and `(department, commodity)` (`351` keys) — in `ProductRecord.category_key()` and `SPEC.md`.
4. **Local Python Environment & Fresh-Environment Reproduction (Resolved 2026-11-28):** Project-local virtual environment (`.venv`, Python `3.13.15`, git-ignored) is active and untouched, and `requirements.txt` (`pandas==3.1.1`, `numpy==2.5.5`, `matplotlib==3.11.2`, `pytest==9.2.0`, `streamlit==1.67.0`; unused `scipy==1.18.1` removed per AUD-11) has been verified end-to-end in an isolated fresh temporary virtual environment + temporary project snapshot on Windows 11 (`pip check` clean, `scipy` absent, `114/114` `pytest` passing in `3.70s`, real-data `validate_ingestion.py` & `validate_app.py` passing with `0` discrepancies, live `streamlit run app.py` HTTP `200 ok`). *(Note: macOS/Linux shell commands in `README.md` remain untested on macOS/Linux; local IDE config files `.vscode/settings.json` and `pyrefly.toml` are recommended excluded from GitHub while preserved locally.)*

---

## 2. Research Question and Feasibility Assessment

Based on actual Stage 1 inspection of `product.csv` and `transaction_data.csv` (see `reports/data_profile.md`):

| Research / Analytical Task | Feasibility | Answerable Directly from Observed Data? | Modeling Assumptions Required |
|---|---|---|---|
| Identify households historically exposed to single- or multi-product removal | **Fully Feasible** | **Yes** — 2,500 households, 92,015 active products, 1,395,171 verified `(h, p)` edges. | Clean purchase definition (`QUANTITY > 0`); observation window equals full 102-week history. |
| Identify low-selling products with overlooked household exposure | **Fully Feasible** | **Yes** — bottom 50% of products (`<= $10.98` sales) still contain 4,433 SKUs with repeat households (`w >= 2`) and 201 with `w >= 5`; decile-1 SKUs reach up to 174 households. | Threshold defining "low-selling" (user-configurable sales/frequency cutoff). |
| Identify historically purchased within-category candidate substitutes | **Fully Feasible** | **Yes** — validated hierarchical composite keys show **74.77%** of valid-key edges (**74.65%** of all 1,395,171 edges) have ≥1 historical alternative under `(dept, comm, sub_comm)` (`25.35%` have none), and **93.38%** of valid-key edges (**93.24%** of all edges) under `(dept, comm)`. | Hierarchical composite category taxonomy approximates candidate peer group; blank/sentinel categories treated as `None` (no peers). |
| Conduct single-product and multi-product removal analysis | **Fully Feasible** | **Yes** — bidirectional adjacency index supports arbitrary $R \subseteq P_{\text{cat}}$ and excludes all $q \in R$ from candidate substitutes. | Simultaneous removal treated via static historical graph (no dynamic re-learning). |
| Evaluate alternative substitution scenarios & retention risk indicators | **Feasible as Sensitivity Analysis** | **No (requires assumptions)** — actual consumer response to delisting is unobserved in historical transactions. | Explicit scenario parameters (Conservative upper bound, Binary Optimistic lower bound, Parametric Partial-Substitution $\gamma \in [0, 1]$). |
| Estimate causal churn probabilities or identify true consumer loyalty | **Not Feasible (Out of Scope)** | **No** — requires exogenous delisting experiments, stockout logs, or structural demand identification not present in `data/raw/`. | Explicitly excluded from system claims; clearly disclaimed in `SPEC.md`, UI, and reports. |

---

## 3. Proposed Repository Structure

```text
retail-assortment-risk/
├── AGENTS.md                       # Permanent AI development guidelines
├── AI_LOG.md                       # Reproducible AI build log (mandatory)
├── PROJECT_PLAN.md                 # Course requirements, roadmap, and risks
├── README.md                       # Setup, data acquisition, usage, and limitations
├── SPEC.md                         # System contract, DS&A decision, falsification line (mandatory)
├── requirements.txt                # Pinned Python dependencies (Stage 2/3)
├── .gitignore                      # Excludes data/raw/, data/processed/, spec PDF, caches
├── app.py                          # Streamlit interactive application (Stage 8)
├── data/
│   ├── raw/                        # Unmodified dunnhumby CSVs (git-ignored)
│   └── processed/                  # Optional cached cleaned artifacts (git-ignored)
├── references/
│   ├── final_project_spec.pdf      # Official course spec (git-ignored)
│   └── proposal.md                 # Initial project proposal
├── scripts/
│   ├── stage1_eda.py               # Reproducible Stage 1 profiling & EDA script
│   ├── validate_ingestion.py       # Reproducible Stage 3 real-data ingestion validation
│   ├── validate_graph.py           # Reproducible Stage 4 real-data graph validation
│   ├── validate_baseline.py        # Reproducible Stage 5 real-data baseline validation
│   ├── validate_indexed.py         # Reproducible Stage 6 differential & screening validation
│   ├── run_benchmarks.py           # Reproducible Stage 7 two-method benchmark script
│   ├── validate_app.py             # Reproducible Stage 8 real-dataset app validation
│   ├── analyze_screening_comparison.py # Stage 10.2 low-vs-high & buyer-count stratified screening script
│   └── run_benchmark_replication.py    # Stage 10.2 controlled 3-method benchmark + RSS replication script
├── reports/
│   ├── data_profile.md             # Stage 1 dataset inspection & EDA report (updated Stages 3–4)
│   ├── eda_summary.json            # Machine-readable EDA statistics
│   ├── ingestion_validation.json   # Reproducible Stage 3 validation & hierarchical coverage
│   ├── graph_validation.json       # Reproducible Stage 4 graph invariants & build diagnostics
│   ├── baseline_validation.json    # Reproducible Stage 5 independent baseline query validation
│   ├── indexed_validation.json     # Reproducible Stage 6 differential equivalence & screening output
│   ├── assortment_risk_findings.md # Empirical & economic findings report (strengthened Stage 10.2)
│   ├── screening_comparison.csv    # Stage 10.2 comparison-group & buyer-count stratified CSV (44 rows)
│   ├── screening_comparison.json   # Stage 10.2 comparison-group, standardized, & illustrative JSON
│   ├── benchmark_results.csv       # Stage 7 raw per-repetition benchmark timings (212 rows, preserved)
│   ├── benchmark_summary.json      # Stage 7 structured benchmark stats (preserved)
│   ├── benchmarks.md               # Stage 7 formal two-method benchmark report (preserved)
│   ├── benchmark_replication_results.csv  # Stage 10.2 3-method raw timings (144 rows)
│   ├── benchmark_replication_summary.json # Stage 10.2 3-method stats, RSS, & dual break-even JSON
│   ├── benchmark_replication.md    # Stage 10.2 3-method benchmark replication report
│   ├── app_validation.json         # Real-dataset 4-mode app validation results
│   ├── independent_audit.md        # Stage 10.1 Claude Code adversarial audit report (preserved)
│   ├── audit_resolution.md         # Stage 10.2 issue-resolution matrix (AUD-01–AUD-18, ADM-01–ADM-02)
│   ├── rubric_audit.md             # Official 5-category rubric mapping & internal peer self-audit
│   ├── defense_study_guide.md      # AI-assisted personal study guide (recommended excluded from final repo)
│   ├── final_submission_checklist.md # Technical vs. administrative submission readiness checklist
│   └── figures/                    # Diagnostic EDA (3), Stage 7 (3), & Stage 10.2 (2) charts
├── src/
│   └── assortment_risk/
│       ├── __init__.py
│       ├── models.py               # Domain dataclasses & invariants
│       ├── ingestion.py            # CSV loading, validation, and cleaning
│       ├── graph.py                # AssortmentGraph (weighted bipartite + indexes)
│       ├── scenarios.py            # Substitution scenario definitions, math & result comparator
│       ├── indexed_analyzer.py     # Indexed single/multi-product removal engine
│       ├── baseline_analyzer.py    # Independent naive full-scan baseline
│       ├── screening.py            # Product screening, ranking, & O(|E|+|P|) unbuffered counts
│       └── ui_helpers.py           # Stage 8 pure-Python UI view-model & formatting helpers
└── tests/
    ├── test_models.py              # Stage 2 domain model invariants & bounds tests
    ├── test_ingestion.py           # Stage 3 schema, cleaning, sentinel, and edge-case tests
    ├── test_graph.py               # Stage 4 graph symmetry, edge-weight, and category index invariants
    ├── test_scenarios.py           # Stage 5 hand-calculated math & monotonicity tests
    ├── test_baseline_analyzer.py   # Stage 5 independent baseline correctness & edge-case tests
    ├── test_indexed_analyzer.py    # Stage 6 indexed analyzer unit & edge-case tests
    ├── test_screening.py           # Stage 6 product screening & unbuffered-count equivalence tests
    ├── test_equivalence_and_evals.py # Stage 6–7 differential (Indexed vs. FullScan) + discriminating evals
    ├── test_app.py                 # Stage 8–10.2 UI helper & headless Streamlit AppTest suite
    └── test_stage10_2_supplements.py # Stage 10.2 3-way vectorized baseline & screening-comparison tests
```

---

## 4. Staged Development Roadmap

| Stage | Objective | Key Tasks | Deliverables | Dependencies | Validation Criteria | Key Risks |
|---|---|---|---|---|---|---|
| **Stage 1 (Done)** | Establish requirements, actual EDA, preliminary contract, and plan | Read course spec & proposal; profile raw CSVs; run reproducible EDA; draft `SPEC.md`, `PROJECT_PLAN.md`, `reports/data_profile.md`, `AI_LOG.md`; set up `.venv` and `requirements.txt`. | `PROJECT_PLAN.md`, `SPEC.md` (draft), `reports/data_profile.md`, `scripts/stage1_eda.py`, `reports/figures/*`, `requirements.txt`, `AI_LOG.md` | Raw datasets & course docs | All stats verified from raw CSVs; `.venv` verified; student approved Stage 1 cleaning & modeling choices. | Misinterpreting data anomalies (mitigated by direct inspection). |
| **Stage 2 (Done — Local Pre-Checkpoint)** | Finalize system contract, verify category hierarchy, and implement validated OOP domain models | Reconcile `references/milestone1_formal_proposal.md`; verify hierarchical category uniqueness; finalize mathematical & algorithmic contracts and 4 interaction modes in `SPEC.md`; implement `src/assortment_risk/models.py` and discriminating `tests/test_models.py` (local pre-checkpoint work). | Finalized `SPEC.md`, `src/assortment_risk/__init__.py`, `src/assortment_risk/models.py`, `tests/test_models.py`, `pytest.ini`, updated `PROJECT_PLAN.md` & `AI_LOG.md` | Stage 1 approval & `.venv` | All domain invariants documented in docstrings; `pytest` passes (`52/52`) inside `.venv`. | Proceeding to formal Checkpoint before teaching-team approval of Milestone 1 (strictly gated). |
| **Stage 3 (Done — Local Pre-Checkpoint)** | Implement reproducible data ingestion & cleaning | Build `ingestion.py` implementing cleaning rules R1–R8 from `SPEC.md` with pandas `3.1.1` support; implement `DataIngestionReport` and `CleanedDataset`; write discriminating `tests/test_ingestion.py`; validate against actual datasets and recompute hierarchical alternative coverage. | `src/assortment_risk/ingestion.py`, `tests/test_ingestion.py`, `scripts/validate_ingestion.py`, `reports/ingestion_validation.json`, updated `SPEC.md`, `PROJECT_PLAN.md`, `reports/data_profile.md`, `AI_LOG.md` | Stage 2 + student technical approval *(Milestone 1 teaching-team approval still required before formal Checkpoint submission)* | All 10 EDA/hierarchy reference values match exactly (`0` diff); sales reconcile (`$8,057,443.80 + $19.28 = $8,057,463.08`); `pytest` passes (`67/67`, `0` warnings). | Pandas 3.x deprecations (caught and resolved `Pandas4Warning` on `reset_index`). |
| **Stage 4 (Done — Local Pre-Checkpoint)** | Implement weighted bipartite graph & adjacency indexes | Build `AssortmentGraph` and `ProductAggregateStats` (`product_to_households`, `household_to_products`, hierarchical `category_to_products`, precomputed household/product totals) with shared immutable `EdgeStats` and `MappingProxyType` views; implement `verify_invariants()`, `tests/test_graph.py`, and `scripts/validate_graph.py`. *(Do not submit Milestone 2 Checkpoint before Milestone 1 approval.)* | `src/assortment_risk/graph.py`, `tests/test_graph.py`, `scripts/validate_graph.py`, `reports/graph_validation.json`, updated `SPEC.md`, `PROJECT_PLAN.md`, `reports/data_profile.md`, `AI_LOG.md` | Stage 3 + student approval *(Milestone 1 approval still required before Checkpoint submission)* | Bidirectional symmetry & all invariants verified on `1,395,171` edges; all 11 reference values match (`0` diff); untraced build `10.942s`, persistent heap `331.80 MB`; `pytest` passes (`77/77`, `0` warnings). | Temporary peak build memory (`868.87 MB`) from column lists & aggregation dicts (freed after build; monitored in Stage 7). |
| **Stage 5 (Done — Local Pre-Checkpoint)** | Implement independent full-scan baseline & shared scenarios | Build pure scenario math in `scenarios.py` (with `math.fsum` and monotonicity verification) and independent two-pass `FullScanAnalyzer` in `baseline_analyzer.py` with zero dependency on `AssortmentGraph`; write hand-verified tests (`tests/test_scenarios.py`, `tests/test_baseline_analyzer.py`) and validate 5 real-dataset queries (`scripts/validate_baseline.py`). | `src/assortment_risk/scenarios.py`, `src/assortment_risk/baseline_analyzer.py`, `tests/test_scenarios.py`, `tests/test_baseline_analyzer.py`, `scripts/validate_baseline.py`, `reports/baseline_validation.json`, updated `SPEC.md`, `PROJECT_PLAN.md`, `AI_LOG.md` | Stages 3–4 + student approval *(Milestone 1 approval still required before Checkpoint submission)* | Hand-calculated exact fractions (`13/18`, `61/84`) pass; `0.0` sales diff vs. pandas cross-checks on all 5 real queries; `pytest` passes (`87/87`, `0` warnings). | High-reach queries (e.g., bananas: 2,069 HH) scan large Pass 2 state (`15.331s` preliminary), reinforcing motivation for Stage 6–7 indexed comparison. |
| **Stage 6 (Done — Local Pre-Checkpoint)** | Implement indexed removal analyzer, product screening, differential falsification tests & empirical findings | Build `IndexedAssortmentAnalyzer` over `AssortmentGraph` (no persistent cross-query cache; query-local category grouping & smaller-set intersection) and `ProductScreener` (`O(|E|+|P|)` single-product unbuffered counts); add `compare_analysis_results` in `scenarios.py`; write `tests/test_indexed_analyzer.py`, `tests/test_equivalence_and_evals.py`, `tests/test_screening.py`; validate 8 real-dataset queries (`scripts/validate_indexed.py`) and write `reports/assortment_risk_findings.md`. | `src/assortment_risk/indexed_analyzer.py`, `src/assortment_risk/screening.py`, `tests/test_indexed_analyzer.py`, `tests/test_equivalence_and_evals.py`, `tests/test_screening.py`, `scripts/validate_indexed.py`, `reports/indexed_validation.json`, `reports/assortment_risk_findings.md`, updated `SPEC.md`, `PROJECT_PLAN.md`, `AI_LOG.md` | Stages 4 & 5 + student approval *(Milestone 1 approval still required before Checkpoint submission)* | `0` discrepancies across all 8 real-dataset queries and 72 seeded randomized queries; `pytest` passes (`99/99`, `0` warnings); all empirical findings reproducible from `reports/indexed_validation.json`. | Distinguishing `active_zero_sales` coupon/promotional SKUs from positive-sales retail merchandise (handled explicitly via `activity_status` and optional department filters). |
| **Stage 7 (Done — Local Pre-Checkpoint)** | Correctness hardening & formal comparative benchmarking | Hardened discriminating evals in `tests/test_equivalence_and_evals.py` covering all 8 plausible failure modes and tolerance boundary (`1e-11` vs `1e-7`); executed reproducible multi-repetition `scripts/run_benchmarks.py` (`BENCHMARK_SEED=20260507`) across 7 experimental groups (`212` timed rows, `0` diffs across all `22` query conditions); documented results, memory (`tracemalloc`), break-even (`n*=6` mixed), and balanced limitations in `reports/benchmarks.md` and `SPEC.md`. | `tests/test_equivalence_and_evals.py`, `scripts/run_benchmarks.py`, `reports/benchmark_results.csv`, `reports/benchmark_summary.json`, `reports/benchmarks.md`, 3 benchmark PNGs, updated `SPEC.md`, `PROJECT_PLAN.md`, `AI_LOG.md` | Stage 6 + student approval *(Milestone 1 approval still required before Checkpoint submission)* | Complete `pytest` pass (`101/101`, `0` warnings); `0` discrepancies on all 22 benchmark conditions; reproducible timing, scaling, memory, and break-even evidence embedded honestly in `SPEC.md`. | OS/thermal variance on shared Windows laptop (documented transparently with medians, IQRs, and full ranges); RSS probe returned `null` (patched for future runs; `tracemalloc` heap clearly labeled). |
| **Stage 8 (Done — Local Pre-Checkpoint)** | Build interactive Streamlit application | Implemented `app.py` and `src/assortment_risk/ui_helpers.py` with 4 distinct interaction modes (Product Explorer, Assortment Risk Screening, Product Removal Analysis, Scenario Sensitivity Analysis), `@st.cache_resource` read-only graph caching, `@st.cache_data` screening scope caching, graceful missing-dataset handling, and explicit non-causal interpretation notices; validated via `tests/test_app.py` (including headless `AppTest`), `scripts/validate_app.py`, and live `streamlit run app.py` HTTP probe. | `app.py`, `src/assortment_risk/ui_helpers.py`, `tests/test_app.py`, `scripts/validate_app.py`, `reports/app_validation.json`, updated `SPEC.md`, `PROJECT_PLAN.md`, `README.md`, `AI_LOG.md` | Stage 7 + student approval *(Milestone 1 approval still required before Checkpoint submission)* | `pytest` passes (`109/109`, `0` warnings); all 8 Stage 6 real-data cases match `IndexedAssortmentAnalyzer` with `0` discrepancies; live Streamlit server returns `HTTP 200 ok`. | Cold startup (~15–50s depending on OS load) mitigated via `@st.cache_resource` so subsequent interactive queries run in milliseconds; `AppTest` requires loopback sockets (runs cleanly outside network-restricted sandboxes). |
| **Stage 9 (Done — Local Pre-Checkpoint)** | Final documentation, Reproducibility, Peer Audit prep, & Defense preparation | Finalized comprehensive `README.md`; audited `SPEC.md` end-to-end against code & artifacts (resolved MiB/bytes, zero-degree `338` count, Stage 7 baseline init median, and Stage 8–9 test/caching docs); identified and fixed cross-dataset Streamlit cache-invalidation risk in `app.py` via `dataset_signature` + regression test (`110/110` pytest passing); audited `AI_LOG.md` & repo hygiene; created `reports/rubric_audit.md` (5-category mapping + internal peer self-audit) and `reports/defense_study_guide.md`. | Final `README.md`, audited `SPEC.md`, hardened `app.py` & `tests/test_app.py`, `reports/rubric_audit.md`, `reports/defense_study_guide.md`, updated `PROJECT_PLAN.md` & `AI_LOG.md` | Stage 8 + student approval *(Milestone 1 approval still required before Checkpoint submission)* | `110/110` pytest passing (`0` warnings); live Streamlit `HTTP 200 ok`; zero hardcoded local paths; raw data & course spec strictly git-ignored. | Administrative Milestone 1 approval & Week 12 official peer audit still pending; Windows-specific IDE paths in optional `.vscode/settings.json` & `pyrefly.toml` noted. |
| **Stage 10 (Done — Local Technical Verification; Formal Submission Pending)** | Final verification & submission review | Re-read `final_project_spec.pdf` rubric; executed full `pytest` (`110/110` in `7.79s`, `0` warnings), isolated clean-snapshot `pytest` (`110/110` in `4.55s` without `data/raw/`), and live Streamlit startup probe (`HTTP 200 ok`); audited candidate Git files; sanitized 5 local username paths in `AI_LOG.md`; created `reports/final_submission_checklist.md`. | `reports/final_submission_checklist.md`, privacy-sanitized `AI_LOG.md`, updated `PROJECT_PLAN.md` | Stage 9 + student approval | `110/110` pytest passing locally and in clean snapshot; live app `HTTP 200 ok`; raw data & course PDF strictly excluded. | Administrative milestones pending student action. |
| **Stage 10.1 (Done — External Independent Audit)** | Independent adversarial audit (Claude Code / Opus 5.5 High) | Read-only audit of code, math, tests, benchmarks, UI, empirical claims, and AI attribution: `110/110` pytest, `24/24` planted implementation mutants killed, `0` mismatches on `32` real-data queries vs. standalone pandas rewrite, `0` mismatches across `92,015` screened SKUs, large-scale removal stress tests up to all `92,015` SKUs; surfaced `AUD-01`–`AUD-18` & `ADM-01`–`ADM-02`. | `reports/independent_audit.md` (preserved unchanged) | Stage 10 + student authorization | Independent verification confirmed `0` algorithm/math bugs while flagging AI attribution, low-sales comparison group, benchmark instability/baseline sensitivity, and 2 UI defects. | Blocking attribution (`AUD-01`), empirical (`AUD-04`), and administrative (`ADM-01`/`ADM-02`) findings required follow-up. |
| **Stage 10.2 (Done — Targeted Corrections & Supplementary Verification)** | Resolve audit findings & strengthen empirical/benchmark evidence | Corrected `AI_LOG.md` attribution (`AUD-01`); built & ran `scripts/analyze_screening_comparison.py` (`AUD-04`/`AUD-09`) and `scripts/run_benchmark_replication.py` (`AUD-02`/`AUD-03`/`AUD-08`); fixed Mode A→C/D handoff (`AUD-13`), Mode B Uncategorized filter (`AUD-14`), unused `scipy` (`AUD-11`), Falsification Line (`AUD-10`), and doc nits (`AUD-05`–`AUD-07`, `AUD-17`–`AUD-18`); added 4 regression tests (`114/114` passing) and `reports/audit_resolution.md`. | `scripts/analyze_screening_comparison.py`, `scripts/run_benchmark_replication.py`, `reports/screening_comparison.{csv,json}`, `reports/benchmark_replication*`, `reports/audit_resolution.md`, `tests/test_stage10_2_supplements.py`, updated `app.py`, `SPEC.md`, `README.md`, `AI_LOG.md`, `requirements.txt`, `reports/*` | Stage 10.1 + student authorization | `114/114` pytest passing (`0` warnings); `0` discrepancies in 3-way benchmark replication (`144` rows); whole-process RSS measured (`1,425.37 MB`); original Stage 7 & Stage 10.1 artifacts preserved untouched. | Student confirmation of exact ChatGPT dates (`AUD-01`), approval for fresh-venv network install (`AUD-12`), and course milestones (`ADM-01`/`ADM-02`) remain open before Stage 10.3. |

---

## 5. Project Risks and Mitigation Strategies

1. **Cold-Start Load Time in Streamlit (`135 MB` CSV):** Reading 2.59M rows and constructing 1.40M graph edges takes several seconds. *Mitigation:* Use `@st.cache_resource` so CSV loading and graph construction happen once per session, while interactive queries execute in milliseconds; document startup cost honestly.
2. **Memory Footprint of Python Dicts for 1.40M Edges:** Storing bidirectional Python dicts plus raw transactions simultaneously in memory during benchmarking could consume ~1–2 GB RAM. *Mitigation:* Use lightweight tuples/`__slots__` dataclasses (`EdgeStats`) and measure actual RSS/peak memory in Stage 7 rather than guessing.
3. **Unintended Causal Framing in UI or Metrics:** Users might misread "households at risk" as a churn probability. *Mitigation:* Label every metric explicitly as *"Assumed Exposure / Scenario Risk Index (Not Causal Churn)"* and display Conservative–Optimistic uncertainty bands prominently.
4. **Peer Contract Audit / Defense Accountability:** Under SI 507 rules, the Week 13 Defense tests deep understanding of `SPEC.md` and DS&A choices. *Mitigation:* Keep code modular, readable, and minimal; avoid opaque abstractions; obtain student review at every stage boundary.
