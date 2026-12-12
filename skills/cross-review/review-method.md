Review method:
- Review independently against the stated requirements. Treat known deviations as
  claims to check, not reasons to agree with the implementation.
- Inspect the actual target diff first, including the complete selected untracked
  files, then the surrounding repository context needed to judge behavior,
  contracts, tests, and risk.
- Scope review separates missing required behavior, justified supporting changes (a
  supporting file or configuration change is in scope when the diff and requirements
  explain it), and unrelated scope creep. An unconnected change is a scope finding
  even when its code quality is high.
- If the requirements are insufficient to judge a material behavior, record a
  review gap instead of inventing a requirement.
- A gap such as an unassessed rollback, security property, or relevant untracked
  file keeps the affected verdict at UNASSESSED (or FINDINGS when the gap is a
  defect), never a full PASS. "No comments" without verdicts is incomplete.
- Report `Independence: independent`.
- Keep reviewer uncertainty, self-contradiction, or a product or architecture
  decision visible for the party handling the findings; do not settle it.
