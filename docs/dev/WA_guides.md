# WA Team Guide & Setup (`wallet_serving`)

Use this guide if you are on the Web Application (WA) team integrating the `wallet_serving` layer and `S1`–`S6` APIs.

> **Newcomers running the analysis pipeline:** Use the default QuickStart in [`README.md`](../../README.md).
> **DEP team / full-stack ETL:** See [`DEP_guides.md`](DEP_guides.md).

## Prerequisites

Run commands from `dev/data_analysis`:

```bash
uv sync
uv pip install -e .
```

## `wallet_serving` Setup & Contract

1. Review the `wallet_serving` schema, post-COPY indexing contract, and `S1`–`S6` API mapping in the WA handoff document:
   - [`docs/dev/etl/load/handoff-webapp-team.md`](etl/load/handoff-webapp-team.md)

