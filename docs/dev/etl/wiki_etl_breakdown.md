# Reflection on implementation of ETL pipeline.
This docs will summed up main decision behind implementation in each step.
## General ideas
Understand the pipeline is built based on 5 layers of data access.
Due to limited memory access (23GB or 32GB of RAM will still get cooked) for a big data(more than 35M rows), we decide to publish a few rules:
- Pandas was used for display but never for compute. SQL is for Computation. This ensures no full tables are loaded to Pandas objects (DataFrame) during runtime while ensuring that the transformation process still works.
- Profiling in transformation is the step  to transform, and check transformation, and do first-form of EDA process.
-
## Each component breakdown
### Extract
- Is built as layer 0. It is the only access layer to the local db.
-

### Transform
- can access to layer 1, 2, and 3. Transform to separated schema

## Result
The pipeline was proven to work for  8GB RAM machine.
