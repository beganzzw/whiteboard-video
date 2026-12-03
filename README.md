# whiteboard-video · 手绘白板科普视频

面向 AI 初学者的个人视频制作 skill。策划、改稿和交付时，用三个问题检查观众能否跟上讲解。

1. 开头能看出本期讲什么吗？《AI知识大赏》单看导出的前五秒。
2. 哪条新证据改变了下一步判断？检查画面、旁白和字幕的揭晓顺序。
3. 封面缩到信息流大小，首先读到的是什么知识点？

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

## 来源与许可

本仓库基于 [trustfuture/simon-skills 的 whiteboard-video](https://github.com/trustfuture/simon-skills/tree/cc2b45da836db0fa78b77357f96faafcaad19c16/skills/whiteboard-video)，加入个人制作规则、案例和独立运行所需的公共工序。代码与文档沿用 [MIT 许可证](LICENSE)。小赖字体适用独立的 [SIL Open Font License](assets/fonts/OFL.txt)。
