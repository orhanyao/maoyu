# 识别模型与使用说明

猫遇识别模块实现了项目第二代「YOLO11 目标检测 → DenseNet121 特征提取 → 身份图库余弦检索」核心管线，并同时提供零额外依赖的轻量离线模式以便快速体验业务流程。

## 两种运行模式对比

| 模式 | 检测与特征提取方式 | 适用场景与特点 |
| --- | --- | --- |
| `lightweight`（默认） | 16×16 空间 RGB + 三通道颜色直方图 + 余弦检索 | 无需下载深度学习依赖与权重，启动快，适合单猫裁剪图演示完整流程 |
| `deep` | YOLO11n（COCO `cat` 类）多猫目标检测 + DenseNet121 1024 维全局池化特征检索 | 真实神经网络 CPU 推理，支持多猫定位与空图拒检，对应第二代检测+检索技术路线 |

- `deep` 模式下无猫图片返回空列表；缺少依赖或权重时明确返回 HTTP 503 提示，不会静默降级或请求期间偷偷下载权重。
- 两种模式通过 `feature_version` 严格隔离，切换模式后需在猫咪档案中重新登记参考照片。
- 每只猫可登记多张不同角度的参考照，检索时取同猫多张参考图的最高余弦分；低于阈值或前两名差距不足时返回不确定/未知提示，供人工核对。

## 安装 CPU 深度学习模式

在已安装 `requirements.txt` 的虚拟环境中运行（Python 3.11 或 3.12）：

```bash
python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-ml.txt
python scripts/prepare_models.py
```

启用深度模式启动：

```powershell
# Windows PowerShell
$env:MAOYU_MODEL_MODE = 'deep'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
# macOS / Linux
export MAOYU_MODEL_MODE=deep
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

权重默认缓存在 `models/`（已列入 `.gitignore`），下载完成后即可完全离线推理。建议可用内存 ≥ 4 GB、磁盘空余 ≥ 2 GB。

## 真实推理自检

安装完成后，可使用自有或公开许可的猫照片运行真实推理验证：

```bash
python scripts/check_models.py --image path/to/two-cats.jpg --expect-cats 2
python scripts/check_deep_workflow.py --image path/to/single-cat.jpg --multi-image path/to/two-cats.jpg
```

## 模型来源与许可

- **YOLO11n**：来自 [Ultralytics YOLO11](https://docs.ultralytics.com/models/yolo11/)（[权重地址](https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt)），遵循 [Ultralytics AGPL-3.0 / Enterprise 许可](https://www.ultralytics.com/license)。
- **DenseNet121**：来自 [Torchvision](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.densenet121.html)（[权重地址](https://download.pytorch.org/models/densenet121-a639ec97.pth)），代码遵循 BSD-3-Clause。
- `scripts/prepare_models.py` 校验 DenseNet 官方 SHA-256 前缀，并将完整校验和写入本地 `models/manifest.json`。

## 后续微调与演进方向

本开源版使用通用预训练权重以保证开箱可复现。在获取经授权的社区多角度猫个体数据集后，可在现有接口上按以下步骤提升真实场景准确率：按拍摄批次划分训练/测试集，针对猫脸与复杂姿态微调检测器，在身份标签上对 DenseNet 或第三代双流 ViT 进行度量学习/对比学习微调，并基于未知猫测试集重新校准拒识阈值。
