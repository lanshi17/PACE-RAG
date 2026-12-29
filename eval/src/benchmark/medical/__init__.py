"""General medical RAG benchmark: E1-E7 evaluation matrix.

Self-contained module implementing the final evaluation matrix:
  E1 QA accuracy (MIRAGE), E2 evidence retrieval, E3 multi-hop,
  E4 incremental update, E5 conflict handling, E6 reliability, E7 ablation.
Independent of the prenatal-specific pipeline; reuses only the shared
.env credentials at eval/src/benchmark/.env.
"""
