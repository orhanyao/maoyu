# 深度识别流程实测记录

验证日期：2026-12-02。环境：Windows x64、Python 3.12、CPU 推理，PyTorch 2.6.0+cpu、Torchvision 0.21.0+cpu、Ultralytics 8.3.248；计算线程上限为 4。基础及深度学习依赖安装后，`python -m pip check` 返回 `No broken requirements found.`。

## 验证输入和命令

使用公开的 [Hugging Face 文档双猫示例图](https://huggingface.co/datasets/huggingface/documentation-images/resolve/main/coco_sample.png) 作为功能测试输入。图像仅保存在本地测试目录，没有把第三方原图加入本仓库。验证者也可以用自己有权使用的双猫照片重跑；不同照片的结果和耗时会变化。

```sh
python scripts/prepare_models.py
python scripts/check_models.py --image /path/to/coco-two-cats.png --expect-cats 2
python -m pytest tests/test_recognition.py -q
python -m pip check
```

## 实际结果

| 验证项 | 观察结果 |
| --- | --- |
| 真实 YOLO11n 推理 | 检测到 2 只猫 |
| 检测框 1 | `[10, 57, 317, 472]`，检测分数 `0.927899` |
| 检测框 2 | `[338, 25, 638, 372]`，检测分数 `0.917982` |
| DenseNet121 | 每只猫输出 1024 维、有限值、L2 归一化特征 |
| 重复推理 | 检测框一致，特征在 `1e-5` 容差内一致 |
| 640×480 白色空图 | 0 只猫 |
| 同图建档后检索 | 两只猫均匹配到各自档案，相似度 `1.0`；与另一只猫的相似度为 `0.787057` |
| 首次调用 | 3.550 秒，包含库导入和模型加载 |
| 第二次调用 | 0.172 秒，同一进程、同一图片 |
| 单猫裁剪图 | 第一个检测框裁剪出 307×415 图像，再推理检测到 1 只猫 |
| 识别模块自动测试 | 7 项通过 |
| 依赖兼容性检查 | 通过 |

识别模块的 7 项自动测试覆盖非法/不支持的图像、最小尺寸、离线模式标识与单位特征、空档案库/低分/歧义拒识、同猫多参考图合并、模型缺失错误，以及非法向量和模式。

## 真实模型 HTTP 接口整合验收

另使用 FastAPI `TestClient` 对实际 HTTP 路由执行完整流程；使用同一套真实 YOLO11n 与 DenseNet121 权重，未替换或模拟模型。脚本在临时目录建立独立空数据库，连模块导入阶段的数据库也隔离；结束后临时数据已删除，不改动默认 `data/` 演示库。

```sh
python scripts/check_deep_workflow.py --image /path/to/single-cat.png --multi-image /path/to/two-cats.png
```

本次单猫输入来自上述双猫图片的第一个检测框。9 项接口步骤全部通过：

| 步骤 | HTTP 结果与检查 |
| --- | --- |
| 创建猫档案 | `POST /api/cats` → 201 |
| 上传单猫参考照片 | `POST /api/cats/{id}/photos` → 201，特征版本为 `yolo11n-densenet121-imagenet-v1` |
| 同图检索 | `POST /api/recognize` → 200，匹配刚创建的猫，相似度 `1.0` |
| 人工确认后提交目击 | 识别完成时目击数仍为 0；`POST /api/sightings` → 201，持久化为 1 条 |
| 双猫识别 | `POST /api/recognize` → 200，返回 2 个真实检测结果 |
| 双猫照片建库 | `POST /api/cats/{id}/photos` → 422 |
| 白色空图识别 | `POST /api/recognize` → 200，`results=[]` |
| 损坏文件识别 | `POST /api/recognize` → 422 |
| 损坏文件建库 | `POST /api/cats/{id}/photos` → 422 |

结束时再次读取猫档案，确认只有 1 张合法参考照片和 1 条人工确认目击；拒绝的上传没有增加档案照片。该检查覆盖应用路由、上传解码、真实推理、档案检索和 SQLite 保存，仍属于功能验收，不是跨照片识别准确率测试。

## 结果的含义

以上验证说明仓库中的检测、特征提取和检索代码确实能调用公开模型完成一次完整流程。**同图建档与同图查询不构成独立准确率评估**，少量照片上的耗时也不是稳定性能保证。这里没有据此宣称原项目的 95% 准确率、任意角度识别能力、真实社区效果或大规模吞吐能力。要评价个体识别质量，仍需有授权的多猫、多时段、多视角独立测试集。
