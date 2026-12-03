# 深度识别流程实测记录

验证日期：2026-12-03。测试环境：Windows x64、Python 3.12.16、CPU 推理（PyTorch 2.6.0+cpu、Torchvision 0.21.0+cpu、Ultralytics 8.3.248，计算线程上限 4）。安装基础与深度依赖后，`python -m pip check` 返回 `No broken requirements found.`。

## 验证输入与命令

采用公开的 [Hugging Face 文档双猫示例图](https://huggingface.co/datasets/huggingface/documentation-images/resolve/main/coco_sample.png) 进行离线功能实测（第三方测试图不纳入本代码仓库，用户亦可使用自有双猫与单猫图片复跑）。

```bash
python scripts/prepare_models.py
python scripts/check_models.py --image path/to/coco-two-cats.png --expect-cats 2
python scripts/check_deep_workflow.py --image path/to/single-cat.png --multi-image path/to/coco-two-cats.png
python -m pytest tests/test_recognition.py -q
python -m pip check
```

## 模型推理实测结果

| 验证项 | 实测结果 |
| --- | --- |
| YOLO11n 目标检测 | 成功检出 2 只猫目标（COCO `cat` 类） |
| 检测框 1 | `[10, 57, 317, 472]`，检测置信度 `0.927899` |
| 检测框 2 | `[338, 25, 638, 372]`，检测置信度 `0.917982` |
| DenseNet121 特征提取 | 每只猫输出 1024 维有限值 L2 单位向量 |
| 重复推理一致性 | 检测框完全一致，特征在 `1e-5` 容差内一致 |
| 640×480 白色空白图 | 0 检出（无误报） |
| 同图图库检索 | 两只猫均准确匹配自身（相似度 `1.0`），与另一只猫相似度 `0.787057`（低于默认阈值 `0.83`） |
| 首次冷启动耗时 | 约 `3.55–3.95` 秒（含框架导入与模型权重加载） |
| 二次热推理耗时 | 约 `0.155–0.172` 秒（同进程 CPU 推理） |
| 识别模块单元测试 | 7 项全部通过 |

## 真实模型 HTTP 全链路整合验收

通过 `scripts/check_deep_workflow.py` 使用 FastAPI `TestClient` 驱动真实 YOLO11n + DenseNet121 权重执行 9 项端到端接口检查（独立临时数据库，结束后自动清理）：

| 步骤 | HTTP 接口与验收结果 |
| --- | --- |
| 创建猫咪档案 | `POST /api/cats` → 201 |
| 登记单猫参考照片 | `POST /api/cats/{id}/photos` → 201，特征版本 `yolo11n-densenet121-imagenet-v1` |
| 单猫图片检索 | `POST /api/recognize` → 200，命中目标猫，相似度 `1.0` |
| 人工确认后保存目击 | 识别时不自动写入目击；人工提交 `POST /api/sightings` → 201，持久化 1 条 |
| 双猫照片多目标识别 | `POST /api/recognize` → 200，返回 2 个 `yolo11n-coco-cat` 检测结果 |
| 双猫照片建库拦截 | `POST /api/cats/{id}/photos` → 422（强制单猫建库） |
| 白色空图识别 | `POST /api/recognize` → 200，`results=[]` |
| 损坏文件识别拦截 | `POST /api/recognize` → 422 |
| 损坏文件建库拦截 | `POST /api/cats/{id}/photos` → 422 |

## 实测边界说明

以上实测证实了开源版中 YOLO11n 检测、DenseNet121 特征提取与身份图库检索管线在纯 CPU 环境下完整可用且性能稳定。同图回查与两猫样本检验属于工程功能验收，不替代在独立跨时间、跨角度猫个体测试集上的正式泛化准确率评测。
