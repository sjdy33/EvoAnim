# EvoAnim

EvoAnim 把本地语言模型生成的结构化场景转为 2D 骨骼动画，再用几何指标和视觉模型评价成片。发现多次出现、且能归因到场景规划的问题时，系统会生成候选动画提示词，并用配对实验决定是否采纳。

目前的固定任务是一只鹈鹕骑自行车从画面左侧移到右侧。视频为 1280 × 720、24 帧/秒、8 秒。下图为仓库可直接查看的 SVG 资产预览。

![鹈鹕骑自行车的 SVG 资产预览](assets/previews/assembly_preview.svg)

## 工作流程

```mermaid
flowchart LR
    task["固定任务与当前动画提示词"] --> qwen["Qwen 生成 Scene DSL"]
    qwen --> validate["校验场景与部件引用"]
    validate -->|发现问题| qwen
    validate -->|通过| render["Remotion 渲染 / FFmpeg 编码"]
    render --> objective["逐帧几何检查"]
    render --> visual["视觉模型评价"]
    objective --> analyze["汇总重复缺陷"]
    visual --> analyze
    analyze -->|证据充足| compare["候选提示词与同种子 A/B 对照"]
    analyze -->|证据不足| keep["保留当前版本"]
    compare -->|达到晋升条件| promote["晋升候选版本"]
    compare -->|未达晋升条件| keep
```

Python 后端使用 LangGraph、SQLite、Pydantic 和 HTTPX。TypeScript 渲染器使用 React、Remotion 与 SVG，实现骨骼姿态、逐帧渲染和视频编码。Scene DSL 用 JSON 描述实体、部件、动作和约束。

## Windows 安装

安装 Python 3.11、Node.js 24 LTS（含 npm）和 Git。以下命令在仓库根目录执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e './backend[dev]'
npm.cmd --prefix renderer ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Python 依赖包含可用于 H.264 编码与抽帧的 FFmpeg。Remotion 可以下载渲染所需的浏览器。若使用本机 Chrome，可将其可执行文件的完整路径填入 `.env` 的 `BROWSER_EXECUTABLE`。

## 快速运行离线演示

```powershell
.\.venv\Scripts\python.exe -m evoanim.cli demo --id pelican-demo
```

此命令用模拟生成器和模拟评价器执行完整流程，视频由 Remotion 实际渲染。结果保存在 `runs/pelican-demo/`。每个样本目录包含 `video.mp4`、`scene.json`、`contact_sheet.png`、`telemetry.json`、`objective_report.json`、`evaluation.json` 和动画提示词快照。模拟评分标记为 `source: mock`。新实验可省略 `--id`，由程序分配唯一编号。

也可以直接渲染内置场景，或在 Remotion Studio 中预览。

```powershell
npm.cmd --prefix renderer run render -- --run-id fixed-scene
npm.cmd --prefix renderer run studio
```

渲染命令支持用 `--scene` 和 `--output` 指定场景 JSON 与 MP4 路径。直接运行 Node.js 命令时，自定义的 `BROWSER_EXECUTABLE` 或 `FFMPEG_PATH` 需设为当前 PowerShell 会话的环境变量。

## 配置真实模型

### 本地 Qwen

将官方 `Qwen3-4B-Q4_K_M.gguf` 下载到 `models/`，并准备 llama.cpp 的 Windows 构建。项目内置启动脚本默认读取 `.tooling/llama-b12758-vulkan/llama-server.exe`，在 `127.0.0.1:8080` 提供服务。日志位于 `runs/llama-server/`。可用 `-ServerPath`、`-ModelPath` 及 `-Device` 指定其他路径或设备。 [Qwen 官方权重](https://huggingface.co/Qwen/Qwen3-4B-GGUF) · [llama.cpp b12758](https://github.com/ggml-org/llama.cpp/releases/tag/b12758)

```powershell
.\scripts\start_llama.ps1
Invoke-RestMethod 'http://127.0.0.1:8080/health'
.\.venv\Scripts\python.exe -m evoanim.cli demo --generator qwen --evaluator mock
```

若已在其他端口运行 OpenAI 兼容接口，在 `.env` 设置 `QWEN_API_URL`（完整的 Chat Completions 地址）和 `QWEN_MODEL`。上下文长度、输出上限、采样温度和超时配置见 `configs/model.yaml`。

### 智谱视觉评价

在本机 `.env` 填写以下配置，并将 `VLM_API_KEY` 设为自己的智谱**标准 API Key**。使用 `configs/model.yaml` 默认的 `evaluator.input_mode: images`，评价时会向配置的接口发送视频拼图、带时间戳的抽帧和客观报告。 `glm-5.3-flash` 已通过真实联调。 [智谱视觉模型文档](https://docs.bigmodel.cn/cn/guide/models/vlm/glm-5.3-flash)

```dotenv
VLM_PROVIDER=zhipu
VLM_API_URL=https://open.bigmodel.cn/api/paas/v4/chat/completions
VLM_MODEL=glm-5.3-flash
VLM_API_KEY=
```

```powershell
.\.venv\Scripts\python.exe -m evoanim.cli demo --generator qwen --evaluator vlm
```

其他 OpenAI 兼容视觉接口可设置 `VLM_PROVIDER=openai`，再填写接口地址和模型名称。支持内联 MP4 数据地址的服务也可使用 `evaluator.input_mode: video`。

## 运行提示词进化实验

```powershell
# 使用真实 Qwen 与云端视觉模型跑一轮
.\.venv\Scripts\python.exe -m evoanim.cli evolve --generator qwen --evaluator vlm --id live-pelican

# 在没有模型服务的环境中验证候选晋升流程
.\.venv\Scripts\python.exe -m evoanim.cli evolve --mock-ab --id pelican-ab

# 恢复中断的真实实验，并查看该轨道的提示词历史
.\.venv\Scripts\python.exe -m evoanim.cli evolve --resume live-pelican
.\.venv\Scripts\python.exe -m evoanim.cli prompts --track qwen-vlm
```

默认先生成 10 个基线样本。同类问题在至少 3 个种子中复现，且能从 Scene DSL 找到对应的规划原因时，系统才创建候选动画提示词。候选使用 4 个配对种子复测，默认要求至少赢 3 对、总分平均提升至少 2 分、目标指标达到最低改善幅度，且硬性约束无回退。证据不足时，结果为 `NO_CHANGE`。未达到晋升条件的候选会保留版本与记录，供事后复查。实验设置见 `configs/evolution.yaml`，记录格式见 [工作流与实验记录](docs/workflow.md)。

第一轮真实实验完成了 10 个基线样本，客观检查和 GLM 评价均通过，GLM 平均分为 89.54，结果为 `NO_CHANGE`，保留 `v000`。10 个种子只产生了两种不同成片，同一成片评分最多相差 3.95 分。本轮结果用于描述固定任务的基线表现。

## 开发与验证

```powershell
.\.venv\Scripts\python.exe scripts/build_assets.py --check
.\.venv\Scripts\python.exe -m pytest backend
.\.venv\Scripts\python.exe -m mypy backend/evoanim
npm.cmd --prefix renderer run typecheck
npm.cmd --prefix renderer test
npm.cmd --prefix renderer run build
npm.cmd --prefix renderer run test:render
```

最后一项会实际渲染两段 MP4，比较视频文件、192 帧的像素哈希、抽帧拼图与逐帧数据。GitHub Actions 运行其余检查。

- **SVG 资产修改**。编辑源 SVG 或骨骼清单后，运行 `python scripts/build_assets.py` 重新生成渲染资源和预览。
- **模型输出无法通过校验**。查看该样本的 `generation-*.json` 和 `failure-*.json`。工作流会将校验错误交给生成器修复，次数由实验配置限制。
- **视觉评价请求失败**。查看 `failure-evaluation-*.json` 中的 HTTP 状态码和服务商错误码。使用智谱时可查阅官方错误码说明。 [智谱错误码](https://docs.bigmodel.cn/cn/faq/api-code)
- **FFmpeg 缺少 H.264 编码能力**。使用带 `libx264` 的 FFmpeg，或清除 `FFMPEG_PATH` 以使用 Python 环境自带的版本。

## 目录与许可

| 路径 | 内容 |
| --- | --- |
| `backend/` | 生成、场景校验、评价、实验编排和提示词存储 |
| `renderer/` | 骨骼变换、逐帧渲染、视频编码与测试 |
| `assets/` | 原创 SVG、骨骼清单和预览 |
| `schemas/` | 场景、评价和提示词补丁的 JSON Schema |
| `prompts/`、`tasks/`、`configs/` | 初始提示词、任务、示例场景与运行配置 |
| `docs/` | [场景 DSL](docs/dsl.md)、[SVG 骨骼与资产](docs/rig.md)、[实验工作流](docs/workflow.md) |

API 密钥仅放在本机 `.env`。模型权重、运行视频、数据库和生成的报告均为本地文件。

EvoAnim 源码和原创艺术资产采用 [MIT 许可证](LICENSE)。
