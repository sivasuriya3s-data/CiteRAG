"""Prometheus metrics. Scraped from /metrics (not exposed through nginx)."""
from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram("http_request_duration_seconds", "HTTP latency", ["route"],
                         buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 120, 600))

CHAT_TOTAL = Counter("rag_chat_total", "Chat requests by outcome", ["outcome"])   # answered|refused|error|cancelled|busy
CHAT_LATENCY = Histogram("rag_chat_duration_seconds", "End-to-end chat latency", ["outcome"],
                         buckets=(0.5, 1, 2, 5, 10, 20, 40, 80, 160, 320, 600))
LLM_TOKENS = Counter("rag_llm_tokens_total", "LLM tokens", ["kind"])             # prompt|completion
# Tune MAX_DISTANCE by looking at this: answerable questions cluster low, unanswerable ones high.
TOP_DISTANCE = Histogram("rag_retrieval_top_distance", "Distance of best retrieved chunk",
                         buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.55, 0.6, 0.7, 0.8, 1.0, 1.5))
INGEST_TOTAL = Counter("rag_ingest_total", "Document ingestions by outcome", ["outcome"])
