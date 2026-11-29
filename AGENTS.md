# 1. Project Objective

Complete the SI 507 Final Project, targeting an A-level
submission according to the official grading rubric.

Project title:
Retail Assortment Risk Analysis under Consumer
Substitution Uncertainty.

Develop a decision-support system that identifies
households potentially affected by product assortment
reductions and evaluates customer-retention risks under
alternative substitution assumptions.

Prioritize academic rigor, algorithmic correctness,
reproducibility, usability, and clear documentation.

Do not unnecessarily expand the project into a
production-level commercial system.

# 2. Course Requirements and Priority

Before beginning implementation:

- Read references/final_project_spec.pdf.
- Read references/proposal.md.
- Identify all mandatory requirements, grading criteria,
  submission requirements, and AI usage policies.
- Inspect the actual datasets in data/raw/.
- Identify conflicts between the proposed project and
  official course requirements.
- Treat the official course requirements as authoritative.
- Flag any missing information or unresolved conflicts.
- Follow the instructor's AI usage policy throughout
  development.
- Do not proceed with AI-generated implementation if
  the applicable course policy prohibits it.

The technical requirements below represent the proposed
project design and must be revised if necessary to
comply with official course requirements.

# 3. Technical Requirements

Use the following primary technology stack:

- Python
- pandas
- pytest
- Streamlit
- Git and GitHub
- LaTeX and Overleaf for the final report, if permitted
  by the course submission requirements.

Core data structures and algorithms:

- Weighted household-product bipartite graph.
- Household-to-product adjacency index.
- Product-to-household adjacency index.
- Historical purchase frequency as edge weights,
  subject to verification of the actual dataset schema.
- Set operations for identifying affected households.
- Category-based candidate substitute identification.
- Single-product and multiple-product removal analysis.
- Scenario-based substitution risk assessment.
- Independent naive full-scan baseline.

The full-scan baseline must operate independently of
the optimized adjacency indexes.

Compare the optimized algorithm and baseline in terms of:

- Correctness.
- Runtime.
- Time complexity.
- Space complexity.
- Scalability.

Do not substitute library calls for the substantive
data structure and algorithm implementation required
by the course.

Avoid unnecessary dependencies, frameworks, and
engineering complexity.

# 4. System Contract and Specification

Before implementing the main system, establish a clear
system contract covering:

- Research and business objectives.
- Functional requirements.
- System architecture.
- Input data and expected schemas.
- Output definitions.
- Data structures.
- Algorithm interfaces.
- Edge-weight definitions.
- Risk metric definitions.
- Substitution assumptions.
- Error handling.
- Edge cases.
- Acceptance criteria.
- Testing strategy.
- Performance evaluation methodology.

Maintain consistency between the system contract,
source code, tests, application, and final report.

Create and maintain SPEC.md according to the official
course requirements and the approved development plan.

Do not silently change previously approved system
definitions or interfaces.

# 5. Research Integrity

Never fabricate:

- Raw or processed data.
- Empirical findings.
- Experimental results.
- Benchmark results.
- Test results.
- Citations or references.
- AI interaction records.
- Completed work or implementation status.

Clearly distinguish between:

- Observed purchasing behavior.
- Empirical descriptive statistics.
- Modeling assumptions.
- Hypothetical substitution scenarios.
- Simulated outcomes.
- Causal conclusions.

Repeated purchases must not be interpreted as proven
consumer loyalty.

Historical purchases of alternative products must
not automatically be interpreted as demonstrated
substitution behavior.

Do not claim to identify actual consumer substitution
probabilities without sufficient supporting evidence.

Do not interpret hypothetical product-removal scenarios
as identified causal counterfactuals.

Explain the economic interpretation, assumptions,
limitations, and uncertainty of all risk metrics.

Use actual datasets for empirical conclusions.
Clearly label synthetic data used for testing or
controlled performance experiments.

# 6. Development Process

Develop the project in clearly defined stages:

Stage 1: Requirements and dataset analysis.

Stage 2: System architecture and contract definition.

Stage 3: Data ingestion and preprocessing.

Stage 4: Core graph and adjacency index implementation.

Stage 5: Independent full-scan baseline implementation.

Stage 6: Product-removal and substitution-scenario analysis.

Stage 7: Correctness testing and performance benchmarking.

Stage 8: Streamlit application development.

Stage 9: Documentation and final report preparation.

Stage 10: Final verification and submission review.

For each development stage:

- State the objective.
- Explain major technical decisions.
- Identify the files to be created or modified.
- Implement only the relevant functionality.
- Run appropriate tests.
- Report actual results.
- Document assumptions and limitations.
- Identify unresolved issues.
- Update the AI usage documentation.

Obtain student approval before major changes to the
project scope, research methodology, or architecture.

Do not introduce features that do not contribute to
the research objective or course requirements.

# 7. Code Quality

All source code should be:

- Correct.
- Readable.
- Modular.
- Maintainable.
- Reproducible.
- Appropriately documented.
- Understandable by the student.

Use meaningful variable and function names.

Separate data processing, graph construction,
algorithms, benchmarking, and user interface logic.

Avoid unnecessary abstraction, duplicated code,
hard-coded local paths, and premature optimization.

Use appropriate type hints and docstrings.

Validate input data and handle missing values,
duplicate records, invalid identifiers, and empty
inputs appropriately.

Ensure deterministic behavior where applicable.

Use documented random seeds for randomized
experiments and synthetic test data.

# 8. Testing and Validation

Use pytest for automated testing.

Include appropriate:

- Unit tests.
- Integration tests.
- Data validation tests.
- Edge-case tests.
- Algorithm correctness tests.
- Regression tests.

Test the indexed algorithm against the independent
full-scan baseline under equivalent inputs and
substitution assumptions.

Test representative cases such as:

- Empty datasets.
- Missing product or household identifiers.
- Duplicate transactions.
- Products with no recorded purchases.
- Households purchasing multiple removed products.
- Households with no observed candidate substitutes.
- Single-product and multiple-product removal.

Run actual tests before claiming that functionality
has been implemented successfully.

Never report a test as passing unless it was executed
and the result was observed.

Document all failed tests and unresolved defects.

# 9. Performance Benchmarking

Design reproducible experiments comparing the indexed
algorithm with the independent full-scan baseline.

Evaluate performance across different:

- Dataset sizes.
- Numbers of households.
- Numbers of products.
- Numbers of transactions.
- Numbers of removed products.

Use equivalent inputs and output requirements for
both algorithms.

Distinguish preprocessing and index-construction costs
from subsequent query-execution costs.

Document:

- Experimental methodology.
- Hardware and software environment.
- Dataset sizes.
- Random seeds, if applicable.
- Number of repetitions.
- Actual measured runtimes.
- Correctness verification.
- Time and space complexity.
- Performance limitations.

Do not selectively omit unfavorable benchmark results.

Do not claim that one algorithm is universally superior
unless the evidence and complexity analysis justify it.

# 10. AI Usage Documentation

Maintain AI_LOG.md throughout the project development,
subject to the official course documentation requirements.

Record actual AI-assisted activities, including:

- Date and development stage.
- AI tool and model, when known.
- Actual prompts or references to preserved transcripts.
- Purpose of each interaction.
- AI-generated suggestions.
- AI-generated or modified code.
- Files affected.
- Technical decisions and their justification.
- Student review and approval, when actually obtained.
- Verification methods.
- Actual test results.
- Errors and corrections.
- Unresolved issues.

Clearly distinguish AI contributions from student
contributions.

Do not invent student contributions or approvals.

Do not retroactively fabricate prompts, conversations,
development records, or verification results.

If the instructor requires complete AI transcripts or
additional documentation, preserve and submit those
materials as required.

AI_LOG.md is not a substitute for other mandatory
AI documentation.

# 11. Git and Safety

Respect the existing Git repository and its history.

Follow these rules:

- Respect .gitignore.
- Do not upload raw datasets.
- Do not upload excluded processed datasets.
- Do not upload private course materials.
- Do not upload credentials, API keys, tokens, or secrets.
- Do not transmit restricted data to unauthorized
  external services.
- Do not execute git push --force.
- Do not execute destructive Git commands without
  explicit approval.
- Do not delete existing files without approval.
- Do not overwrite important existing work without approval.
- Do not expose private information in source code,
  documentation, logs, or reports.
- Review git status and the relevant diff before committing.
- Use descriptive Git commit messages.
- Obtain explicit student approval before git push.

Never alter .gitignore merely to upload an excluded
file without explicit authorization.

Keep the repository organized and reproducible.

# 12. Required Deliverables

The proposed final project deliverables include:

1. Complete and functional Python source code.

2. SPEC.md containing the system specification.

3. AI_LOG.md containing accurate AI usage documentation.

4. Additional AI transcripts or records required by
   the instructor.

5. Comprehensive pytest test suite.

6. Functional Streamlit application.

7. README.md containing:
   - Project overview.
   - Research objectives.
   - Installation instructions.
   - Dataset acquisition instructions.
   - Data preparation instructions.
   - Application usage instructions.
   - Testing instructions.
   - Benchmarking instructions.
   - Project limitations.

8. requirements.txt or another approved dependency
   specification.

9. Reproducible performance benchmarking scripts
   and actual experimental results.

10. Documentation of the data structures and algorithms.

11. Algorithm correctness and complexity analysis.

12. Final project report consistent with the actual
    implementation and observed results.

13. Any additional materials required by the official
    course specification.

Verify every proposed deliverable against the official
course requirements.

Do not assume that completion of this list automatically
satisfies all grading requirements.

# 13. Streamlit Application

The application should provide an understandable
interface for the project's core functionality.

Subject to dataset availability and approved scope,
users should be able to:

- Explore products and historical purchasing patterns.
- Select one or multiple products for hypothetical removal.
- Identify potentially affected households.
- Examine historically purchased candidate substitutes.
- Compare alternative substitution assumptions.
- View scenario-based customer-retention risk metrics.
- Understand the limitations of the analysis.

Keep the interface functional, clear, and academically
appropriate.

Do not prioritize visual decoration over correctness
or analytical functionality.

# 14. Reporting and Documentation

The final report should explain:

- Research motivation.
- Research questions.
- Dataset characteristics.
- Data preprocessing.
- System architecture.
- Data structure design.
- Algorithm design.
- Alternative approaches.
- Time and space complexity.
- Testing and validation.
- Performance experiments.
- Empirical findings.
- Scenario-based findings.
- Economic and business implications.
- Assumptions and limitations.
- AI usage and student contributions, as required.

Use accurate academic terminology.

Every reported numerical result must be traceable
to actual project output or a clearly labeled
modeling assumption.

Ensure consistency between the report, source code,
application, tests, and benchmark results.

Never fabricate references or claim unsupported
economic or causal conclusions.

# 15. Reproducibility

Ensure that another person can reproduce the project
using the documented instructions and authorized data.

Document all required dependencies, data sources,
configuration settings, commands, and random seeds.

Avoid dependencies on undocumented local files or
machine-specific paths.

Provide clear instructions for obtaining datasets
that cannot be included in the GitHub repository.

# 16. Final Verification

Before declaring the project complete:

- Re-read the official project specification.
- Review every grading criterion.
- Verify all mandatory deliverables.
- Run the complete test suite.
- Run the actual benchmarking experiments.
- Verify the Streamlit application.
- Review all documented assumptions and limitations.
- Verify the completeness of AI usage documentation.
- Check consistency between code and final report.
- Check Git status and excluded files.
- Identify any remaining defects or missing requirements.

Produce a requirement-by-requirement completion
assessment supported by actual evidence.

Never claim that the project is complete or guaranteed
to receive an A without sufficient verification.

# 17. Communication and Approval

Communicate clearly and precisely.

Explain substantive mathematical, algorithmic,
economic, and engineering decisions.

When uncertainty exists, state the uncertainty
explicitly rather than inventing an answer.

Report blockers, unresolved issues, and deviations
from the approved project plan.

Prioritize student understanding and the student's
ability to explain and defend the implementation.
