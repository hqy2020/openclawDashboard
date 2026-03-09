# OpenClaw Dashboard

一个基于 [OpenClaw Newspaper](https://github.com/Vimalinx-zero/OpenClaw-Newspaper) 改出来的本地个人报纸流。

这个版本保留了原项目最重要的卖点: 用“看报纸”的方式扫信息、进项目、连续读每一期 HTML 版次。同时补了三条你自己的工作流能力:

- 持续优化事项 tracking
- 唯一优先事项提醒，让 OpenClaw 优先去做
- `qy-newspaper` 生成 HTML 一键导入，并直接出现在前端阅读流里

## 现在能做什么

- 把长输出发布成项目版次，保留项目门户和项目长页阅读体验
- 用 `tracking.json` 管理你要持续优化的事项，而不是把它们混进普通版次描述里
- 手动置顶一个 `todayPriority`，门户页会高亮，OpenClaw 也能直接读机器可读接口
- 把 `qy-newspaper` 生成的 HTML 作为正常 edition 导入，不另起一套页面
- 在项目页中看到关联 tracking 的进展、状态、下一步
- 在 macOS 上直接本地跑，也可以装成 `launchd` 常驻服务

## 页面结构

- `/site/index.html`
  入口门户。包含今日优先事项、持续优化看板、项目值班台、最近动态。
- `/projects/<slug>/index.html`
  项目长页。左侧是项目摘要和关联 tracking，右侧是版次目录，中间连续读每一期。
- `/projects/<slug>/<edition>.html`
  单独版面。适合直接打开某一期，或者给 OpenClaw / 其他流程引用。

## 核心新增

### 1. Tracking 真源

新增文件:

- `data/source/tracking.json`

结构:

```json
{
  "items": [
    {
      "id": "tracking-local-newspaper-flow",
      "title": "本地个人报纸流整合",
      "summary": "把 tracking、priority 和 qy-newspaper 导入链路接进 OpenClaw Newspaper。",
      "status": "active",
      "progress": 55,
      "projectSlug": "OpenClaw-Newspaper-UI",
      "nextAction": "继续补渲染和联动。",
      "progressNote": "当前已经有基线仓库和导入链路。",
      "tags": ["tracking", "priority", "qy"],
      "updatedAt": "2026-03-09T13:52:07+08:00",
      "linkedEditionIds": ["edition_openclaw_newspaper_ui_20260309_009"],
      "source": {
        "channel": "local-bootstrap",
        "sessionId": "codex-implementation"
      }
    }
  ],
  "todayPriority": {
    "trackingId": "tracking-local-newspaper-flow",
    "reminderText": "先把本地个人报纸流整合收口，再继续扩展其它项目版次。",
    "pinnedAt": "2026-03-09T13:52:07+08:00",
    "projectSlug": "OpenClaw-Newspaper-UI"
  }
}
```

状态固定为:

- `planned`
- `active`
- `blocked`
- `done`

### 2. 唯一优先事项

门户页顶部增加了 `Today Priority` 横幅。

同时会生成机器可读产物:

- `site/data/priority.json`

OpenClaw 不需要解析 HTML，直接读取下面任一接口即可:

- `python scripts/tracking_interface.py --action get_priority_context --format json`
- `site/data/priority.json`

### 3. qy-newspaper 导入

新增导入脚本:

- `scripts/import_qy_newspaper.py`

它会读取:

- 一份 HTML
- 一份 sidecar metadata JSON

然后把它归一化成当前系统的 `PublishRequest`，最终仍走 `publish_to_newspaper.py`，所以它不是旁路系统，而是正式版次导入。

导入后:

- 门户页会标出 `QY 导入`
- 如果最新一期来自 qy，项目卡片和 hero 区会出现“查看最新 QY 版”
- 项目长页依旧通过 `iframe` 连续阅读

## 目录说明

- `data/source/projects.json`: 项目真源
- `data/source/editions.json`: 版次真源
- `data/source/tracking.json`: 持续优化事项与唯一优先项真源
- `data/requests/`: 发布请求
- `data/receipts/`: 发布与管理回执
- `site/`: 门户与编译产物
- `site/data/portal-index.json`: 门户机器可读索引
- `site/data/priority.json`: 当前唯一优先项机器可读输出
- `projects/<slug>/`: 每个项目的聚合页与版次 HTML
- `scripts/`: 所有 CLI 入口
- `templates/`: 门户页与项目页模板
- `examples/`: 示例输入

## 关键脚本

- `scripts/render_newspaper.py`
  从 `projects.json`、`editions.json`、`tracking.json` 重渲染门户和项目页。
- `scripts/publish_to_newspaper.py`
  发布一篇正式版次。
- `scripts/project_interface.py`
  创建项目 / 更新项目元信息。
- `scripts/tracking_interface.py`
  创建事项 / 更新事项 / 置顶优先项 / 获取优先上下文。
- `scripts/import_qy_newspaper.py`
  导入 qy HTML 为正式版次。
- `scripts/run_local.sh`
  本地起站。
- `scripts/install_launch_agent.sh`
  macOS 上安装 `launchd` 常驻服务。

## 快速开始

### 1. 启动本地站点

```bash
./scripts/run_local.sh
```

默认地址:

- [http://127.0.0.1:39117/site/index.html](http://127.0.0.1:39117/site/index.html)

### 2. 重渲染门户与项目页

```bash
python scripts/render_newspaper.py
```

### 3. 创建一条 tracking

```bash
python scripts/tracking_interface.py \
  --action create_item \
  --request examples/tracking-create-openclaw-local-flow.json
```

### 4. 置顶唯一优先项

```bash
python scripts/tracking_interface.py \
  --action pin_priority \
  --request examples/tracking-pin-openclaw-local-flow.json
```

### 5. 给 OpenClaw 读取优先事项

```bash
python scripts/tracking_interface.py \
  --action get_priority_context \
  --format json
```

如果你想看文本版:

```bash
python scripts/tracking_interface.py \
  --action get_priority_context \
  --format text
```

### 6. 导入 qy-newspaper HTML

```bash
python scripts/import_qy_newspaper.py \
  --html examples/qy-newspaper-sample.html \
  --meta examples/qy-newspaper-import-meta.json
```

## qy-newspaper metadata 格式

必填:

- `projectSlug`
- `title`
- `summary`

可选:

- `density`
- `tags`
- `publishedAt`
- `trackingIds`
- `sourceSessionId`

示例:

```json
{
  "projectSlug": "OpenClaw-Newspaper-UI",
  "title": "QY 报纸联动样刊",
  "summary": "把 qy-newspaper 产出的 HTML 样刊作为正常版次导入 OpenClaw Newspaper。",
  "density": "frontpage",
  "tags": ["qy", "integration"],
  "trackingIds": ["tracking-local-newspaper-flow"],
  "sourceSessionId": "qy-newspaper-demo"
}
```

## OpenClaw 联动方式

v1 约定很简单:

- 全局只维护一个手动置顶的优先项
- OpenClaw 读取 JSON，不解析页面
- 门户页负责给人看，`priority.json` 和 `get_priority_context` 负责给流程读

推荐读取顺序:

1. `site/data/priority.json`
2. 如果需要 CLI 拉取，就用 `tracking_interface.py --action get_priority_context --format json`

## 安全与导入约束

- `qy-newspaper` 导入时会移除 `<script>` 标签
- 项目页里的 `iframe` 使用 `sandbox="allow-same-origin"`，允许读版面内容，但不执行页面脚本
- 导入时如果 `projectSlug` 不存在、`trackingIds` 不存在、必填字段缺失，CLI 会直接失败

## 常见命令

```bash
# 从旧 portal-index 回填真源
python scripts/seed_source_data.py

# 发布一篇普通报纸
python scripts/publish_to_newspaper.py --request data/requests/example-publish-request.json

# 新建项目
python scripts/project_interface.py --action create_project --request examples/create-project-test-2026-03-08.json

# 更新项目元信息
python scripts/project_interface.py --action update_project_meta --request examples/update-project-meta-test-2026-03-08.json

# 读取优先事项
python scripts/tracking_interface.py --action get_priority_context --format json

# 本地起站
./scripts/run_local.sh

# 安装 macOS launchd 常驻服务
./scripts/install_launch_agent.sh
```

## 当前仓库里已经包含的演示数据

仓库当前自带一个完整示例:

- 一条 tracking: `tracking-local-newspaper-flow`
- 一个 today priority
- 一份导入后的 qy 样刊:
  `projects/OpenClaw-Newspaper-UI/qy-报纸联动样刊.html`

你启动本地站点后，可以直接打开门户和 `OpenClaw-Newspaper-UI` 项目页查看完整效果。

## 验证过的内容

已经验证:

- Python 脚本可编译
- `create_item`
- `pin_priority`
- `get_priority_context`
- `import_qy_newspaper`
- 门户页可显示 today priority 和 tracking board
- 项目页可显示关联 tracking 和 QY 版次标识
- 错误输入会返回清晰错误，例如未知 `trackingId` 或未知 `projectSlug`

## 来源

这个仓库基于:

- [Vimalinx-zero/OpenClaw-Newspaper](https://github.com/Vimalinx-zero/OpenClaw-Newspaper)

但这里已经不是原始镜像，而是面向你自己的本地个人报纸流、OpenClaw 优先事项提醒和 `qy-newspaper` 联动的改造版本。
