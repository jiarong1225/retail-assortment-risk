# Stage 10.1 Independent Adversarial Audit

**Project:** Retail Assortment Risk Analysis under Consumer Substitution Uncertainty (SI 507 Final Project)
**Audit date:** 2026-11-28
**Auditor:** Claude Code (model: Claude Opus 5.5), acting as an independent reviewer at the student's request
**Mode:** Read-only review with actual verification. No project files were modified during the audit. No corrections were implemented. Nothing was committed or pushed. This file is the only file created, and it was created afterwards with the student's explicit authorization.

> Scope note: this report assesses technical submission readiness only. It does not predict or claim a grade, and it keeps technical readiness separate from administrative and instructor approval.

---

## A. Executive summary

**Verdict:** The implementation is technically sound. The audit found no correctness defect in the algorithms. Several documentation and evidence problems should be fixed before submission. One administrative status question needs to be checked with the teaching team.

**Correctness (verified):**

- **Independent re-implementation.** Cleaning, edge weights, exposure, substitute sets and every scenario metric were rewritten in plain pandas without using any project code. The rewrite agrees exactly with `IndexedAssortmentAnalyzer` on **32 real-data queries**, with **0 mismatches**. This also answers the concern that the two project analyzers share calculation code.
- **Test suite.** 110 passed. In-memory mutation testing planted 24 plausible bugs, one at a time, and the suite caught **all 24**. Seven of those bugs were in code that both analyzers share.
- **Reported numbers.** Every case-study number that was checked reproduces exactly.

**Main problems (none of them are code bugs):**

1. **AI_LOG.md misattributes AGENTS.md and has no ChatGPT sessions.** It says the student "authored the full text of AGENTS.md". It never records the ChatGPT-assisted drafting of AGENTS.md or of the formal proposal.
2. **Benchmark timings are unstable.** The identical query (same input, same data, same code) has a baseline median of 1.017 s in one experiment group and 4.611 s in another. Headline figures such as 707×, 117.7× and n* = 6 come from these noisy medians.
3. **Part of the reported speedup comes from how the baseline was written, not only from the data structure.** A vectorized pandas full scan with identical outputs is 15–325× slower than the index, not the reported 118–7,526×. With that baseline, the mixed-workload break-even moves from about 6 queries to about 28.
4. **The headline low-sales finding does not survive a comparison group.** Top-50% sellers are *more* likely to have an unbuffered buyer (78.4% vs 40.4%). When products with the same number of buyers are compared, low sellers are not more unbuffered.
5. **Administrative.** AI_LOG says the Milestone 1 proposal is "drafted, not yet submitted", and its due date (Week 10) has passed. All work is also still uncommitted.

---

## B. Commands executed and observed results

During the audit, every check ran as a Python script piped through stdin, using `-B`, `PYTHONDONTWRITEBYTECODE=1` and `-p no:cacheprovider`. pytest wrote its temporary CSVs only to its own `tmp_path` folder in the system temp directory, outside the repository.

| # | Command / check | Observed result |
|---|---|---|
| 1 | `git status` before and after the audit; scan for files modified since the audit started | Identical before and after; **0 project files modified**. The only commit is `0f820b6 Initial commit`; all project work is untracked. Baseline status: ` M .gitignore`, ` M README.md`, plus untracked `.vscode/`, `AGENTS.md`, `AI_LOG.md`, `PROJECT_PLAN.md`, `SPEC.md`, `app.py`, `pyrefly.toml`, `pytest.ini`, `references/`, `reports/`, `requirements.txt`, `scripts/`, `src/`, `tests/`. The 3 pre-existing `__pycache__` directories outside `.venv` were not created by the audit. |
| 2 | `.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q` | **110 passed in 10.39 s**. `--collect-only` listed 110 node IDs. No test reads the real data. |
| 3 | Independent pandas pipeline on the real CSVs | 2,595,732 raw rows → 2,581,266 clean (14,466 excluded); edges = 1,395,171; Σw = 2,581,266; Σv = $8,057,443.80; 2,500 households; 92,015 active products; 3,842 sub-commodity keys / 351 commodity keys. All match SPEC §3.3. |
| 4 | Independent implementation vs `IndexedAssortmentAnalyzer`: 8 Stage 6 queries, 18 random removal sets with \|R\| ∈ {1, 1, 2, 3, 5, 10, 25, 100, 250} at both granularities, and 6 same-category 8-SKU removals in large categories | **0 mismatches across 32 queries** on exposed household sets, edge weights, full substitute maps, unbuffered counts, per-household frequency risks and aggregates for 6 scenarios (tolerance 1e-9) |
| 5 | Reported values recomputed | See the table below. All exact. |
| 6 | Screening unbuffered counts vs independent count | **0 mismatches across 92,015 SKUs**. Median sales cutoff $10.98; 46,053 SKUs at or below it (75 tied exactly at the cutoff). |
| 7 | Stress tests on the indexed analyzer | Removing the top 1,000 SKUs (8.5 s), the top 10,000 (21.7 s), the whole GROCERY department (39,021 SKUs, 19.2 s) and all 92,015 active SKUs (20.0 s) all completed with **no validator exceptions**. Conservative sales-at-risk with every SKU removed = $8,057,443.80, which equals total clean sales. |
| 8 | Vectorized pandas full scan (equivalent outputs verified = True) vs the index | 67.6 / 261 / 346 / 2,352 / 363 / 361 ms vs 0.23–158 ms; ratio **14.9×–325×** (table in AUD-03) |
| 9 | Garbage-collection hypothesis for the timing noise | FullScan on R2 took 1.62 / 1.57 / 1.72 s with no graph in memory, 1.59 / 1.60 / 1.59 s with the graph loaded and GC on, and 1.45 / 1.47 / 1.45 s with GC off. GC thresholds were (2000, 10, 10). GC-tracked objects were 152,870 before graph construction and 1,833,268 after. GC does **not** explain the 1.0 s vs 4.6 s gap; the cause is environmental (machine load). |
| 10 | Mutation testing (24 mutants, full suite run per mutant) | Unmutated control: 110 passed. **24 of 24 killed, 0 survivors.** |
| 11 | Patched `get_process_rss_mb()` called directly | Returns 107.72 MB, so the patch works. The benchmark was never rerun with it, so every RSS value in the benchmark JSON is `null`. |
| 12 | Headless Streamlit `AppTest` on the real data | Cold start 21.3 s with 0 exceptions. Modes A/B/C/D rendered in 0.20 / 1.49 / 0.03 / 0.30 s with 0 exceptions. Invalid input `833598, 833598, abc, 999999999, -5` produced clear error messages and an exposure of 51. Zero-degree SKU 30937 showed the info message. 250 pasted SKUs ran in 0.04 s without exceptions. Mode D values matched row 5. |
| 13 | Hand-derived example: p1 has w = 2 (3 rows, including a split basket line) and $10; p2 has w = 1 and $4; substitute q has w = 1; R = [p1, p2, p2]; γ = 0.5 | Both analyzers give household incidence-weighted risk ρ_freq = 0.80556 = 29/36, sales-weighted risk ρ_sales = 17/21, incidences at risk = 29/12, sales at risk = 34/3, optimistic = 0, incidence share = 0.75. Exact. |
| 14 | Pyrefly | Not installed in `.venv`, so the 4 reported warnings could not be reproduced |
| 15 | Privacy grep over candidate deliverables | No local user paths, email addresses, API keys or tokens found. The only related text is the sanitized mention at `AI_LOG.md:536`. `.gitignore` excludes `data/raw`, `data/processed`, `references/final_project_spec.pdf`, `.venv`, caches, `.env` and `secrets.toml`, and `git status` confirms the PDF and the data are not listed. |

**Reported values recomputed independently (row 5):**

| Case | Independently reproduced values |
|---|---|
| 5-SKU batch | Exposure 61, unbuffered 39, optimistic 38.5000, γ = 0.5 → 54.1679, optimistic sales-at-risk $43.86 |
| Deli cheese pair R2, sub-commodity | Exposure 88, unbuffered 13; conservative 88, γ 0.25 → 75.14, γ 0.50 → 62.29, γ 0.75 → 49.43, γ 1.00 → 36.58, optimistic 13; optimistic sales-at-risk $79.10 |
| Deli cheese pair R2, commodity | Unbuffered 3, γ 0.50 → 52.98, optimistic sales-at-risk $8.92 |
| Bananas | Exposure 2,069, unbuffered 1,815, γ = 1 → 2,024.1, optimistic sales-at-risk $23,599.78 |
| Mode D in the app | 88 exposed; 13 → 3 unbuffered; 62.29 / 52.98; $836.75 / $730.65 |

---

## C. Mathematical and algorithmic assessment

### C.1 Components that pass, with evidence

- **Edge weights.** w(h,p) counts distinct baskets (rule R8), and v(h,p) sums sales, including split basket lines. Verified by the hand example (#13), the independent pipeline (#3) and mutants M03, M04 and M21.
- **Exposure, substitutes and multi-product removal.**
  - Exposure is the union of the removed products' buyers, E(R) = ∪ N_P(p).
  - Every removed product is excluded from every substitute set S(h,p;R).
  - Category keys are hierarchical tuples, (dept, comm, sub) or (dept, comm), and products with missing categories never match each other.
  - Verified by #4 and mutants M01, M02, M05, M06, M17, M18 and M20.
- **Scenario bounds and monotonicity.**
  - When a removed product has no substitutes, every scenario gives risk 1.
  - Otherwise the alternative ratio b = W_sub / (w + W_sub) is strictly between 0 and 1. So optimistic (0) < 1 − γb ≤ conservative (1), and risk falls as γ rises.
  - Household scores are weighted averages with non-negative weights, so the ordering carries through to every aggregate.
  - Confirmed numerically on real data (#4, #12) and by mutants M07, M09 and M10.
- **No double counting.** Each household contributes at most 1.0 to household-equivalent risk A_hh = Σ ρ_freq.
- **Zero denominators.** The incidence denominators are always ≥ 1. The sales-share and sales-risk conventions return 0 when remaining sales are 0, which was verified by mutant M24.
- **Floating-point handling.** Sums use `math.fsum`. Cross-analyzer tolerances are rel/abs 1e-9, and model-internal consistency checks use 1e-6. One concern was that an fsum upper bound might falsely reject very large removal sets. The stress test (#7), which removed all 92,015 SKUs, disproved it.
- **Break-even arithmetic.** It reproduces exactly. Mixed-workload baseline time = 0.5·1.5419 + 0.3·2.7269 + 0.15·1.3720 + 0.05·5.5122 = 2.07045 s. Indexed time = 0.005487 s. So n* = ⌈11.0247 / 2.064963⌉ = 6. The zero-degree case gives n* = 23, which also reproduces.
- **Shared-code concern.** `FullScanAnalyzer` shares `category_key` and the scenario code with the indexed analyzer, so the differential test alone could not catch a bug in that shared code. The hand-calculated tests catch such bugs (mutants M05–M10 and M24 were all killed), and so does the audit's independent implementation.
- **Data contract R1–R8.** The cleaning waterfall reproduced independently (2,595,732 → 2,581,266, with 14,466 excluded), and `DataIngestionReport` reconciles the row counts. Mutants M11–M13 confirm that the R-rule tests are sensitive.

### C.2 Interpretation cautions (no math errors)

- The optimistic scenario is a lower bound only within the three defined scenario families. SPEC §1.2 says so, but the app labels it "Lower Bound" without that qualifier.
- In multi-product removal, one substitute is fully credited to every removed product it covers. This capacity limitation is disclosed.
- "Households at risk" (household-equivalent risk) and "sales-at-risk" are consistently disclaimed as not predicted churn or revenue loss. The wording is acceptable.
- The Falsification Line (SPEC line 38) checks only whether the two analyzers agree (exact discrete equality, floats within isclose 1e-9). It does not check formula correctness, which rests on the hand-calculated tests (see AUD-10).

### C.3 Mutation testing detail

Each mutant patched one function's source in memory, and the full suite was run against it. The control run without any patch passed 110 tests.

| ID | Mutant | Result |
|---|---|---|
| M01 | indexed: removed items not excluded from substitutes (branch A) | Killed |
| M02 | indexed: removed items not excluded from substitutes (branch B) | Killed |
| M03 | graph: counts rows instead of distinct baskets | Killed |
| M04 | baseline: counts rows instead of distinct baskets | Killed |
| M05 | SHARED `category_key`: bare sub-commodity label | Killed |
| M06 | SHARED `category_key`: missing categories match each other | Killed |
| M07 | SHARED `product_risk`: inverted alternative ratio | Killed |
| M08 | SHARED scenarios: sales risk uses incidence weights | Killed |
| M09 | SHARED binary optimistic: single-incidence alternative treated as none | Killed |
| M10 | SHARED partial substitution: γ ignored | Killed |
| M11 | ingestion: keeps `QUANTITY == 0` rows | Killed |
| M12 | ingestion: case-sensitive sentinel match | Killed |
| M13 | ingestion: basket-identity check disabled | Killed |
| M14 | screening: buyers with a `None` category key counted as buffered | Killed |
| M15 | screening: dense instead of competition ranks | Killed |
| M16 | screening: low-sales cutoff excludes ties | Killed |
| M17 | indexed: intersection instead of union of exposed households | Killed |
| M18 | indexed: only the first removed item per household | Killed |
| M19 | baseline: total households = exposed households | Killed |
| M20 | baseline: removed items not excluded from substitutes | Killed |
| M21 | graph: duplicate-row sales dropped | Killed |
| M22 | graph: repeat-household threshold w ≥ 1 | Killed |
| M23 | `ui_helpers.parse_product_id_input`: no deduplication | Killed |
| M24 | SHARED `HouseholdExposure`: sales share ignores the zero-denominator rule | Killed |

**Result: 24 / 24 killed, 0 survivors.**

One limitation: the "8 failure modes" tests in `test_equivalence_and_evals.py` build deliberately broken *result objects*, not broken *implementations*. The mutation run above complements them by showing that the suite also detects bugs in the real implementation code.

---

## D. Rubric assessment (technical readiness only; no grade is implied)

| Category | Assessment | Evidence / risk |
|---|---|---|
| 1. Source & Structure | Minimum met; **Strong likely**. Exceptional uncertain. | Real data with significant cleaning (R1–R8); 7+ classes with clean module separation. Exceptional requires that "the chosen approach handles a case the alternative cannot". The outputs are identical, so the argument rests on full-catalog screening: 92,353 baseline scans at about 1.5 s each ≈ 38 h, vs one pass for the index. But a pandas groupby can also do that screening, and the audit computed it in seconds. Prepare for this question in the defense. |
| 2. Contract & Spec | **Strong; Exceptional plausible after fixes** | Precise, testable, with honest non-claims. The falsification line is checkable, and the audit verified it (#4). Weakened by the unstable benchmark numbers, the "72 randomized" overstatement and a stale status line. |
| 3. Eval Quality | **Strong; Exceptional well supported** | 24/24 mutants killed, including bugs in shared code; differential and hand-calculated tests together. |
| 4. Complexity & Scale | **Strong likely**; Exceptional at risk | 2.58M rows, scaling evidence and stated complexity bounds. Undermined by the timing noise and by speedups that depend on how the baseline was written (AUD-02, AUD-03). |
| 5. User & Insight | **Strong likely**; Exceptional at risk | Four working Streamlit modes. The "non-obvious insight" claim is weak because the headline low-sales finding fails a comparison test (AUD-04). Better candidates are the granularity effect (13 → 3 unbuffered households) and the 819089 / 873026 contrast. |

Spec reference points used: core requirements §2.1–§2.8, milestones §5, the rubric tiers for each category, and the §7 deliverables. Grade A in the spec requires Minimum in all 5 categories and Strong or Exceptional in at least 4. This audit does not assign tiers officially.

---

## E. Prioritized mandatory corrections

### AUD-01: AI_LOG misattribution and missing sessions

- **Severity:** Major
- **Location:** `AI_LOG.md:26`, `AI_LOG.md:138`; the word "ChatGPT" appears nowhere in the file.
- **Evidence:**
  - AI_LOG has 14 sessions, all dated 2026-11-27, and all list "Antigravity IDE Agent (Gemini 4 Neon)".
  - Line 26 says the student "authored the full text of `AGENTS.md`".
  - `references/milestone1_formal_proposal.md` first appears in Session 4 (line 138) as an existing "new 40-line … draft", with no record of how it was drafted.
  - The student's audit brief states that both AGENTS.md and the formal proposal were drafted with ChatGPT assistance.
  - There is no entry yet for this Claude (Opus 5.5) audit session.
- **Explanation:** Spec §2.6 requires an entry for each LLM session with the date, what was asked, and what was kept or changed and why.
- **Consequence:** As written, the log presents AI-assisted material as the student's own work. The audit brief asked specifically for this kind of issue to be flagged.
- **Recommended correction:**
  - Correct line 26.
  - Add dated entries for each ChatGPT session, covering what was asked and what was kept or changed.
  - Add an entry for this Claude audit session.
  - The student must supply the actual dates and details from their own records; nothing should be reconstructed or invented.
- **Suggested verification:** Re-read the log against the student's own records and preserved transcripts.
- **Blocks submission:** **Yes** (integrity).
- **What passes:** The student UAT record (`AI_LOG.md:502–513`) is properly limited to activities the student actually reported. Local paths are sanitized.

### AUD-04: Unsupported low-sales finding

- **Severity:** Major
- **Location:** `reports/assortment_risk_findings.md:37, 91`; `README.md:176`
- **Evidence:** The audit compared bottom-50% sellers (at or below the median sales cutoff of $10.98) with top-50% sellers.

  | Metric | Bottom-50% SKUs | Top-50% SKUs |
  |---|---|---|
  | Has ≥ 1 unbuffered buyer | 40.38% | **78.44%** |
  | 100% of buyers unbuffered | 28.99% | 8.86% |
  | Buyer-weighted unbuffered share | 34.08% | 24.88% |
  | Median number of buyers | 1 | 10 |
  | Share with exactly 1 buyer | **72.4%** | 8.2% |
  | Has ≥ 1 repeat buyer | 9.63% | 68.72% |

  Buyer-weighted unbuffered share, comparing SKUs with the same number of buyers:

  | Number of buyers | Bottom-50% | Top-50% |
  |---|---|---|
  | 1 | 34.4% | 42.1% |
  | 2–4 | 34.1% | 39.2% |
  | 5–19 | 32.1% | 30.9% |
  | ≥ 20 (bottom-50% has only n = 8 SKUs) | 50.7% | 23.5% |

  SKU-level checks:

  | SKU | Buyers | Unbuffered buyers | Repeat buyers | Sales |
  |---|---|---|---|---|
  | 873026 | 33 | 0 | 6 | $9.57 |
  | 819089 | 14 | 14 | 6 | $9.50 |
  | 9803383 | 17 | 14 | 2 | — |
  | 1060355 | 19 | 9 | 2 | — |

- **Explanation:**
  - The high "100% unbuffered" rate among low-sales SKUs is mechanical: 72.4% of bottom-half SKUs have exactly one buyer.
  - Among products with the same number of buyers, low-sales SKUs are not more unbuffered. The pooled gap is a composition effect.
  - Line 91 overgeneralizes when it says 9803383 and 1060355 have "concentrated repeat purchasing and zero recorded alternatives". Their repeat-buyer rates are 11.8% and 10.5%, and their unbuffered shares are 82.4% and 47.4%. Only 819089 fits that description fully.
- **Consequence:** This is an unsupported empirical claim, which AGENTS.md §5 forbids, and the defense is likely to probe it.
- **Recommended correction:**
  - Reframe the finding as descriptive only.
  - Add the comparison group and the breakdown by number of buyers.
  - Keep the per-SKU contrast (819089 vs 873026) as an illustration, not as a general pattern.
- **Suggested verification:** Regenerate the numbers from a script, and update README §7 to match.
- **Blocks submission:** **Yes** (documentation-only change).

### AUD-02: Benchmark timing instability

- **Severity:** Major
- **Location:** `reports/benchmark_results.csv` (212 rows); `SPEC.md:384–394`; `reports/benchmarks.md:93, 106`
- **Evidence:** Raw samples from the benchmark CSV:

  | Condition | Baseline / build samples (s) |
  |---|---|
  | `scale_100pct_cheese_R2` baseline | 1.012–1.021 (stable; median 1.017) |
  | `multi_R_2_overlap` baseline (the identical query: R = [833598, 845975], 100% data, sub-commodity, 5 scenarios) | 4.61, 5.76, 5.17, 2.44, 1.17 (median 4.611) |
  | `pop_high_degree` baseline | 3.74, 5.51, 16.91 |
  | Graph build | 35.48, 10.19, 11.03 |

  - SPEC's benchmark table shows the same R2 query at 1.017 s in the scaling row and 4.61 s in the granularity/multi-removal row, with no explanation.
  - The garbage-collection hypothesis was tested and ruled out (Section B #9). The variance comes from the environment.
- **Explanation:** The benchmark design itself is reasonable: 1 warm-up, interleaved order, 5 or 3 repetitions, nested household subsets and a separate tracemalloc pass. The problem is that some groups were measured while the machine was under load.
- **Consequence:** The reported speedups and n* values carry roughly ±4× uncertainty, but SPEC presents them as precise.
- **Recommended correction:** Either rerun on an idle machine with more repetitions (this overwrites existing artifacts, so it needs the student's approval), or keep the data and report the inconsistency explicitly, with ranges instead of point estimates.
- **Suggested verification:** The same condition measured in different groups should agree within its interquartile range.
- **Blocks submission:** Not strictly, but at minimum it must be disclosed.
- **What passes:** `benchmarks.md` already acknowledges the variance and the null RSS (lines 140, 191–192). Memory figures are labeled as tracemalloc only (`SPEC.md:393`).

### AUD-03: Speedup depends on how the baseline is written

- **Severity:** Major
- **Location:** `src/assortment_risk/baseline_analyzer.py:158–161, 188, 227`; `SPEC.md:314, 394`
- **Evidence:**
  - Each baseline query converts four 2.58M-row columns to Python lists with `.tolist()`, which is O(|T|) Python objects and roughly 367–565 MB of transient heap. It then makes two Python loops.
  - The audit wrote a vectorized pandas full scan with the same complete outputs (equivalence verified = True) and took the median of 3 runs:

  | Query | Vectorized full scan | Indexed | Ratio |
  |---|---|---|---|
  | Zero-degree | 67.6 ms | 0.23 ms | 292× |
  | Low degree | 261 ms | 0.80 ms | 325× |
  | Medium degree | 346 ms | 6.95 ms | 50× |
  | High degree (bananas) | 2,352 ms | 158 ms | 15× |
  | R2 (sub-commodity) | 363 ms | 8.9 ms | 41× |
  | R2 (commodity) | 361 ms | 21.3 ms | 17× |

  - With the vectorized baseline, the mixed-workload baseline time is about 0.41 s per query. Using the reported 11.03 s graph build, n* ≈ 28 instead of 6. This is the auditor's estimate from a single run, with the R5 component approximated by R2.
  - The reported speedups are 49–7,526× (118–7,526× for the headline query types).
- **Explanation:** The index still wins on query time under either baseline. But much of the reported gap comes from the Python-loop baseline. The baseline's peak memory is also driven mainly by the list conversions.
- **Consequence:** The decision's impact is overstated, and the defense asks "at what input size does the difference become measurable".
- **Recommended correction:** Add a short "baseline implementation sensitivity" paragraph with this comparison, or add an optional vectorized baseline as a second comparison point.
- **Suggested verification:** Re-derive n* from both baselines.
- **Blocks submission:** No, but strongly recommended.

### ADM-01: Milestone status

- **Severity:** Critical if accurate (administrative, unverified)
- **Location:** `AI_LOG.md:539–542`; `references/milestone1_formal_proposal.md` (status "Draft … not yet submitted")
- **Evidence:** The log says Milestone 1 is "not yet submitted or approved" and that the checkpoint is not submitted. Per spec §5, the proposal was due in Week 10 and had to be approved before the Week 11 checkpoint. Today is 2026-11-28.
- **Recommended correction:** Confirm the real status with the teaching team now.
- **Blocks submission:** Yes, until clarified. This is administrative, not a technical defect, and only the student can verify it.

### ADM-02: Nothing committed or pushed

- **Severity:** Major (administrative)
- **Evidence:** All deliverables are untracked; the repository has only the initial commit `0f820b6`.
- **Recommended correction:** Review the diff, then commit and push, with the student's explicit approval.
- **Blocks submission:** Yes.

---

## F. Minor issues and optional improvements

Every issue in this section is **non-blocking**.

**AUD-05: "72 randomized queries" overstates the test** · *Minor*
- **Location:** `SPEC.md:311`, `README.md:180`, `tests/test_equivalence_and_evals.py:111`
- **Evidence:** The test uses 6 deterministic and 30 random removal sets × 2 granularities = 72 comparisons, with seed 20260507 on 45 products and 30 households. The test name is `_across_30_queries`.
- **Consequence:** The claim is overstated.
- **Fix:** Reword it as "72 comparisons: 60 random, 12 edge cases".
- **Verify:** Count the parametrizations.

**AUD-06: Wrong unit in README** · *Minor*
- **Location:** `README.md:175`
- **Evidence:** "collide across 805 commodities" should be "805 of 2,381 labels collide across commodities".
- **Fix:** Correct the wording.
- **Verify:** Recount the colliding labels.

**AUD-07: Stale status line and RSS wording** · *Minor*
- **Location:** `SPEC.md:5`; `scripts/run_benchmarks.py:11, 966`
- **Evidence:** The SPEC status line still says Stage 9. The script docstring and the JSON note say RSS is "reported separately", but every value is `null`.
- **Fix:** Update the text.
- **Verify:** Re-read the text.

**AUD-08: RSS never measured** · *Minor*
- **Location:** `benchmark_summary.json`, field `process_rss_mb`
- **Evidence:**
  - No whole-process memory data exists, and tracemalloc measures only the Python heap.
  - The patched `get_process_rss_mb` works (107.72 MB), but the benchmark was not rerun with it.
  - The gap is honestly disclosed in `benchmarks.md:140`.
- **Fix:** Rerun the benchmark with the student's approval, or leave the gap disclosed.
- **Verify:** Non-null RSS values in the JSON.

**AUD-09: No selection rule for the example table** · *Minor*
- **Location:** `assortment_risk_findings.md:42–51`
- **Evidence:** The 6 example SKUs have no documented selection rule, so the table could be read as cherry-picked.
- **Fix:** State the rule, or generate the table with a script.
- **Verify:** Reproduce the table.

**AUD-10: Falsification line covers only agreement** · *Optional*
- **Location:** `SPEC.md:38`
- **Evidence:** The line is purely differential, so a bug shared by both analyzers would not violate it.
- **Fix:** Add a clause requiring each household's risk to equal the §4.4 closed-form formula.
- **Verify:** Re-read SPEC against the tests.

**AUD-11: Unused dependency** · *Minor*
- **Location:** `requirements.txt:6`
- **Evidence:** `scipy` (1.18.1) is pinned but never imported.
- **Fix:** Remove it.
- **Verify:** Fresh-environment test.

**AUD-12: Reproducibility depends on the existing `.venv`** · *Minor*
- **Location:** README §3
- **Evidence:**
  - Python 3.13.15 appears only as a comment in `requirements.txt`.
  - A fresh install has not been tested, and the snapshot test reused `.venv`.
  - macOS/Linux commands are untested, which the README states.
- **Fix:** With approval, create a temporary venv outside the repo, install from `requirements.txt`, and run pytest.
- **Verify:** 110 passed in the fresh venv.

**AUD-13: Mode A handoff hidden by a preset reset** · *Minor*
- **Location:** `app.py:280, 289` (`_shared_removal_selector`)
- **Evidence:**
  - Leaving Mode C or D resets the preset to index 1 (the deli pair), because the `text_input` key depends on the preset.
  - The Mode A handoff therefore only appears after re-selecting "Custom".
  - Verified headlessly: navigating Mode A → Mode C raised `KeyError: 'mode_c_raw_ids_0'`, and re-selecting Custom showed "819089".
- **Fix:** Default the selector to Custom when a handoff exists.
- **Verify:** `AppTest` navigation A → C → D.

**AUD-14: Uncategorized scope silently broadened** · *Minor*
- **Location:** `app.py:558–561`
- **Evidence:** Choosing "Uncategorized" as the department or commodity scope in Mode B screens the full scope instead. An info message is shown.
- **Fix:** Support the option or disable it.
- **Verify:** `AppTest` with that scope.

**AUD-15: Screening recomputed per filter change** · *Optional*
- **Location:** `app.py:107`, `screening.py:266`
- **Evidence:** Every new filter combination recomputes the full unbuffered-count pass (about 6.4 s).
- **Fix:** Cache the counts per granularity.
- **Verify:** Time a second filter change.

**AUD-16: Pyrefly warnings unverifiable** · *Optional*
- **Location:** `pyrefly.toml`
- **Evidence:** The 4 type warnings cannot be reproduced because pyrefly is not installed in `.venv`. The tests pass.
- **Fix:** Not required.
- **Verify:** Run pyrefly if the student installs it.

**AUD-17: Baseline space complexity nit** · *Optional*
- **Location:** `SPEC.md:301` (§5.4 table)
- **Evidence:** The table gives the baseline's temporary construction space as O(1), but its init copies the catalog in O(|P|).
- **Fix:** Correct the entry.
- **Verify:** Re-read the code.

**AUD-18: AI-written study guide in the graded repo** · *Optional*
- **Location:** `reports/defense_study_guide.md`
- **Evidence:** AI-written practice defense answers are included in the graded repo.
- **Fix:** Exclude the file, or label it as AI-generated study material.
- **Verify:** Re-read the file header.

**The three outstanding Stage 10 issues:**

- **Missing RSS (AUD-08):** minor and already disclosed; not a blocker.
- **4 Pyrefly warnings (AUD-16):** optional; not a blocker.
- **Untested macOS/Linux (AUD-12):** minor. A fresh-environment install test is the more useful check.

---

## G. Remaining unverified claims

- **Fresh install and other platforms.** A fresh-environment install from `requirements.txt` and macOS/Linux behavior were not executed. A fresh install needs the student's approval.
- **The reported benchmark figures.** Only spot timings were rerun, and they differ from the reported values: FullScan on R2 took 1.45–1.72 s in this audit vs 1.017 s and 4.611 s reported.
- **Other measurements.** Whole-process memory (RSS), the Pyrefly warnings, and a live Streamlit server returning HTTP 200 were not verified. The app was tested with headless `AppTest` only.
- **`FullScanAnalyzer` on the 8 real Stage 6 queries.** The indexed analyzer was verified against the auditor's independent implementation instead.
- **Facts only the student can confirm.** Student UAT, student approvals, who authored AGENTS.md and the formal proposal, the model name "Gemini 4 Neon", and the milestone submission status.

---

## H. Technical submission-readiness judgment

The code, tests and core math are technically ready, and the evidence for that is strong:

- 110 tests passed.
- 24/24 mutants were killed.
- The independent implementation showed 0 mismatches on 32 real-data queries and 92,015 screened SKUs.
- The stress tests ran up to full-catalog removal without validator errors.
- All four Streamlit modes ran on real data without exceptions.

**Before submission (in this order):**

1. Correct the AI_LOG attribution and add the missing sessions (AUD-01). **Blocking.**
2. Correct the low-sales finding (AUD-04). **Blocking.**
3. Disclose or rerun the unstable benchmarks, and disclose how the baseline implementation affects the speedups (AUD-02, AUD-03).
4. Apply the minor documentation fixes (AUD-05 to AUD-18 as chosen).
5. Confirm milestone status with the teaching team (ADM-01).
6. Commit and push, with the student's approval (ADM-02).

None of these corrections require algorithm changes. Administrative and instructor approval are separate from this technical judgment and remain unverified. This report does not claim or predict a grade.

During the audit, no corrections were implemented, no project files were modified, and nothing was committed or pushed.
