# Scene DSL v1

`schemas/scene.schema.json` 定义可接受的 JSON。Python 使用 JSON Schema、Pydantic 与引用检查，TypeScript 使用 Ajv 与相同的引用约束。参考样例在 `tasks/pelican_bicycle.scene.json`。

| 字段 | 语义 |
| --- | --- |
| `canvas` | 偶数像素尺寸、帧率、总帧数和背景。 |
| `entities` | 内置资产 ID、根变换和绘制层级。 |
| `motions` | 目标是实体或部件。使用闭区间 `start`、`end`，帧号从零开始。 |
| `constraints` | `attach` 或 `pin` 将实体锚点放到活动锚点或固定位置。腿部可用 `two_bone_ik` 或 `pedal_ik`。 |
| `camera` | 以画布中心为基准的静态平移和缩放。 |

位置使用像素，旋转使用顺时针角度。根缩放和部件缩放都是正数。动作开始前保留现有姿态，结束后保持末帧姿态。声明顺序决定同一目标和通道上的写入优先级。`oscillate` 对当前通道叠加，附着实体的根位移振荡叠加在锚点定位之后。`follow_path` 依照线段长度采样。普通关键帧使用场景帧号，周期姿态使用从零起算的周期帧号，首尾姿态相同。车轮按自行车根位置的横向位移滚动，半径使用资产像素。曲柄角度驱动两踏板，踏板保持基准水平。约束阶段先按依赖定位，再解算腿部，锚点和矩阵与绘制共用同一坐标系统。

`schemas/evaluation.schema.json` 是视觉评价响应格式。`schemas/patch.schema.json` 定义可审计的加法 Patch。评价中的时间范围单位是秒。
