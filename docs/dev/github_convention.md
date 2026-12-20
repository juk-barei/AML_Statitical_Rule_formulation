# Guide to do github collaboration
<!-- Last updated: 2026-12-20 | Edit count: 2 -->
## Define categories 
### Based on project development
Following are categories in project development:
- ETL
- EDA
- HP_TEST: for hypothesis testing.
- STL: for statistical learning.
In each they have their own sub categories:
- ETL: has ingest(more intuitive than extract), transform, and load.
- EDA: univariate, bivariate, multivairate, profile, and other stuff.
- HP_TEST: H1, H2, H3, H4, H5, H6
- STL: TBD.
**Note**: that they are matched to how the directories and files are structured. It is intuitive to work with. I spent hours to figure that simple things out, I won't list everything, but you get the idea.
### Based on Labels
There are these 11 labels:
- BUG: fix bugs, do cleanup on stuff like old files or dependencies fix.
- FEAT: create new features.
- DOC: wrote new documentation. This is when you commit changes with not new code writing only. if you build new features and also documented it then commit, then use other labels.

## Create new branch
Format: `author/stage` (one active branch per top-level stage per author — **do not** create a new branch for every sub-folder or small fix).

Allowed stage branches:
- `author/etl`
- `author/eda`
- `author/hp_test`
- `author/stl`
- `author/benchmark`
- `author/general` (cross-cutting CLI, docs, config)

Example 1: `layhok/etl`
Example 2: `Hong/hp_test`
## Writing commit message 
Format: `[label-sub-category]: short description of changes specifying sub categories worked on.`
**NOTE:** Sub category should be in lowercase.
Example 1: `[FEAT-tranform]: cleaned missing values in licit db.` 
Example 2: `[FEAT-univariate]: visualized fan-in&out of licit wallets.` 
Example 3: `[BUG-univariate]: Fixed plot type and color combination.` 
Example 4: `[DOC-load]:  Documented flow of modular exporting data`
**Special case**: sometimes, it doesn't fit any of the sub category then you can utilize `general`. This is for special case like commit this document, not for exploit for bad practices. Bad practice in local change should suffer manual adding for remote push.
## Scope & Branch Hygiene:
- **Stage-scoped branches, many commits:** Keep working and pushing multiple `[LABEL-sub_category]: ...` commits to the same stage branch rather than spawning a new branch for every sub-folder or small fix.
- **Stay within your stage:** Avoid mixing unrelated stages in one branch; use `author/general` only for cross-cutting CLI, docs, or config changes.
- **Prune merged branches:** Delete local and remote (`origin/`) branches after merging into `main` so the repository stays clean.

**ADVICE**: To do the above correctly and effectively, you should try to explore the whole repo and read documentation first.

