# 猫遇 · 融合自媒体社群的智慧流浪猫治理

**猫遇（Maoyu）** 是一套面向高校与城市社区的智慧流浪猫管理与个体检索系统，围绕 **“图片识别 → 人工确认身份 → 目击与轨迹记录 → 社区网格化治理与 TNR → 社群协作与领养”** 构建完整业务闭环，帮助社区志愿者将零散的日常观察沉淀为结构化的猫咪数字档案。

- **代码仓库地址**：<https://github.com/orhanyao/maoyu>

本仓库包含猫遇智慧流浪猫治理系统的 Web 管理工作台、FastAPI 后端服务、SQLite 持久化数据层与双模式猫个体识别检索引擎（默认轻量离线检索模式 + 可选 **YOLO11n + DenseNet121** 深度学习模式）。

## 核心功能

| 模块 | 主要能力 |
| --- | --- |
| **社区总览与网格统计** | 聚合在册猫咪、绝育覆盖率、相遇记录与待审领养统计，并按社区网格汇总在册数、绝育率、待救助数与目击频次 |
| **拍照识猫** | 上传照片后执行目标检测与特征提取，与登记图库计算余弦相似度并返回 Top-3 候选及拒识提示，由人工确认后记录目击 |
| **猫咪图鉴** | 为每只猫建立唯一数字身份档案，管理社区归属、毛色、性别、健康/绝育/领养状态，支持上传多角度参考照并按模式区分展示 |
| **活动地图与轨迹** | 记录目击时间（UTC 规范化）、经纬度、地点与来源（用户/摄像头/设备），离线绘制经纬度分布与时间序轨迹连线 |
| **TNR 与健康治理** | 基于可解释规则计算 TNR 待办优先级并生成异常提醒（紧急救助 / 7 天未目击），登记绝育、疫苗与救助记录同步更新档案 |
| **喵友圈** | 发布日常观察、救助线索与科学养护科普动态；关联猫咪的救助动态会自动触发待救助预警 |
| **领养协作** | 展示待领养猫咪、提交领养申请与志愿者人工审核，审批通过后自动更新猫咪状态并关闭同猫竞争申请 |
| **治理报告导出** | 基于当前数据库实时统计、社区网格数据与 TNR 规则一键导出可下载的 Markdown 治理报告 |

## 技术架构与识别原理

系统采用前后端分离的本地 Web 架构：**原生 HTML/CSS/JS 工作台 + FastAPI REST API + SQLite (WAL 模式) + 双模式识别引擎**。

```text
上传图片 ─▶ [轻量模式] 16×16 空间 RGB + 颜色直方图特征
         └─ [深度模式] YOLO11n 检测猫区域 ─▶ 裁剪 ─▶ DenseNet121 提取 1024 维特征
                                                        │
                                                        ▼
                                       L2 归一化 ─▶ 与同版本登记图库余弦检索
                                                        │
                                                        ▼
                                       Top-3 候选 / 未知拒识 ─▶ 人工核对 ─▶ 入库与网格治理
```

- **轻量离线模式（`lightweight`，默认）**：零大模型依赖，适合低配设备快速部署与业务流程演示。输入为单猫裁剪图，不执行目标检测。
- **深度学习模式（`deep`，可选）**：对应项目第二代“目标检测 + 个体特征检索”技术路线，使用通用预训练 **YOLO11n**（COCO `cat` 类）定位猫目标，裁剪后由 **DenseNet121** 提取 1024 维 L2 归一化特征进行图库检索，并在识别结果中标注检测框与置信度。
- **特征版本隔离**：两种模式的特征向量通过 `feature_version` 严格隔离，切换模式后不会将不同维度的特征混合比对；深度模式在缺少权重时会明确返回 HTTP 503 提示，不隐式降级。
- **算法与演示边界说明**：本仓库开源版本使用公开通用预训练权重（不含私密社区真实照片与内部私有训练集），支持在拥有授权的猫个体数据集上继续微调或向第三代双流 ViT 架构演进。详见 [架构与算法说明](docs/architecture.md) 与 [识别模型说明](docs/model-notes.md)。

## 依赖与环境要求

- **操作系统**：Windows 10/11、macOS 或 Linux，配备现代浏览器。
- **Python 版本**：**Python 3.11 或 3.12**（推荐使用虚拟环境 `.venv`）。
- **硬件要求**：
  - 默认轻量模式：普通 CPU 即可，无需 GPU 或外部 API Key，仅首次 `pip install` 需联网。
  - 可选深度模式：CPU 即可运行（推荐可用内存 ≥ 4 GB、磁盘空余 ≥ 2 GB），首次需安装 `requirements-ml.txt` 并下载公开预训练权重。
- **主要依赖**：
  - 基础运行与测试（`requirements.txt`）：`fastapi==0.115.12`、`uvicorn==0.34.2`、`python-multipart==0.0.20`、`Pillow==11.2.1`、`numpy==2.2.5`、`pytest==8.3.5`、`httpx==0.28.1`。
  - 可选深度推理（`requirements-ml.txt`）：`torch==2.6.0`、`torchvision==0.21.0`、`ultralytics==8.3.248`。

## 目录结构

```text
maoyu/
├─ app/
│  ├─ main.py                   # FastAPI 路由、事务并发控制、看板统计与报告导出
│  ├─ db.py                     # SQLite 数据表结构、连接管理与演示数据初始化
│  ├─ recognition.py            # 图像解码校验、轻量/深度双模式特征提取与余弦检索
│  ├─ schemas.py                # Pydantic 请求参数与时间/坐标校验模型
│  └─ static/                   # Web 前端单页应用（index.html / app.js / style.css / 占位图）
├─ scripts/
│  ├─ prepare_models.py         # 下载并校验 YOLO11n 与 DenseNet121 预训练权重
│  ├─ check_models.py           # 真实 CPU 深度推理冒烟验证脚本
│  └─ check_deep_workflow.py    # 端到端真实模型 HTTP 验收脚本
├─ tests/
│  ├─ test_api.py               # 业务接口、网格统计、状态流转与持久化测试
│  ├─ test_recognition.py       # 图像解码、特征提取、阈值拒识与异常处理测试
│  └─ test_regressions.py       # 同源防护、时间边界与并发事务回归测试
├─ docs/
│  ├─ architecture.md           # 系统架构、数据模型与识别算法说明
│  ├─ requirements.md           # 项目功能规划与实现范围说明
│  ├─ model-notes.md            # 深度学习模式安装、许可与后续训练指南
│  ├─ demo-walkthrough.md       # 完整业务演示与手动验收流程
│  ├─ validation.md             # 自动化与浏览器验收记录
│  └─ deep-validation.md        # CPU 深度推理实测记录
├─ .github/workflows/tests.yml  # GitHub Actions 自动化测试流水线（Python 3.11/3.12）
├─ data/                        # 运行时自动生成：SQLite 数据库与上传照片（已加入 .gitignore）
├─ models/                      # 运行脚本后生成：本地模型权重缓存（已加入 .gitignore）
├─ pyproject.toml               # pytest 配置
├─ requirements.txt             # 基础依赖清单
├─ requirements-ml.txt          # 可选深度学习依赖清单
├─ start.ps1                    # Windows PowerShell 一键启动脚本（轻量模式）
├─ start-deep.cmd               # Windows 一键启动脚本（YOLO11 + DenseNet 深度模式）
├─ LICENSE                      # AGPL-3.0-only 开源许可协议
└─ README.md
```

## 安装与部署说明

### 1. 克隆仓库

```bash
git clone https://github.com/orhanyao/maoyu.git
cd maoyu
```

### 2. 安装基础环境并启动（默认轻量模式）

**Windows PowerShell：**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> 若使用 Python 3.11，将 `-3.12` 改为 `-3.11`；环境安装完毕后，Windows 也可直接运行 `.\start.ps1` 启动服务。

**macOS / Linux：**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

启动后访问：
- Web 工作台：<http://127.0.0.1:8000>
- FastAPI 交互文档：<http://127.0.0.1:8000/docs>

### 3. 启用 YOLO11 + DenseNet121 深度学习模式（可选）

在已安装基础依赖的虚拟环境中安装深度学习依赖并下载权重：

```powershell
# 安装 CPU 版 PyTorch 与 Ultralytics（也可按需安装 CUDA 版）
.\.venv\Scripts\python.exe -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt

# 下载官方预训练权重至 models/
.\.venv\Scripts\python.exe scripts/prepare_models.py

# 启用深度模式启动服务（Windows PowerShell）
$env:MAOYU_MODEL_MODE = "deep"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> Windows 环境也可直接双击 `start-deep.cmd` 启动深度模式；macOS / Linux 使用 `MAOYU_MODEL_MODE=deep python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`。

### 4. 环境变量与部署建议

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MAOYU_MODEL_MODE` | `lightweight` | 识别模式：`lightweight`（轻量离线）或 `deep`（YOLO11n + DenseNet121） |
| `MAOYU_DATA_DIR` | `data/` | SQLite 数据库与用户上传图片目录 |
| `MAOYU_SEED_DEMO` | `1` | 设为 `0` 时，新建空白数据库不写入初始演示数据 |
| `MAOYU_MODEL_DIR` | `models/` | 深度模型权重目录 |

服务默认绑定本地回环地址 `127.0.0.1:8000`，数据本地持久化，重启不丢失。如需面向多人公网部署，建议配合反向代理（HTTPS）、身份认证与权限控制、位置脱敏及定期数据库备份。

## 基本使用示例

首次启动时，系统会自动初始化 4 只示例猫咪档案、12 条目击点与 2 条社区动态以便快速体验（档案初始配图为矢量占位插画，不参与识别比对）。完整演示流程如下：

1. **建立档案与登记参考照**：进入「猫咪图鉴」，点击已有档案的「查看档案」或「新建档案」，在详情弹窗中上传 1 张或多张同一只猫的清晰照片并点击「上传并登记」。
2. **拍照识猫与人工核对**：切换到「拍照识猫」，上传待识别照片并点击「开始识别」，查看检测框与候选猫咪相似度列表（深度模式可同时检出多只猫）。
3. **保存目击并查看轨迹**：点击「核对身份并记录相遇」，确认身份并填写时间、地点与经纬度保存；随后在「活动地图」中查看单猫或全社区的经纬度分布与时间轨迹连线。
4. **TNR 照护与网格统计**：在「TNR 治理」中查看基于可解释规则排序的待绝育清单，登记「已完成绝育 / 疫苗接种 / 救助跟进」，返回「社区总览」查看各社区网格绝育覆盖率的实时变化。
5. **喵友圈与领养协作**：在「喵友圈」发布观察、科普或救助动态（关联猫咪的救助动态会自动标记该猫待救助）；在「领养协作」中提交领养申请并执行人工审核。
6. **导出治理报告**：点击右上角「导出治理报告」，下载包含当前全局概览、社区网格统计、TNR 建议队列与待核查提醒的 Markdown 报告。

更多操作与核验步骤见 [演示与验收指南](docs/demo-walkthrough.md)。

## 测试与验证

在项目根目录的虚拟环境中执行自动化测试：

```bash
python -m pytest -q
```

- **单元测试与回归测试**：共 **43 项自动化测试**（涵盖猫咪 CRUD、识别入库与拒识、时间与坐标校验、社区网格统计与报告导出、TNR/救助/领养状态机、并发事务防冲突、特征版本隔离、跨站同源拦截与重启持久化）。
- **深度模型真实推理检查**（安装深度依赖和权重后）：

```bash
python scripts/check_models.py --image path/to/two-cats.jpg --expect-cats 2
python scripts/check_deep_workflow.py --image path/to/single-cat.jpg --multi-image path/to/two-cats.jpg
```

详细实测记录见 [验收记录](docs/validation.md) 与 [深度模型实测](docs/deep-validation.md)。

## 开源许可

本项目代码基于 **AGPL-3.0-only** 协议发布，详见 [LICENSE](LICENSE)。可选深度模式依赖 Ultralytics YOLO11 与 Torchvision DenseNet121，第三方代码及模型权重分别遵循上游开源协议；权重文件不随代码仓库分发，由 `scripts/prepare_models.py` 按需从官方源下载。
