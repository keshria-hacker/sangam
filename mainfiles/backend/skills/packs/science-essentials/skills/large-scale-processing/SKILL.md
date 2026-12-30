---
id: large-scale-processing
name: Large-Scale Processing
category: engineering
invocation: both
description: "Large-scale data processing — stream or chunk data that does not fit in memory, keep every step reproducible, and measure before optimising. Use when a dataset is too large for one pass in memory."
tags: [big-data, chunking, streaming]
triggers: ["process this large dataset", "out-of-core"]
---

# Large-Scale Processing

## Process
1. **Measure first** — data size on disk, memory budget, and the
   cost of one pass. The strategy follows from the numbers; guessing
   the strategy first is how a job runs out of memory at 3 a.m.
2. **Chunk or stream, never load whole** — process in bounded
   chunks or as a stream, with the chunk size chosen from the
   measured budget. No step may assume the full dataset fits in
   memory.
3. **Reconcile row counts at every stage** — in equals out plus
   filtered, with the filter and its count logged. A stage that
   silently drops rows is a bug until proven otherwise.
4. **Checkpoint intermediates** — write each stage's output so a
   failure resumes from the last checkpoint instead of restarting
   from the beginning. Checkpoints carry their input hash, so a
   stale checkpoint cannot be reused silently.
5. **Parallelise last** — get one worker correct and reproducible
   first; only then split the work. Parallelism on top of a wrong
   single-worker result is a faster wrong result.

## Rules
- One command reruns the whole pipeline from scratch, with a fixed
  seed and recorded software versions.
- Never optimise before measuring: the slow stage is found by
  timing, not by guessing.
- A sample is not the dataset — results computed on a sample are
  labelled as such, with the sampling rule stated.

## Validation checklist
- [ ] The data size and memory budget are measured before choosing a strategy.
- [ ] Processing is chunked or streamed; no step assumes the full dataset fits in memory.
- [ ] Row counts are reconciled at every stage (in = out + filtered, with the filter logged).
- [ ] Intermediate results are checkpointed so a failure resumes instead of restarting.
- [ ] The run is reproducible from one command with a fixed seed and recorded versions.
