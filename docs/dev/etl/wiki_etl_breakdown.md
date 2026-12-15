# Reflection on implementation of ETL pipeline.
<!-- Last updated: 2026-12-15 | Edit count: 2 -->
This docs will walk you through one way of top-down thinking process(TDP): Data layer. Sometimes I will link to project structure (another TDP).

## Keywords (GLOSSARY): This should be added to GLOSARRY.md after wiki stuff are all done.
My thought can be complicated sometimes. To get you closer to how i think I define some terminologies in here:
- General cleaning: most common cleaning techniques (the one we are mostly taught in class) to apply that does't involve creating new features. This is created to abstract a set of actions to one groups.
- Materialize views / table (re)built from query: A SQL term. Constrast of View (macro for subquery) or CTE(local variale for a subexpression). It scans the whole record of local db (l0) and store on disk (just like table) for fast access later. It is different from table in a way that it is faster to access than table query (all expensive operation are done before view is created, so it is precomputed read optimization) and used for not up-to-date case (can only be write using REFRESH operation).
- Layers are one-way(unidirection) staircase or flow. I define it layers not components or adapters because:
- Components are interractable parts (bidirection) for all parts exist.
- Adpaters are swappable wrapper.


## Constraints and Rules
Due to limited memory access (23GB or 32GB of RAM will still get cooked) for a big data(more than 35M rows), we decide to publish a few rules:
- Pandas was used for display but never for compute. SQL is for Computation. This ensures no full tables are loaded to Pandas objects (DataFrame) during runtime while ensuring that the transformation process still works.
- Profiling in transformation is the step to transform, and check transformation, and do first-form of EDA process.

## Each layer breakdown
### extract/
- The ingstion was done by just ingesting data when licit and illicit has simialr sizes  but we didn't apply any more selection of that local mirror on top to create a sample. Raw ingestion of exisitng online db at that timestamp (latest of table ingested was 2026-11-23T03:10:00Z). **That is the sample**.
- Layer 0(l0): It is the raw sample that is ingested from online db at the timestamp of ingestion.
- l0 is read-only access. Good practice if you create 2 users for that local db. Write permission to one user when you ingest (write to local db schemas), and another user only read permission on that schema (write for other schema) when ingestion is done and read-only.

### transform/
- transform stage reads l0 and then create their resulted tables in a schema named "transform".
- covers layer 1, 2, and 3.
- every transform scripts are in sql file like we specified in the rules.

### profile/: l0,l5, and more.
- just read and extract main insigths from the local db, exported transformed data to compare chages. it is a starting step in transform process of ETL.

#### L1: clean/
- used for general cleaning on local db (not direct write to l0).
- general cleaning here includes: drop unrelated column (hex_address),dedupliciation (transactions table across schemas), union, flag transactions amount for anomaly.
**Result**:
- this produces: `transform.clean_transactions`, `transform.clean_wallet_hops`, `transform.clean_tx_conflicts`. transform. is the default name of schema to be created for transformation of l0.

#### L2: cohort/
- used to create new tables of wallet-level tables (all tables except transactions) and deduplicate
- apply index (primary for primary key, and secondary indexing using ...)

**result**:
- produces `transform.cohort_wallet`.
**Note**: l1 deduplicates only transaction-related tables. L2 deduplicates the rest of tables.

#### L3: features/
- create features from the dataset of transactions for the 6 hypothesis testing.
- create the table `transform.wallet_features`.

## Other results
The pipeline was proven to work for 8GB RAM machine.
