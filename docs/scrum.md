# Scrum project management in Github project.
## Description
One of the best ways to learn is to reinvent the concept to a new context that requires you to adopt it to be usable.
### Inspirations
- Jira is another platform from github (dev needs 2 platform switching) 
- Github integration in Jira doesn't work (at least now), and is a third-party app (someone in the middle).
- I can get more built-in analytics than Jira provides.
- I want to learn Scrum better.
- I want my profile to look cool (larp).

## Review some scrum concepts:
- Epic: Collection of tasks. Can't be completed in a sprint. Can't have point estimate.
- Task: a task is something with point assigned to it (num estimate field for this project template). It has many categorical types: user story, bug, feature, or documentation. Ex: User story on customization of exporting data, DB migration, or build internal benchmark tools. 
- User story: a type of task. a story of a user of the product that can be complete during sprint. (a user story should be able to be completed in less than a sprint cuz we have to manage many user stories in a sprint).
- Bug: a type of task. Use for issue that need bug fixing.
- Feature: a type of task. A big feature to build not from user story.
- Documentation: A type of task. Used for documentation of concepts or guides in the codebase.
- Subtask: Under each type of task. A task may choose to include it or not. A subtask is the smallest component in sprint. It is the task to be completed under a task or a user story. It can't have children element (a subtask can't have subtask inside of it).

## Core components mapping (`Jira -> Github Project`):
1. Epic -> Milestone.
2. Task -> exact labels: `task:user-story`, `task:feature`, `task:bug`, or `task:documentation`. Used for parent issues only and need to have point assigned to it.
3. Subtask -> exact label: `subtask`. Used for sub-issues only (never nested inside another sub-issue).

## Customized design decision
### User story format
As a [user group], I want [feature], so that [goal]. Then has acceptance criteria with bullet points of `- [ ]`, which are used to derive sub-issues based on those bullet points.

### Task points
Story points are evaluated based on uncertainty and complexity, not pure hour spending on it. So it measures the accumulation of complexities. Since Milestones already handle Epic-level scope, tasks use a capped Fibonacci sequence from 1 to 13:
- 1: Baseline anchor: isolated, zero-uncertainty task. e.g., single DB index, minor bug fix, or short config/doc update.
- 2: Simple, well-understood task following an existing pattern.
- 3: Standard self-contained task spanning a couple of components with unit tests.
- 5: Complex task with multiple components, edge cases, or integration testing.
- 8: High complexity/uncertainty task touching multiple subsystems.
- 13: Maximum task size for a single sprint.

#### Examples of Task Points
- **1 (`task:bug` / `task:documentation`):**
  - `[BUG] - Fix trailing slash crash in CLI output path`. Isolated fix in a single argument-parsing function with a deterministic unit test and no side effects on other modules.
  - `[DOC] - Add local environment setup steps to CONTRIBUTING.md`. Straightforward documentation of known setup commands (`uv sync`, `.env.example` variables) requiring no code exploration.
- **2 (`task:feature` / `task:user-story`):**
  - `[FEAT] - Add composite index on (address, block_timestamp) in licit.transactions`. Follows an existing SQL migration pattern; requires verifying query execution plans (`EXPLAIN ANALYZE`) and migration idempotency.
  - `[US] - Filter exported rule metrics by minimum transaction count`. Reuses an existing CLI flag and data-filtering pipeline by adding one parameter and unit test.
- **3 (`task:user-story` / `task:documentation`):**
  - `[US] - Export 2D activity-stratified rule thresholds to CSV and JSON`. Combines SQL aggregation, statistical percentile calculation, file serialization, and edge-case handling (e.g., empty strata).
  - `[DOC] - Write architecture and schema reference guide for illicit and licit tables`. Requires inspecting table relationships, indexing strategies, and data lineage across multiple pipeline modules.
- **5 (`task:feature`):**
  - `[FEAT] - Implement non-parametric hypothesis testing and FPR evaluation pipeline`. Coordinates PostgreSQL cohort queries, statistical tests (Mann-Whitney U / KS), threshold sweeps across heavy-tailed distributions, and diagnostic plot outputs; naturally breaks down into 3–4 unpointed `subtask` sub-issues (`[FEAT] -`, `[TEST] -`, `[DOC] -`).
- **8 (`task:feature`):**
  - `[FEAT] - Build idempotent batch ETL ingestion pipeline with psycopg COPY and checkpoint recovery`. Involves external raw log parsing, bulk database I/O optimization, memory bounding on multi-million-row batches, duplicate block handling, and failure recovery tests.
- **13 (`task:user-story`):**
  - `[US] - Implement end-to-end composite risk-scoring engine combining multi-rule weights and backtesting validation`. Spans rule aggregation logic, calibration across multiple behavioral typologies, historical backtesting against labeled cohorts, and performance benchmarking. (Split into smaller 5- or 8-point tasks during refinement if requirements or weighting methods have high uncertainty.)

**Note**: when creating a new parent issue, write the point value into both fields: `num estimate` (numerical field for auto summation in views) and `estimate` (single select option field to guide available options for numerical input; will be deleted soon if proven not that necessary). Leave both fields blank for sub-issues.
### Why Epic is a milestone, not a label.
- Epic can't have point, and doesn't need its own 3rd level label.
- Epic has each task live inside it (`task:user-story`, `task:bug`, `task:feature`, `task:documentation`).

### Sub issue == sub task has no other label. Only label `subtask` can be used for sub issue.

## Guides
### Flow
- Apply the Scrum metadata to **every issue, open or closed**: assignee, start date, target date, issue type, effort, priority, project, iteration, and development/source reference. When drafting an issue, include a short **Project Metadata** summary at the bottom so the fields can be applied and verified.
- Dates must describe the planned work interval and agree with the selected iteration. For completed historical work, use available evidence (such as the linked PR's creation/merge dates and the issue's completion) to reconstruct a reasonable past interval; never substitute today's date or invent precision unsupported by the record. Keep the target date on or before the milestone due date.
- Parent and sub-issues use a focused, technical, concise structure: `## Description` plus `## Acceptance Criteria` checkboxes. A sub-issue has a concise verification check derived from its parent's criteria and avoids unrelated criteria.
- Use exactly one task label and matching title prefix on each parent issue: `task:user-story` -> `[US] - {imperative description}`; `task:documentation` -> `[DOC] - {imperative description}`; `task:feature` -> `[FEAT] - {imperative description}`; `task:bug` -> `[BUG] - {imperative description}`. Do not put spaces inside the brackets or use the old `[DOC - ]` style.
- Create the parent issue, set its project/iteration and estimate, then create any needed sub-issues from its acceptance criteria. Sub-issue titles start with `[DOC] - `, `[FEAT] - `, or `[TEST] - `; an unrelated bug is a separate parent `[BUG] - ` issue. A sub-issue has only the `subtask` label, no story-point estimate, and no children.
- Keep Scrum work parallel. Use the parent-child relation for subtasks. Add a **blocked by** dependency only when the issue cannot meet its acceptance criteria until the other issue's output exists; do not make a merely related task a blocker. Use a normal issue reference under **Related** for shared scope, handoffs, or context that do not prevent parallel progress. Record both kinds explicitly in the issue description when useful.
- Every issue needs a **Development / source** reference: link the implementing PR for completed/in-progress code, or link the relevant code/docs path or design source if no PR exists. Add the reciprocal issue reference to the PR description when practical. Do not use closing keywords for a PR unless merging it is intended to close that issue.
- After edits, verify title/label agreement, parent-child hierarchy, blockers versus related work, dates/iteration alignment, and source links. Apply and verify these fields for closed issues too.


### Creating consistent issues (required checklist)
Before creating an issue:
1. Before planning new work for the current project, review the existing open and closed issues and open and merged PRs against the current code, tests, and docs. First find past work that is already completed but is still open or not tracked correctly. Update the old issue with the real PR or source, and close it only after its acceptance criteria are verified. If only some criteria are complete, update the issue and keep only the unfinished work open. Do not create a new issue for work that is already represented by an issue or completed in a PR. Finish this review and update of past work before creating issues for new future work, unless urgent work needs to be recorded first.
2. Choose the correct milestone and iteration from the actual phase and target/end date. Work in separate milestones may happen in parallel; do not make a dependency just because one task appears earlier in a phase plan.
3. For a parent task, choose one exact task label/type and matching title prefix, estimate its points from the capped Fibonacci scale, and fill both `num estimate` and `estimate`. Leave story points blank for every sub-issue.
4. Add dates, assignee, priority, effort, project, iteration, milestone, and development/source references. For completed work, use the linked PR's real timeline to reconstruct start/target dates; do not use the date the tracking issue was later created as a substitute for when the work happened.
5. Create only the subtasks needed to express remaining or completed component work, attach each to its parent, and verify that no subtask has children. Link true blockers as dependencies and non-blocking context as related issues.

Use these body shapes so all issues have the same discoverable sections. Replace every placeholder before saving; use `N/A` only when genuinely inapplicable and explain why.

**Parent task body**
```markdown
## Description
As a [user group], I want [capability], so that [outcome].

## Acceptance Criteria
- [ ] [Observable, verifiable outcome]

## Relationships
- Blocked by: [issue links or N/A]
- Related: [issue links or N/A]

## Development / source
- PR: [implementing/relevant PR or N/A]
- Code/docs: [relevant path or design source]

## Project Metadata
- Type:
- Label:
- Assignee:
- Project:
- Milestone:
- Iteration:
- Start date:
- Target date:
- Priority:
- Effort:
- Story points (parent only):
```

**Sub-issue body**
```markdown
## Description
[Small, independently verifiable component of the parent task.]

## Acceptance Criteria
- [ ] [Specific verification check derived from the parent's criteria]

## Relationships
- Parent: [parent issue]
- Blocked by: [issue links or N/A]
- Related: [issue links or N/A]

## Development / source
- PR: [implementing/relevant PR or N/A]
- Code/docs: [relevant path or design source]

## Project Metadata
- Type:
- Label: subtask
- Assignee:
- Project:
- Milestone:
- Iteration:
- Start date:
- Target date:
- Priority:
- Effort:
- Story points: N/A (sub-issues are unpointed)
```

### Notes: 
1. Milestone
- Start and end dates should be logical to the milestone and iteration. 
- A milestone can go through many iterations, as it has many tasks in there.
- Tasks in a milestone can happen in parallel (it is Scrum, not waterfall).
- All tasks in a milestone have to finish by the milestone due date.
- Start and target dates of tasks can't be after the due date of the milestone containing them.
2. Iteration
- Set an iteration on every issue, including closed/historical issues, based on the issue's target/end date. If the work spans iterations, assign it to the iteration in which it is expected to finish; update the target date if the selected iteration and target disagree.
- A task may span iterations and may progress alongside related tasks. Iteration membership is a planning window, not a blocker or a waterfall sequence. 

## LICENSE: MIT

## Author: Layhok Leng
