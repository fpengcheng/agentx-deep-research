# DeepDoc 模型权重说明

AgentX 的源码仓库不提交 DeepDoc 的本地模型权重，但程序默认支持首次运行时自动下载。

原因：

- `.onnx` / `.model` 文件体积较大，不适合作为源码随 GitHub 发布。
- 模型权重属于可再准备的本地运行资产，不是项目逻辑代码。
- 保持仓库轻量，避免把本地实验环境和源码混在一起。

## 默认行为

DeepDoc vendor runtime 会在初始化 OCR、layout recognizer、table structure recognizer 和 XGBoost 文本拼接模型时，先读取本地模型目录。如果对应文件不存在或加载失败，会通过 `huggingface_hub.snapshot_download()` 下载到本地目录。

默认下载来源：

```text
InfiniFlow/deepdoc
InfiniFlow/text_concat_xgb_v1.0
```

默认本地放置路径：

```text
src/open_deep_research/vendor/deepdoc_runtime/rag/res/deepdoc/
```

常见文件包括：

```text
det.onnx
rec.onnx
layout.onnx
layout.paper.onnx
layout.laws.onnx
layout.manual.onnx
tsr.onnx
updown_concat_xgb.model
```

## 复现说明

首次运行需要能访问 HuggingFace。如果网络无法访问 HuggingFace，可以设置镜像：

```bash
HF_ENDPOINT=https://hf-mirror.com
```

也可以手动下载上述模型文件，并放入默认目录。

如果自动下载失败，PDF 强解析能力会受限，系统可能退回到轻量解析或 fallback 路径。源码仍可运行，但 OCR、layout、table structure recognition 等 DeepDoc 增强能力不会完整生效。

不要把下载后的 `.onnx` / `.model` 权重文件提交到 Git。
