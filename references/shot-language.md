# 白板分镜选镜参考

写分镜时先说清楚观众要看见什么变化，再按需要选动作。在单期分镜里写出起始画面、触发动作和落点；具体时长跟随这段旁白及画面所需的阅读时间。

| 观众要看懂什么 | 白板上可以怎样画 | 可查编号 |
|---|---|---|
| 哪条证据改变了决定？ | 先让“A 只剩 1 张”完整出现并可读，再让笔尖从 A 移到 B，沿途画出改查的箭头。 | 33 控件特写、12 跟随光标（白板可用笔尖） |
| 下一幕拿到的是哪个对象？ | 提醒卡换位置时保留紫伞图案；让同一张卡移动到手机里，观众能一路认出它。 | 09 变形递接、10 缩进元素 |
| 结果来自哪里？ | 停在手册里被圈出的那一行，从该行拉出答案卡，再拉远，让出处与答案同屏。 | 54 结果从来源长出、02 拉远 |
| 改变一个条件会怎样？ | 固定问题、主体和画幅，逐次替换条件。需要逐处对照时，沿分界线揭开第二种状态。 | 58 固定标题轮换证据、60 前后对比 |
| 哪一步把候选去掉了？ | 保留原记录和编号，逐步标出去留，再显示最终结果。重试先恢复原记录，改变的条件就地替换。见[三种处理规则](case-23-28.md#从候选到结果)。 | 28 错开出现、60 前后对比 |
| 哪一步需要时间读？ | 多个候选依次出现，到关键数字时停住；读完后才画判断。 | 28 错开出现、31 定格、32 爆发与喘气 |

下表列出 Lieflat Lens 公开版的 64 项，采用播放页最终编号。点击每章动图可看原版动作。15、37 为概念示意，16 是淡入淡出反例，32 是节奏原则。编号仅供分镜描述；实现时查本技能的[场景 DSL](dsl.md)。外部代码与演示素材按来源许可使用。[原版索引与范围说明](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/README.zh-CN.md#L80) · [来源许可](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/USAGE.md)

## 1. 镜头运动

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-01.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 01 | 推近 | Dolly in | 镜头沿纵深靠近卡片，卡片逐渐占满画面，背景的相对位置也随之改变。 |
| 02 | 拉远 | Pull back | 从一张近距离卡片后撤并略微升高，让周围窗口和空间关系进入画面。 |
| 03 | 横摇 | Pan | 机位留在原地，向左右转动视线，依次扫过同一空间里的对象。 |
| 04 | 跟拍 | Tracking shot | 卡片横向移动，机位跟着走。卡片留在视野内，背景向相反方向滑过。 |
| 05 | 环绕 | Orbit | 沿弧线绕着卡片移动，镜头始终朝向卡片，背景角度持续改变。 |
| 06 | 摇臂上升 | Crane up | 机位从低处升向高处，视线仍对准目标，逐步露出主体周围的布局。 |
| 07 | 推轨变焦 | Dolly zoom (Vertigo) | 机位后撤的同时收窄视角，让主体大小近似不变，背景透视明显变化。 |
| 08 | 甩镜 | Whip pan | 从一个目标快速甩向另一个目标，中途出现模糊，到达后重新看清。 |

## 2. 转场与递接

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-02.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 09 | 变形带过去 | Carry / morph | 上一镜的橙色按钮脱离卡片，移动并变形成下一镜的高亮条。观众能一直追踪同一个元素。 |
| 10 | 缩进元素 | Shrink into | 把上一镜的整个画面缩小，嵌进下一镜的一张卡片里，交代局部和整体的关系。 |
| 11 | 钻进按钮 | Push through | 镜头冲向按钮，按钮颜色铺满屏幕，再从该位置展开下一镜。 |
| 12 | 跟着光标走 | Follow the cursor | 光标从卡片 A 走到卡片 B，镜头一路跟随，观众能看见注意力如何转移。 |
| 13 | 卡拍硬切 | Cut on the beat | 在节拍落点直接换画面，两镜之间没有过渡帧。连续几拍可展示多个状态。 |
| 14 | 匹配剪辑 | Match cut | 切点两侧的对象占据相同位置、具有近似大小或形状。示例把橙色按钮接成橙色圆盘。 |
| 15 | 遮挡转场（概念示意） | Occlusion wipe | 让近景卡片扫过并挡住镜头，趁视线被遮住时切换场景。 |
| 16 | 淡入淡出（反例） | PPT fade — 像翻页 | 前一页淡至空白，下一页再浮现。作者用它示范连续两页缺乏动作承接的观感。 |

## 3. 镜头与转场（续）

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-03.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 17 | 穿越 | Fly-through | 低机位向前穿过多排窗口，让近处的边缘飞速掠过画面，显出空间纵深。 |
| 18 | 手持漂移 | Handheld drift | 在镜头位置和方向上加入细小起伏，让静止的卡片也带有手持观察的呼吸感。 |
| 19 | 荷兰角 | Dutch angle | 围绕镜头光轴转动画面，使水平线倾斜，随后回正；短暂打破稳定感。 |
| 20 | 视差分层 | Parallax layers | 横移镜头时让近、中、远三层以不同速度滑动，用相对位移交代远近。 |
| 21 | 拉焦 | Rack focus | 近处卡片由清晰转模糊，同时让远处卡片变清晰，在同一构图内转移注意力。 |
| 22 | 爆开飞散 | Burst & scatter | 把一句话拆成独立词块，向四周飞散，再让词块进入下一种布局。 |
| 23 | 模糊换内容 | Blur swap | 保持外框不动，将框内内容短暂虚化，在模糊时换掉内容，再恢复清晰。 |
| 24 | 整屏换色节拍 | Re-tint metronome | 固定句子骨架，每一拍同时更换末尾词和全屏底色，使多个版本共享一个节奏。 |

## 4. 物理与节奏

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-04.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 25 | 弹簧落定 | Spring settle | 面板落到目标位后有幅度逐渐减小的回弹，最后停稳。 |
| 26 | 过冲 | Overshoot | 元素放大或移动时越过目标值，再回到终点；强调抵达的那一瞬间。 |
| 27 | 两边弹簧 | Two-edge stretch | 选项指示条的前缘先到、后缘稍后跟上，滑动时被拉长，到位后收回原宽。 |
| 28 | 错开出现 | Stagger | 一组同类元素按短时间差依次出现，眼睛可顺着顺序读过去。 |
| 29 | 速度渐变 | Speed ramp | 在同一段推进中安排快、慢、再快，把最长的观察时间给中间的关键动作。 |
| 30 | 运动拖影 | Motion blur | 快速移动时沿运动方向留下模糊轨迹，停下时边缘恢复清晰。 |
| 31 | 定格 | Freeze frame | 动作撞击的瞬间锁住画面，保持片刻，再从该状态继续运动。 |
| 32 | 爆发与喘气（节奏原则） | Burst & breath | 连续几拍快速增加动作和信息，随后只留一个稳定主体，给观众读懂它的时间。 |

## 5. 界面展示

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-05.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 33 | 一个控件占满画面 | Hero control punch-in | 让输入控件单独占据主要画幅，近看输入和按下的过程。 |
| 34 | 句中嵌界面 | Objects in a sentence | 把可以变换状态的小控件嵌在句子里，使观众读到某个词时也看见对应操作。 |
| 35 | 锐利界面浮在柔光上 | Sharp UI on a soft field | 前景界面保持清晰，后方大面积柔光缓慢漂移，用清晰度区分主次。 |
| 36 | 倾斜页面加景深 | Tilted page + depth of field | 把页面斜放在透视空间里，让窄清晰带沿页面移动，逐段带出内容。 |
| 37 | 爆炸分层（概念示意） | Exploded layers | 把同一窗口的各层沿深度方向拉开，显出层次，再重新合拢。 |
| 38 | 清单打勾 | Checklist narration | 逐行高亮任务、打勾、向上滚动，让正在发生的工作成为画面里的讲解。 |
| 39 | 通知叠加 | Stacking notifications | 通知接连落入，越来越密，较早通知缩小、变淡，让最新状态始终容易找到。 |
| 40 | 双光标协作 | Two actors, one world | 用两种可区分的光标在同一块板上行动，交代用户和智能体分别做了哪一步。 |

## 6. 文字与主张

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-06.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 41 | 打字 | Typing | 沿着可见的插入光标逐步写出文本，让观众跟着文字出现的顺序读。 |
| 42 | 单词汇聚 | Scatter to sentence | 原先散在画面各处的词块向内聚拢，最终排成一条可读的句子。 |
| 43 | 老虎机换词 | Slot-wheel swap | 固定句子的其余部分，让一个词槽纵向滚过多个候选词，最后停在选中词。 |
| 44 | 关键词填色 | Keyword fill | 关键词位置保持不变，一道填色从左向右扫过字形，把重音交给这个词。 |
| 45 | 图标替换字母 | Icon in the word | 让动态图标占据单词里一个字母的位置，图标继续运动，同时保留单词的可读性。 |
| 46 | 叠排大字 | Stacked slam | 把短句拆成几行大字，每拍砸下一行，已出现的行留在画面里形成累积。 |
| 47 | 标题卡 | Title-card punctuation | 在进行中的动作里短暂切入一张文字卡，读完后再切回原动作。 |
| 48 | 左右分屏主张 | Split claim | 一侧固定大字主张，另一侧同时演示界面操作，让文字和画面互相解释。 |

## 7. 证明与数据

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-07.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 49 | 计数冲高 | Count up | 让数字快速逼近终值，抵达后停住，让观众看清最后的数。 |
| 50 | 左右计数赛跑 | Live race | 把同一任务的两种进度并排摆放，用计数器和进度条展示完成速度的差异。 |
| 51 | 仪表盘 | Instrument dials | 多个指针依次摆向目标区间，配合各表盘的标签，让几个指标能分别被读到。 |
| 52 | 价格阶梯 | Metric ladder | 数值分档下降，颜色跟着档位改变，使改善的方向和幅度容易比较。 |
| 53 | 文件墙 | Count-up wall | 先近看单个文件，再拉远看整面文件墙；边缘继续补入项目，同时计数增加。 |
| 54 | 结果从来源长出 | Result from its source | 结果卡从已有的来源标签处展开，让观众看见它由哪一项输入产生。 |
| 55 | 素材落成网格 | Assets settle to a grid | 素材先像散点一样飞入，再各自落到网格位置，把分散的东西整理成可浏览的集合。 |
| 56 | 一句话出结果 | Prompt → result | 输入一句话后直接展开成品，用最短的前后关系表达输入与输出。 |

## 8. 节奏、界面与收尾

[原版章节动图](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/lens-08.gif)

| 编号 | 名称 | 英文 | 画面里的动作 |
|---|---|---|---|
| 57 | 慢动作 | Slow motion | 在动作命中的一刻显著放慢，使本来一闪而过的变化可被观察。 |
| 58 | 固定标题轮换证据 | Fixed header, rotating proof | 标题留在同一位置，下方依次轮换证据；观众能持续对照每个例子证明了什么。 |
| 59 | 从噪点浮现 | Condense from noise | 先让杂乱字符漂浮，再让它们收敛到准确位置，组成清晰可读的文本。 |
| 60 | 前后对比 | Before / after | 拖动同一画幅中的分界线，逐步揭开处理前后两个版本，对照同一位置的差异。 |
| 61 | 首尾循环 | Seamless loop | 让运动的终点回到起点，并让接缝两侧的状态衔接，重复播放也能连成一段。 |
| 62 | 光扫过 | Light sweep | 让一道窄光带从表面扫过一次，借反光说明材质或强调标识。 |
| 63 | 一镜到底 | One take | 在连续视角里从卡片推入按钮、看到图表、再拉回，让几个动作共享一段空间路径。 |
| 64 | 结尾落版 | End lockup | 清空其他元素，让名称或标识落位并停留，给观众完整读完结尾的时间。 |

## 公开工程中的组合用法

这些资源把上面的动作组合成可运行的段落。以下按文件名查找，沿用上表 01–64 的编号。

| 公开组件 | 在一段画面里怎样组合 |
|---|---|
| [icon-replaces-letter](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/moves/icon-replaces-letter.tsx) | 模糊的大字迅速缩回句子，一个会动的图标补进空出的字母位，对应 45。 |
| [checklist-narration](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/moves/checklist-narration.tsx) | 素材从标题后飞出并排成网格，每完成一项，清单打勾、滚动，网格随之改变，对应 38、55。 |
| [carried-key-window-swap](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/moves/carried-key-window-swap.tsx) | 复制的值缩成小标签，贴着光标穿过两扇翻转的窗口，再贴入目标行，组合了 09、12。 |
| [point-line-open](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/skeleton/fillers/point-line-open.tsx) | 点沿弧线连起来，引出第一张主卡；同一个记录点可传给下一镜。 |
| [curved-card-orbit](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/skeleton/fillers/curved-card-orbit.tsx) | 让多张卡在弧形队列中环绕，以最前方的卡和计数作为证据。 |
| [colourway-flip](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/skeleton/fillers/colourway-flip.tsx) | 保持卡片可辨，依次切换同一作品的四套配色并显示名称。 |
| [deck-fly-in](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/skeleton/fillers/deck-fly-in.tsx) | 多张幻灯片从缩略图队列飞入，最后以前排页面和说明收住。 |
| [input-bar-ask](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/skeleton/fillers/input-bar-ask.tsx) | 从圆形元素展开输入栏，输入提示、附上参考物并点击发送。 |
| [end-lockup](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/skeleton/fillers/end-lockup.tsx) | 由小标识展开名称和网址，可接一句收尾文案，最后保持落版。 |

起步工程还提供像素覆盖与揭示、圆形揭示、焦点进出、缩放穿越、矩形变形、播放头擦屏和经过暗场的转场，可在[转场源码](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/starter/src/kit/transitions.tsx)查到。骨架把跨镜递接分为共享元素变形、跟随光标、按动机硬切、缩入容器和穿过元素五类。见[递接类型](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/skeleton/src/engine/types.ts)。

## 整段怎样排镜

| 节奏方案 | 镜头怎样连起来 |
|---|---|
| 连续变形 | 让同一个主体贯穿几次功能变化，两段演示之间用一个近景控件或原位换词留出停顿，结尾呼应开场。 |
| 主张与证明 | 从大量杂乱对象收拢到一个问题，提出一句主张，随即展开来源与结果；第二轮证明更短，再留出收尾时间。 |
| 断奏快剪 | 一拍一个词，逐次缩短切镜间隔；骤停后只保留一个小主体，再以相同画面位置快速轮换产品状态。 |
| 平静特写 | 在倾斜页面上拉焦，近看输入和结果；中段只用一次全景交代关系，再回到细节，最后扫光落版。 |

出处见[四套节奏方案](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/references/rhythm-templates.md)。公开的 [12 秒起步片段](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/assets/starter-example.mp4)展示了其中一种连接方式：胶囊控件展开为输入框，结果卡从输入区域长出，随后换词并收尾。另见[片段源码](https://github.com/larashero3-dotcom/lieflat-code-video/blob/2472432709569d548b429a30c47bc94d5b9ef727/starter/src/Video.tsx)。
