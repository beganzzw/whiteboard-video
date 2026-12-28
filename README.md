# whiteboard-video · 手绘白板科普视频

面向 AI 初学者的个人视频制作 skill。策划、改稿和交付时，用三个问题检查观众能否跟上讲解。

1. 开头能看出本期讲什么吗？《AI知识大赏》单看导出的前五秒。
2. 哪条新证据改变了下一步判断？检查画面、旁白和字幕的揭晓顺序。
3. 封面缩到信息流大小，首先读到的是什么知识点？

《AI知识大赏》推荐前按[系列定位与立项五问](references/series-fit.md)检查 AI 机制与新增收获。换案例时重查证据能否回答开场问题，交付前按实际版本做[内容复核](references/delivery-qa.md#系列内容复核)。`wb qa` 只处理技术检查和待审提示。

[技能入口](SKILL.md) · [系列默认](references/personal-style.md) · [单片方案简表](references/episode-brief-template.md) · [上游白板渲染样片](assets/sample-preview.mp4)

## 安装

在支持 `skills` 安装器的环境运行：

```sh
npx skills add beganzzw/whiteboard-video --skill whiteboard-video
```

也可以将本仓库克隆到宿主的个人 skills 目录下。仓库根目录即技能入口。完成安装后，例如可以说：“用 whiteboard-video 检查这一期的前五秒，指出哪些画面或字幕提前透露了结果。”

## 本地制作

使用附带的白板 CLI 时，准备 Bash、Node.js 22+、FFmpeg 和 ffprobe。在仓库根目录运行：

```sh
npm ci
bash bin/wb new "示例选题"
bash bin/wb scenes "示例选题"
bash bin/wb stills "示例选题"
```

`npm ci` 会安装 Playwright Chromium。编辑生成的 `scenes.js` 后可重新导出。`config.json` 的 `dirs.projects` 与 `dirs.build` 决定作品和生成物位置。`wb build` 包含配音、渲染和混音；使用 MiMo 配音需配置 `MIMO_API_KEY` 并安装 Python 的 `faster-whisper`，参见 [.env.example](.env.example) 和[工具链](references/toolchain.md)。主持人参考音和系列配乐由作品项目提供。Fish Audio 的用法见历史案例，标准 CLI 的配音入口使用 MiMo。

## 制作过程中的自动清理

标准工程运行 `bash bin/wb build "示例选题"`，成功后自动清理本工程有生成记录且内容未变的静帧、拼接清单及过期分段。需要保留本次中间文件时加 `--keep`。在用分段、`master.mp4`、成片和未登记的旧文件保留。

《AI知识大赏》的独立 Canvas 工程有自己的渲染器和封装脚本。使用 `wb preview` 试镜，核对通过后保留拼图和时间表。首次交付的 `wb desk` 在本机工作台回读、正式终检和独立复查都通过后，自动归档可恢复的试装副本。`wb archive` 默认只读，支持按批次还原。适用范围、命令及保护条件见[试镜与交付收尾](references/toolchain.md#canvas-试镜与交付收尾)。

## 验收实际发布文件

QA 另需可用的 Python 3.11+ 和 Pillow（`python -m pip install Pillow`）。准备实际发布的 `final.mp4`、与它配套的 `timing.json`，按[交付验收](references/delivery-qa.md#对实际发布文件运行-qa)复制配置示例，保存为发布包旁的 `qa-config.json`。从仓库根目录运行：

```sh
bash bin/wb qa "/path/to/发布包/qa-config.json"
# 等价入口；当前环境也可使用 python3
python lib/quality-check.py --config "/path/to/发布包/qa-config.json"
```

从其他目录调用时，使用 `bash "/path/to/whiteboard-video/bin/wb" qa "./qa-config.json"`。CLI 以调用者当前目录解析配置路径；配置内的 `video/timing/output` 相对配置目录解析。`profile` 指定归一化的品牌区、讲师区和字幕安全线，以及纸底 RGB；横竖版分别配置。默认输出配置目录下的 `qa/report.json` 和 `qa/evidence/`。

`wb build` 负责制作，完成后须确认实际发布文件并显式运行 QA。报告保留 `pass/fail/needs_review/skipped`：机器失败退出 `1`，缺输入或配置错误退出 `2`；机器通过且人工待审退出 `0`，仍需完成总验收。[逐项质量清单](references/delivery-qa.md#逐项质量清单)逐项说明风格、字幕、图形词点、可读性、遮挡及片尾如何取证。

## 运行离线测试

准备 Python 3.11+、Pillow、Node.js 22+、FFmpeg 和 ffprobe，在仓库根目录运行以下命令。

```sh
python -B -X utf8 -m unittest discover -s tests -v
```

测试在临时工程生成样本，覆盖 QA、画内字定位、试镜拼图、构建清理、试装归档与恢复。测试工作台使用模拟数据，无需个人素材或线上账号。单测 QA 时加 `-p test_quality_check.py`。跳过项另核。

## 来源与许可

本仓库基于 [trustfuture/simon-skills 的 whiteboard-video](https://github.com/trustfuture/simon-skills/tree/cc2b45da836db0fa78b77357f96faafcaad19c16/skills/whiteboard-video)，加入个人制作规则、案例和独立运行所需的公共工序。代码与文档沿用 [MIT 许可证](LICENSE)。小赖字体适用独立的 [SIL Open Font License](assets/fonts/OFL.txt)。
