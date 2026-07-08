# Vendored DeepDoc Runtime

This directory contains the local DeepDoc runtime used by AgentX PDF ingestion.

Source attribution is in `NOTICE`; license text is in `LICENSE`.

Large `.onnx` / `.model` weights are not committed. The runtime can download
missing weights on first use, or they can be placed locally under:

```text
rag/res/deepdoc/
```

Do not commit runtime caches, downloaded weights, or local smoke outputs.
