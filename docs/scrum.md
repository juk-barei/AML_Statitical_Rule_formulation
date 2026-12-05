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
  - `[BUG - ] Fix trailing slash crash in CLI output path`. Isolated fix in a single argument-parsing function with a deterministic unit test and no side effects on other modules.
  - `[DOC - ] Add local environment setup steps to CONTRIBUTING.md`. Straightforward documentation of known setup commands (`uv sync`, `.env.example` variables) requiring no code exploration.
- **2 (`task:feature` / `task:user-story`):**
  - `[FEAT - ] Add composite index on (address, block_timestamp) in licit.transactions`. Follows an existing SQL migration pattern; requires verifying query execution plans (`EXPLAIN ANALYZE`) and migration idempotency.
  - `[US - ] Filter exported rule metrics by minimum transaction count`. Reuses an existing CLI flag and data-filtering pipeline by adding one parameter and unit test.
- **3 (`task:user-story` / `task:documentation`):**
  - `[US - ] Export 2D activity-stratified rule thresholds to CSV and JSON`. Combines SQL aggregation, statistical percentile calculation, file serialization, and edge-case handling (e.g., empty strata).
  - `[DOC - ] Write architecture and schema reference guide for illicit and licit tables`. Requires inspecting table relationships, indexing strategies, and data lineage across multiple pipeline modules.
- **5 (`task:feature`):**
  - `[FEAT - ] Implement non-parametric hypothesis testing and FPR evaluation pipeline`. Coordinates PostgreSQL cohort queries, statistical tests (Mann-Whitney U / KS), threshold sweeps across heavy-tailed distributions, and diagnostic plot outputs; naturally breaks down into 3–4 unpointed `subtask` sub-issues (`[FEAT - ]`, `[TEST - ]`, `[DOC - ]`).
- **8 (`task:feature`):**
  - `[FEAT - ] Build idempotent batch ETL ingestion pipeline with psycopg COPY and checkpoint recovery`. Involves external raw log parsing, bulk database I/O optimization, memory bounding on multi-million-row batches, duplicate block handling, and failure recovery tests.
- **13 (`task:user-story`):**
  - `[US - ] Implement end-to-end composite risk-scoring engine combining multi-rule weights and backtesting validation`. Spans rule aggregation logic, calibration across multiple behavioral typologies, historical backtesting against labeled cohorts, and performance benchmarking. (Split into smaller 5- or 8-point tasks during refinement if requirements or weighting methods have high uncertainty.)

**Note**: when creating a new parent issue, write the point value into both fields: `num estimate` (numerical field for auto summation in views) and `estimate` (single select option field to guide available options for numerical input; will be deleted soon if proven not that necessary). Leave both fields blank for sub-issues.
### Why Epic is a milestone, not a label.
- Epic can't have point, and doesn't need its own 3rd level label.
- Epic has each task live inside it (`task:user-story`, `task:bug`, `task:feature`, `task:documentation`).

### Sub issue == sub task has no other label. Only label `subtask` can be used for sub issue.

## Guides
### Flow
- Both parent and sub issues should specify or have filled: assignee, start/target date, type, effort, priority, project it belongs to, iteration, and development (PR linked to it). When drafting issues in text, include a short **Project Metadata** summary at the bottom listing these values so they can be applied to the GitHub Project fields.
- Parent and sub issues follow a focused, technical, concise, and comprehensive structure:
  - **Parent issue:** `## Description` section + `## Acceptance Criteria` section (`- [ ]` checklist).
  - **Sub-issue:** `## Description` section + a concise `## Acceptance Criteria` verification check (`- [ ]`) specific to that subtask (derived from the parent's checklist, without duplicating unrelated items).
- Create a parent issue with one exact task type label and matching title prefix:
  - `task:user-story` -> `[US] - `
  - `task:documentation` -> `[DOC] - `
  - `task:feature` -> `[FEAT] - `
  - `task:bug` -> `[BUG] - `
- Estimate points in each project it belongs to, put iteration, then create the parent issue.
- Inside each parent issue, look at the acceptance criteria and create sub-issues (which are the subtasks) inside that parent issue. Many bullet points can create one sub-issue or many sub-issues that are related to it, depending on scope.
- In each sub-issue, title should start with `[DOC] - `, `[FEAT] - `, or `[TEST] - ` (since building a parent task may require implementation, debugging/testing, or documentation). If an unrelated bug is found, create it as a separate parent `[BUG] - ` task rather than a sub-issue.
- The label of a sub-issue must be `subtask` alone.
- Sub-issues do not get story points estimated.
- Link the parent issue, relationships, or blockers accordingly.
- At the end, fill in all remaining logical Project fields following the rules above.

### Notes: 
1. Milestone
- Start and end dates should be logical to the milestone and iteration. 
- A milestone can go through many iterations, as it has many tasks in there.
- Tasks in a milestone can happen in parallel (it is Scrum, not waterfall).
- All tasks in a milestone have to finish by the milestone due date.
- Start and target dates of tasks can't be after the due date of the milestone containing them.
2. Iteration
- Some tasks can go over an iteration. If a start date is in one iteration and ends in another, it belongs to the iteration where the task ends. 

## LICENSE: MIT

## Author: Layhok Leng
