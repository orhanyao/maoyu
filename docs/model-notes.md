# 识别模型与使用边界

本项目复现结项报告中「YOLO11 检测 → DenseNet 特征 → 个体档案 → 治理记录」的基本流程。原项目的 200 多只猫、近 5000 张照片和专用训练权重未随材料提供，因此这里不复用、不声称验证了原项目报告的准确率。

## 两种运行模式

| 模式 | 检测与特征 | 适用范围 |
| --- | --- | --- |
| `lightweight`（默认） | 用户先裁剪单猫图片；16×16 空间 RGB + 颜色直方图；余弦相似度 | 无需模型下载的离线流程演示；无法判断图片是否含猫，也不适合真实身份判定 |
| `deep` | YOLO11n 的 COCO `cat` 类（类别 15）检测猫全身，裁剪后用 ImageNet DenseNet121 的 1024 维平均池化特征检索 | 真实神经网络推理与多猫检测的基线；不是专用猫脸检测器，也不是经过个体重识别训练的模型 |

deep 无猫时返回空检测列表；模型没有安装时明确报错，不会自动退回另一种算法。请求期间不下载权重。两种模式的特征版本不同，切换后必须重新上传参考照片；后端只匹配当前特征版本。

每只猫可保存多张参考照片。检索先计算每张参考照片的余弦相似度，再取每只猫最高分；最高分未达到阈值或前两名差距不足时返回「未知/需人工确认」。相似度不是置信概率。通用预训练特征容易将同毛色猫混淆，所有识别结果都需要人工确认，不能仅凭识别分数执行绝育、领养或医疗操作。

## 安装 CPU 深度学习模式

在已安装基础依赖的虚拟环境中运行（推荐 Python 3.11 或 3.12）：

```sh
python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-ml.txt
python scripts/prepare_models.py
```

PowerShell 启动前设置：

```powershell
$env:MAOYU_MODEL_MODE = 'deep'
```

Linux/macOS：

```sh
export MAOYU_MODEL_MODE=deep
```

权重默认存放在项目 `models/`，不会提交到 Git。`--model-dir` 可指定其他目录（应用启动也需使用同一模型目录配置）。CPU 可运行，无需 CUDA；首次安装需要联网，模型准备完成后可以离线推理。建议可用内存至少 4 GB、空余磁盘至少 2 GB。

安装后，可对自己持有的猫照片运行真实模型检查：

```sh
python scripts/check_models.py --image path/to/cats.jpg
# 如果已知照片中有两只猫，可额外核对检测数量：
python scripts/check_models.py --image path/to/two-cats.jpg --expect-cats 2
```

检查包含真实检测、1024 维单位特征、重复推理一致性、空白图片无猫，以及同图建档后检索。它验证软件流程，**不等于独立测试集的个体识别准确率**；照片里猫较小、模糊或遮挡时，检测数量也可能与目测不同。

## 来源与许可

- [Ultralytics YOLO11 文档](https://docs.ultralytics.com/models/yolo11/)；[YOLO11n 权重](https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt)。Ultralytics 代码及模型遵循其 [AGPL-3.0 / Enterprise 许可说明](https://www.ultralytics.com/license)。本项目可公开学习、运行和修改；其他使用场景请遵守相应许可。
- [Torchvision DenseNet121 文档](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.densenet121.html)；[ImageNet 预训练权重](https://download.pytorch.org/models/densenet121-a639ec97.pth)。Torchvision 代码使用 [BSD-3-Clause](https://github.com/pytorch/vision/blob/main/LICENSE)，预训练权重还应考虑训练数据的适用条件。
- 准备脚本校验 DenseNet 官方文件名中给出的 SHA-256 前缀；YOLO 文件通过官方 HTTPS 地址获取，并把完整 SHA-256 记录在本地 `models/manifest.json`。该记录用于复核下载文件，不代表额外的安全保证。

## 如何继续训练

真实复现原报告性能需要补充有授权的猫个体数据：每只猫多视角照片、猫脸/全身框、个体标签和拍摄时序。应按拍摄批次或时间划分训练与测试集，避免同一连拍跨集合；在猫脸数据上微调检测器，在身份标签上微调 DenseNet 分类或度量学习目标，并用未登记猫验证拒识阈值。ViT 双流、时空注意力和对比学习属于后续拓展，本仓库没有将其冒充为已完成训练。
