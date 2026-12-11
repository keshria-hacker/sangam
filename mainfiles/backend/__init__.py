"""UniversalAI backend package."""

import os as _os

# P4-G3 (D-P4-G3-2): cap BLAS thread pools at 1 before numpy loads.
# Measured on this 1.5-shared-CPU VM: the recall temporal-grouping
# matmul itself is ~1 ms, but OpenBLAS's default thread pool then
# spin-waits and starves the ChromaDB calls that follow it — recall
# warm median 198 ms with default threads vs 68 ms capped, identical
# results. Nothing in the backend needs multithreaded BLAS (the only
# matmuls are small recall matrices; embeddings run on ONNX with its
# own thread setting). setdefault: an operator's explicit env wins.
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    _os.environ.setdefault(_var, "1")
del _os, _var
