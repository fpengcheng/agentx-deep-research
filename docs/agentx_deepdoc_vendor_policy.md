# AgentX DeepDoc Vendor Policy

AgentX vendors a small DeepDoc runtime under:

```text
src/open_deep_research/vendor/deepdoc_runtime/
```

Keep the runtime source, `LICENSE`, `NOTICE`, and lightweight metadata in Git.
Do not commit large `.onnx` / `.model` weights, caches, smoke outputs, or local
workspace data.

Model weights are local runtime assets. On first use, the runtime can download
missing weights; developers may also place them manually under:

```text
src/open_deep_research/vendor/deepdoc_runtime/rag/res/deepdoc/
```

The vendored runtime is adapted from RAGFlow / InfiniFlow under Apache License
2.0. Preserve upstream license headers and update `NOTICE` when the vendored
scope changes.
