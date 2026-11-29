# RAID log

Living log. Each row cites the transcript in `inbox/main/` that raised or changed it.

- Risks, Assumptions, Issues, Dependencies use `R-`, `A-`, `I-`, `DEP-` IDs. Decisions use `DEC-`.
- **Side** is the org id of the first listed owner. **Audience** `internal|client` (default `internal`).

## Risks

| ID | Risk | Owner | Side | Audience | Raised | Impact | Likelihood | P | I | Response | Status | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R-001 | Late test data delays migration | Alex | EPAM | client | 2 Nov 2026 | Migration slips | High | 3 | 2 | Escalate to sponsor | Open | inbox/main/2026-11-12.md |
| R-002 | UAT window overlaps client freeze | Alex | EPAM | internal | 9 Nov 2026 | UAT compressed | Medium | 2 | 3 | Agree dates early | Open | inbox/main/2026-11-12.md |

## Assumptions

| ID | Assumption | Owner | Side | Audience | Raised | Validate by | Status | Source |
|---|---|---|---|---|---|---|---|---|
| A-001 | Client approves scope change by 30 Nov | Alex | EPAM | internal | 2 Nov 2026 | 30 Nov 2026 | Open | inbox/main/2026-11-12.md |

## Issues

| ID | Issue | Owner | Side | Audience | Raised | Impact | Action / next step | Status | Source |
|---|---|---|---|---|---|---|---|---|---|

## Dependencies

| ID | Dependency | Owner | Side | Audience | Raised | Needed by | Status | Source |
|---|---|---|---|---|---|---|---|---|
| DEP-001 | Sandbox access (status to confirm) | Acme IT | ACME | client | 2 Nov 2026 | 20 Nov 2026 | To confirm | inbox/main/2026-11-12.md |

## Decisions

| ID | Decision | Date | Decided by | Need by | Status | Audience | Baseline impact | Source |
|---|---|---|---|---|---|---|---|---|
| DEC-001 | Agree UAT sign-off owner | 12 Nov 2026 | Chris | 26 Nov 2026 | Open | client | None | inbox/main/2026-11-12.md |
