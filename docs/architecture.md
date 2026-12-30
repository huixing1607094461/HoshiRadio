# 从用户操作到本地记录

[返回索引](README.md) · [构建入口与依赖](构建与资源.md) · [数据文件与备份范围](../AGENTS.md#数据兼容与验证)

下文是对现有实现的静态追踪。文件名以仓库根目录为基准。完整模块表仍在项目指令的「技术路线」中。

## 入口与职责

[HoshiRadio.spec](../HoshiRadio.spec) 和源码启动都指向 [src/Hasu.py](../src/Hasu.py)。常规入口创建 `QApplication` 与 `Window`，显示窗口并进入 Qt 事件循环。`Window` 通过多继承组合工作区、导入、字幕、练习和播放能力。跨模块的 `self` 往往是同一个主窗口。

| 边界 | 主要责任 | 改动时一起核对 |
| --- | --- | --- |
| [软件更新](../src/update_ui.py) 与 [发布查询](../src/update_service.py) | 从「我的」或启动检查进入，工作线程匿名检查指定仓库的 Releases，下载并核对大小和摘要 | 安装目录的 `.updates` 由各学习库共用，排除在学习备份和发行包外。取消后清理未完成的下载。见[更新规范](specs/updates.md) |
| [安装交接](../src/update_install.py) 与 [欢迎页](../src/portable_ui.py) | 用户确认后复核文件、保存进度、退出再启动安装器。欢迎页重新判断旧目录并单独确认迁移 | [迁移工具](../scripts/migrate_install.py)先生成独立备份，再向空白库迁移。登录凭据保留在原处，识别资源另行导入 |
| [整句工具](../src/sentence_ui.py) 与 [整句数据](../src/sentences.py) | 本机建议和独立确认的 AI 范围请求，按台词键与原文重新定位 | 收藏库 ranges361 保存关联、笔记及标难，drills361 记录评分当天的手动难句。见[规范](specs/sentences.md) |
| [Today](../src/today_ui.py) 与 [Activity](../src/today.py) | 监听播放器状态与阅读操作，按日合并时段，首页读取最近课程和评分历史 | today360.sqlite3 单独保存时段、句键摘要、目标，随学习备份恢复。详见[今日学习](specs/today.md) |
| [Workspace.layout35 与 switch](../src/workspace35.py) | 组织首页、节目库、精听室、搜台词、收藏与复习、我的。切页协调暂停、进度及焦点 | [PlaybackKeys.eventFilter](../src/playback_ui.py) 通过 Workspace.current_page 按名称分派快捷键，导航条和页面栈按 sections 同序注册 |
| [AccountPage](../src/account_ui.py) 与 [AccountFlow](../src/account_flow365.py) | [AuthService](../src/auth365.py) 在后台处理验证码、续期和账号资料。界面接收有效回调，切换前保存进度并重建窗口 | [凭据与本机库](../src/profiles365.py) 按项目与服务端 UID 选择目录。[头像](../src/avatar365.py) 仅保存裁剪副本。B 站和讲解设置独立，详见[账号规范](specs/account365.md) |
| [Library.refresh](../src/shelf.py) 与 [courses.programs](../src/courses.py) | 扫描课程，按节目归组，保存各学习记录的入口 | [搜台词界面](../src/example_ui.py) 与 [本地检索](../src/examples352.py) 依赖原句及来源，卡片合并不代表合并磁盘数据 |
| [我的与外观](specs/appearance.md#我的页内折叠) | [AccountPage 和 SectionButton](../src/account_ui.py) 在个人中心独立展开外观、资源和本库工具，共用一个滚动页，[ThemeTile](../src/theme_tiles456.py) 处理鼠标与键盘单选，[themes454](../src/themes454.py) 解析配色，[WindowColors](../src/colors455.py) 处理窗口样式，[ReadingBrowser](../src/reading455.py) 更新已显示的富文本 | [Appearance.set_theme](../src/appearance.py) 从已保存的设置只更新主题，背景与轮播草稿仍由 [AppearancePage](../src/appearance_ui.py) 独立应用。跟随系统时响应通知，切换配色不恢复已清空的答案 |
| [异常退出与任务恢复](specs/stability46.md#异常退出与任务恢复) | `taskstore465.py`、`recovery_ui465.py`、`resume_download465.py`、`analysis465.py`、`resume_ai465.py` | 各学习库独立登记中断进度。校验来源、参数和已有断点，重做分析前另存旧断点。讲解须确认，只请求未保存的句子。恢复记录不保存 MP4 直链、密钥或提示词。 |
| [AI 取消与重试](specs/stability46.md#ai-取消与重试) | `note_jobs464.py`、`Hasu.py`、`coach355.py`、`account_flow365.py` | 逐句、自动与批量讲解使用本库的请求标识。返回时复核课程、原文、已有讲解及编辑内容，保留已完成结果。切库和登录失效时取消旧任务。 |
| [大节目库性能](specs/stability46.md#大节目库性能) | `courses.py`、`knowledge430.py`、`shelf.py`、`example_ui.py`、`scripts/benchmark463.py` | 按窗口复用未变化的课程摘要、音轨特征与搜索数据，限制台词索引容量，切库清空。保留原有节目排序、人工校正和跨课定位。 |
| [缓存清理预览](specs/stability46.md#缓存清理预览) | `cache462.py`、`storage_ui462.py`、`account_ui.py`、`schedule460.py` | 仅列出有完整成品佐证的重复中文字幕或已完成转写、字幕断点。按库扫描，删除前重新核对文件身份和内容，跳过变更项。保留媒体、学习记录、备份和未完成断点，清理后刷新台词索引。 |
| [旧库恢复与回退](specs/stability46.md#旧库恢复与回退) | `archive35.py`、`recovery461.py`、`restore_ui461.py`、`workspace35.py` | 预览绑定包、库与目标内容，写入时复核。按清单暂存原件并逐个校验，异常时回退。启动或切库先处理未完成的恢复，发现不明变化时阻止写入与迁移，保留现场。 |
| [分库滚动备份](specs/stability46.md#分库滚动备份) | `rolling460.py`、`schedule460.py`、`backup_ui460.py`、`migrate_install.py` | 运行期间空闲时检查当前库，在「学习备份」写入未加密 ZIP。先校验新包和登记信息，再按本库清单、摘要及自动标记轮换。手动包、恢复前快照和其他库不参与。升级保留设置，导入访客记录不继承计划。 |
| [我的资源](使用说明.md#查看下载的节目) | [任务](../src/tasks353.py) 和 [资源面板](../src/downloads455.py) 共用当前库的下载目录。[MediaGrid](../src/download_icons456.py) 按列数和文件数显示一到两排缩略图或默认图标。[Previews](../src/download_previews457.py) 按可见范围调度，在后台从已校验文件流[读取视频帧或内嵌封面](../src/media_preview457.py)。[直接听音轨](../src/recording.py) 提取完毕后[另存 WAV](../src/download_audio455.py) | 只展示当前库下载目录第一层的媒体。找回时显式多选复制，保留原件与课程缓存。收起后停止预览，重开刷新。后台结果随窗口和学习库失效 |
| [字体与布局](specs/appearance.md#我的菜单与下载预览) | [ReadingStyle](../src/reading453.py) 应用精听字体，[StudioLayout](../src/studio_layout.py) 显示完整播放条，[工作区](../src/workspace35.py) 使用默认间距 | 固定原有字体和字号，兼容但忽略旧版紧凑布局和简洁播放标记，沿用已有播放对象和快捷键 |
| [背景可读性](specs/appearance.md#背景可读性) | [Landscape](../src/twilight.py) 仅处理宽幅背景层，[AppearancePage](../src/appearance_ui.py) 沿用已有参数 | 背景和文字分层绘制，保留原始图片与媒体。默认值、范围和兼容性由 [Settings](../src/appearance450.py) 管理 |
| [轮播方式](specs/appearance.md#轮播方式) | [next_slide](../src/appearance450.py) 从单层目录选择下一张，[Appearance](../src/appearance.py) 管理一次性定时器和异步结果 | 启动与定时分开，应用后按学习库记住位置。外观预览暂时停表，不操作播放器和编辑框 |
| [本地背景与预览](specs/appearance.md#本地背景与预览) | [appearance450](../src/appearance450.py) 校验图片并读写本机设置，[Appearance](../src/appearance.py) 管理窗口和后台任务，[AppearancePage](../src/appearance_ui.py) 负责预览 | 复用宽幅 Landscape，取消、切库和退出后忽略过期结果 |
| [每周回顾与建议](specs/today.md#每周回顾与建议) | [weekly443](../src/weekly443.py) 以周一为起点合并统计，[Weekly](../src/weekly_ui.py) 显示收获、弱项和建议 | 复用单日和整段统计。当前周截止今天，不从手动标难推断日期，切换时取消旧查询 |
| [常忘词与难句趋势](specs/today.md#常忘词与难句趋势) | [trends442](../src/trends442.py) 读取评分和自评，[Trends](../src/trends_ui.py) 展示七天明细，[StudyStats](../src/stats_ui.py) 控制取消和定位 | 只读当前学习库。核对原卡或原句后再进入全部收藏或单句听懂自评，切页与换日废弃过期查询 |
| [彩虹热力图](specs/today.md#彩虹热力图) | [heat441](../src/heat441.py) 生成月格和档位，[HeatCalendar](../src/heat_ui.py) 提交选日，[StudyStats](../src/stats_ui.py) 统一刷新 | 一次查询所选月已过去的日期和今天。连续天数可跨月，缺记录不补时长 |
| [统一统计口径](specs/today.md#统一统计口径) | [StudyStats](../src/stats_ui.py) 按本地日期查询 [summary_range](../src/today.py)，与首页共用时段、卡片和首次评分判定 | 仅查询当前学习库的已保存记录。总量按整段去重，缺失时长留空。撤销按剩余日志重算 |
| [跨节目对照与索引维护](specs/knowledge.md#跨节目对照与索引维护) | [knowledge434](../src/knowledge434.py) 组对和重建，[Compare](../src/compare_ui.py) 并排显示，[ExampleRoom](../src/example_ui.py) 控制回听、过滤迟到回调 | 仅使用本次结果中不同节目。两侧分别核对素材，重建完成后由原窗口判断能否替换旧索引 |
| [专名和别名](specs/knowledge.md#专名和别名) | [Catalog](../src/knowledge433.py) 根据本窗内置与个人词条建立候选，[搜台词](../src/example_ui.py) 按对象重查 | 企划、类别和正名共同标识对象。共用别名保留歧义，先按对象和节目过滤再取前 300 条 |
| [词形与口语关联](specs/knowledge.md#词形与口语关联) | [knowledge432](../src/knowledge432.py) 用 [verb](../src/word_forms.py) 核对动词及接续，[Matcher](../src/examples352.py) 区分字面、词形和口语 | 规范化文本只用于检索，详情展示原词面。无可靠分词不做口语推断，保留字面搜索 |
| [讲解与笔记](specs/knowledge.md#讲解与笔记) | [knowledge431](../src/knowledge431.py) 读取旧讲解和整句笔记，[Workspace](../src/workspace35.py) 还原选区 | 保留台词键与日文，联查时逐句核对。切入精听室和延迟回放时复查整段，失配只保留历史和可用存档 |
| [统一检索](specs/knowledge.md) | [Index](../src/knowledge430.py) 维护单库内存索引，[search](../src/examples352.py) 合并资料，[ExampleRoom](../src/example_ui.py) 负责筛选与展示 | 台词按课程逐步建索引，收藏本身是只读来源。旧请求不能更新新页面，回听和定位前复核来源 |
| [VideoImport](../src/import_video.py) 与 [TaskCenter](../src/tasks353.py) | 选择导入模式、启停后台任务、接收阶段结果 | [recording.run](../src/recording.py) 处理识别，[断点模块](../src/resume353.py) 处理可恢复阶段 |
| [Studio](../src/studio.py)、[Timing](../src/timing.py) 与 [字幕编辑](../src/subtitle_ui.py) | 播放器位置、台词时间、偏移、选句与回听 | `Studio.advance` 从毫秒换算为秒，`Timing.bounds` 应用偏移。查错时区分原时间、偏移和播放位置 |
| [Practice](../src/practice.py)、[ReviewPage](../src/review_ui.py) 与 [review354](../src/review354.py) | 建卡与原声快照、显示和输入、排期与事务 | [同词换例](specs/scenes.md)先筛选再分组，搭配仅作显示。[练习题型](specs/questions.md)共享当前例句的排期 |
| [后台与定时停止](specs/playlist.md#后台与定时停止) | [SleepTimer 和 BackgroundBar](../src/playlist425.py) 与列表共用一个播放器，[Workspace](../src/workspace35.py) 协调切页计时和音频抢占 | [切换账号](../src/account_flow365.py) 前停止旧任务，原库队列和倒计时不会进入新窗口 |
| [原声播放列表](specs/playlist.md) | [playlist424](../src/playlist424.py) 只读卡片、按需裁剪，[PlaylistDialog](../src/playlist_ui.py) 管理曲序、句间定时和单句回放 | 仅在会话中保留，按原片句界或既有存档回听。独立于原片续播和卡片评分 |
| [听懂自评](specs/listening.md) | [listening423](../src/listening423.py) 定位课程、合并再练队列、读写历史，[ListeningDialog](../src/listening_ui.py) 与听写共用独立片段播放器 | [统计库](specs/today.md) 内可选表，随备份校验。只读收藏卡和已保存稿，切换节目后校验旧选区 |
| [听写差异](specs/dictation.md#听写差异提示) | [dictation_diff.compare](../src/dictation_diff.py) 接收输入、参考和现有分词器，返回只读提示 | 只在揭晓后计算，变更时清除旧结果并延时刷新。保留原稿，不更新复习排期 |
| [逐句听写](specs/dictation.md) | [Session](../src/dictation421.py) 核对来源并播放单句，[DictationDialog](../src/dictation_ui.py) 管输入、切句和揭晓 | 窗口临时切纯听，音频只进内存。面板播放器与输入接入 Today，沿用时段合并规则。关闭不保存草稿或自动评分 |
| [分层盲听](specs/blind.md) | [Practice](../src/practice.py) 统一 F8、层级、临时查看和遮罩。[Workspace](../src/workspace35.py) 与 [字幕渲染](../src/subtitle_ui.py) 按层取当前行 | 前三层隐藏精读和侧栏，整段盲听只预览时间。按钮松开或上下文变化立即清除临时查看。只用现有数据，不存模式或生成新讲解 |
| [StudioLayout](../src/studio_layout.py) | 左侧台词与分词，中间播放器与单句或选段，右侧讲解与追问 | 纵向 QSplitter 改变台词、词块及精读的可视高度。普通窗口直接全屏，最大化时把播放器面板移到同一屏幕的 PlaybackSurface，退出后放回原槽位。两条路径共用播放器与时间轴 |
| [ContextPanel](../src/context362.py) 与 [UsageDialog](../src/usage_ui362.py) | 从单句或选段发起带上下文的追问，按学习水平生成本机对话记录，查看日/月、节目和功能用量 | `questions362.json` 按台词键和原文保存回答。`ai_usage362.sqlite3` 只保存时间、标签、状态、token 与本机估算，不保存请求内容或凭据 |

## 追踪一条本地导入与续学路径

以节目库已填入本地媒体路径、正常导入且未强制重做为例。带字幕拖放和下载完成另有入口。

1. `Workspace.layout35` 把按钮和地址栏回车接到 `Workspace.import_source`。`VideoImport.begin` 检查忙碌状态、路径和字幕分支，`launch_analysis` 保存旧进度、切到精听室，并启动以 `recording.run` 为目标的线程。
2. `recording.folder_for` 为本地文件选取课程目录。`prepare` 准备 `audio.wav`，再检查已有转写、可用的日文字幕或语音识别。`run` 处理字幕时间轴和中文提示，完成时发送 `lesson`，最终发送 `done`。失败时查看 `status`，不能根据 `done` 判定成功。
3. `Window.emit` 将事件放入 `events`，定时器调用 `Window.tick` 消费。`transcript`、`translations` 支持部分结果先显示。`lesson` 交给 `TaskCenter.accept_lesson`。若已流式展示且音频和行数匹配，它补齐结果并保存进度。其余情况进入 `Window.load`。
4. `Window.load` 调用 `courses.track` 选取时间轴，`Workspace.prepare_course` 读课程信息和笔记。`Window.load` 还原校正与台词后由 `Workspace.started` 定位行。`media_ready` 等媒体就绪再应用续播点或指定句回听。
5. `Workspace.checkpoint` 将行号、播放位置、倍速、音量和已学标记交给 `courses.update_info`。`Workspace.save_book` 单独写笔记。返回节目库后，`Library.continue_top` → `Workspace.open_entry` → `courses.content` → `Window.load` 重新装载。[课程回归测试](../tests/test_library.py)覆盖旧库导入和重启后恢复位置、字幕、笔记与收藏。

## 另两条写入路径

- **选段精读**　[Passage.start](../src/passage.py) 将 `PassageRequest` 放入 `tasks`，`Window.worker` 调用讲解接口，结果通过 `events` 回到 `Window.tick` 和 `Passage.finish`。先核对课程和原文，再经 `save_book` 存入 `notebook35.json`。[通读摘要](../src/reading.py) 是上下文来源。处理迟到回复时，对照[选段精读说明](使用说明.md#3552-选段精读)和[选段回归测试](../tests/test_passage.py)。
- **上下文追问**　`StudioLayout.bind_context` 按课程文件和台词原文绑定内嵌 `ContextPanel`，保留未完成请求对应的面板和本次运行的草稿，发送前确认范围和学习水平。`ContextRequest` 在后台线程调用接口，回答按台词键和原文保存到 `questions362.json`。`ai_usage362.track` 在所有 AI 请求外层记录成功、失败和服务返回 token，追问继续复用同一 key，切句或改稿自然分离。
- **复习**　`Practice.bookmark` → `save_card` 写入 `cards`。`ReviewPage.enter` → `refresh` → `study_card` 读取到期卡。`ReviewPage.grade` → `review354.grade_card` 在一次事务内追加 `reviews354` 并更新 `cards`。操作和评分规则见[学习与生词本](使用说明.md#3543-学习与生词本)及[每日背词](使用说明.md#3541-每日背词)，排期与历史见[复习回归测试](../tests/test_review.py)。

- **分轮**　[rounds413.prepare](../src/rounds413.py) 在当前收藏库协调队列和额度。轮次与评分由同一事务推进。[备份校验](../src/archive35.py)兼容无轮次的旧库。状态、恢复和例外见[分轮与续学](specs/rounds.md)。

- **评分撤销**　[ReviewPage.undo_grade](../src/review_ui.py) 调用 [review354.undo_grade](../src/review354.py) 恢复最近一次评分前的队列、排期和统计依据。仅内存中的当前操作可撤销，详见[撤销边界](specs/rounds.md#撤销上次评分)。

- **常忘词**　[difficult415.select](../src/difficult415.py) 在刷新时按本库有效评分和现存原形筛选。[生词本](../src/review_ui.py)选中例句后才计算对照，复用已有单卡复练与撤销。见[常忘词巩固](specs/difficult.md)。

## 数据边界

[Terms](../src/study.py) 从程序目录读取共享的 [assets/terms.json](../assets/terms.json)，再将当前学习库的 `自定义词库.tsv` 条目插到内存列表开头。[精听室](../src/studio.py)从第一列建立范围下拉框，[搜台词](../src/examples352.py)读取同一列表展开人名。五列格式和两种筛选的区别见[企划词库规范](specs/terms.md)。个人词库随学习资料备份，内置词库随程序分发。

`recording.HOME` 在源码模式指向仓库根目录，打包模式指向可执行文件所在目录。不要把安装目录、运行时学习文件与可公开的源码混在一起。`courses.write` 先写同目录临时文件再替换目标。单文件替换与 SQLite 事务分别保护不同数据。

从 3.6.5.1 起， `Window.study_home` 决定课程、下载目录、词库、复习、今日学习、AI 用量和备份范围。4.6.7 起 [位置解析](../src/storage_paths.py) 在恢复和读库前确定 `Window.guest_home`，未分离时沿用 `recording.HOME`。登录与退出沿用同一访客根。账号库位于 `profiles365/<项目和用户标识的摘要>/`。模型、内置词典、账号服务配置和 `.updates` 仍从程序目录读取。切换身份时先检查后台任务，窗口各自持有事件队列与数据路径，避免跨库写入。首次复制在临时目录完成快照校验、媒体复制和路径调整，最后才移入空目标。

4.6.8 起，[存储面板](../src/storage_ui462.py)显示最终位置并请求确认。[窗口交接](../src/study_move468.py)检查空闲与保存结果，关闭旧窗口后用工作线程调用 [relocate_study](../scripts/migrate_install.py)。目标盘暂存并校验，重写库内媒体引用和[可验证的任务](../src/relocate_tasks.py)，最后原子切换位置记录。在同一 Qt 事件循环内重新读盘并创建窗口，保留有效内存会话。后续升级只读取生效库。详见[换盘规则](specs/locations.md#使用中更改学习资料位置)。

4.6.9 起，用户在存储管理确认换盘时，迁移函数通过可选的 `receipt` 参数返回仅存在于内存的本次文件清单。窗口交接先创建新窗口，暂缓定时写入，再在工作线程调用 [release_files](../src/release_old469.py)。通过两侧清单、文件身份和摘要检查后，按已锁定的原文件句柄删除已迁移副本。清理失败不会回退已启用的新库。跨版本升级不请求清单，也不执行该清理。

3.6.5.2 的登录窗口通过 `AuthService` 调用[统一账号接口](specs/auth3652.openapi.yaml)。邮箱和短信都由同一托管项目确认身份，手机号不参与学习库定位。`AccountFlow` 成功打开库后才记录 `email` 或 `phone`。DPAPI 只保护自选记住登录的凭据。换绑授权留在当前窗口和服务端的短期限流记录中，不进入学习备份。

[短信函数](../supabase/functions/hoshi-bind-sms/index.ts)分别处理只读能力探测、当前会话加原邮箱验证、验签后的短信投递。数据库通过仅服务端可执行的 [RPC](../supabase/migrations/202612280001_sms_budget.sql) 串行检查预算和换绑目标摘要。各端复用服务端限制，客户端开关只控制入口。移动端应将刷新凭据存放在系统安全存储，独立维护本机学习库。

课程识别结果、时间轴、笔记、追问记录、用量账本与收藏库的备份范围由 [archive35.allowed](../src/archive35.py) 控制。`restore` 校验内容并在覆盖前创建安全备份。新增持久化字段时沿读取、写入、旧数据缺省值、备份校验、恢复和回归测试逐项追踪，参见[课程与备份测试](../tests/test_library.py)。
