# 4.0.0 开源准备与第三方分发清单

2026-12-28 以提交 `bde3b16` 与 3.6.5.2 Windows 测试构建初查，以 `183d1b6` 核对莲之空。2026-12-29 以 `42b4fdb` 核对虹咲并补入两组企划词条。项目自有源码及 386 条基础释义采用 [MIT 许可](../LICENSE)，第三方代码、数据、模型和二进制各按相应条款处理。按[开发计划](roadmap.md)，见[源码公开范围](#源码公开范围)。4.0.4 公开测试前还须按新包重新验收。

| 范围 | 核查结果 |
| --- | --- |
| Git 跟踪内容 | 包括源码、构建脚本、下表 6 个 `assets` 文件、[词库模板](../词库模板.tsv)、[第三方声明](../notices)及 RoseSI 许可。模型权重、GPU 运行库、虚拟环境和成品程序另行获取或构建。 |
| Windows 测试包 | 对照 [打包配置](../HoshiRadio.spec)、[资源脚本](../scripts/resources.py)和测试产物。6 个素材与数据文件、53 个 notices 文件、1 个 RoseSI 许可文件逐一核对 SHA-256 一致，[模型清单](../scripts/models.json)中的 8 个文件也全部匹配。哈希用于核对内容，分发权限须另查。 |
| 外部环境 | [安装脚本](../scripts/setup.ps1)按 [依赖表](../src/requirements.txt)安装 44 项固定版本。构建环境与清单一致，最终入包范围要看 EXE 内嵌模块、插件和 DLL。系统浏览器、用户节目、个人词库、学习数据、凭据均排除在公开发布物之外。 |

自 `183d1b6` 起，资源脚本导出时一并复制[项目许可](../LICENSE)与[随包素材说明](../notices/HoshiRadio.txt)。表中 53 份声明是此前的测试包记录。已用临时目录验证导出结果，尚未据此重建公开包。

## Windows 联网安装版

### 4.6.9 迁移后自动释放空间

2026-12-30 10:49（上海）核验 [v4.6.9](https://github.com/huixing1607094461/HoshiRadio/releases/tag/v4.6.9)。标签和发布时的 main 均指向 [f4e0a63](https://github.com/huixing1607094461/HoshiRadio/commit/f4e0a6360f6a514cf0c4df5d940e77e6a787a316)。公开页面可访问，匿名 Latest 接口返回 4.6.9 正式版，草稿和预发布标志均关闭。唯一附件 [HoshiRadio-4.6.9-Windows-x64.exe](https://github.com/huixing1607094461/HoshiRadio/releases/download/v4.6.9/HoshiRadio-4.6.9-Windows-x64.exe) 为 32,385,024 字节，SHA-256 为 `db9bd7642de003203cd9e96b24fc52f808d2b6c67dea506537fea6cf9e24d866`。

从干净提交核对 184 个构建输入，候选与正式包内嵌程序一致。安装包未签名，公开回下载与正式包逐字节一致。4.6.8 可发现更新，4.6.9 不重复推荐。候选版实测取消、续传、损坏重下。正式包验证首次安装、重开、直接启动、离线首课、跨盘迁移清理与回听。组件与许可范围沿用上一版。学习库、凭据和内部便携包未发布。未实测全新 Windows、断电、热拔盘及真实在线登录。

### 4.6.8 随时迁移学习资料

2026-12-29 18:53（上海）复验 [v4.6.8](https://github.com/huixing1607094461/HoshiRadio/releases/tag/v4.6.8)。标签和发布时的 main 都指向 [605b2d8](https://github.com/huixing1607094461/HoshiRadio/commit/605b2d8ae6a52ce14483c7620c30bc5edacf09d9)。默认发布页与匿名 Latest 接口均返回正式版，草稿和预发布标志均关闭。唯一附件 [HoshiRadio-4.6.8-Windows-x64.exe](https://github.com/huixing1607094461/HoshiRadio/releases/download/v4.6.8/HoshiRadio-4.6.8-Windows-x64.exe) 为 32,380,416 字节，SHA-256 为 `c7fb0bcd220889325b0f6f7694596ee4a5c056214a0ce5e6b5e1b0f883c948ec`。

从干净提交核对 183 个构建输入，候选与成品的内嵌内容摘要一致。程序未签名。公开回下载与本机成品逐字节一致。4.6.7 能发现更新，4.6.8 不重复推荐。复验安装取消、续传、损坏重下、两个启动入口、离线首课、跨盘迁移和回放。组件与许可范围沿用上一版。学习库、位置记录、凭据和内部便携包未发布。未实测全新 Windows、热拔盘、断电与在线登录。

### 4.6.7 自选安装与学习资料位置

2026-12-29 18:05（上海）复验 [v4.6.7](https://github.com/huixing1607094461/HoshiRadio/releases/tag/v4.6.7)。标签和公开时的主分支均指向 [4452683](https://github.com/huixing1607094461/HoshiRadio/commit/4452683724908191522eac75d8455df5a36e6fb6)。匿名检查默认发布页及 Latest 接口均为 4.6.7 正式版，草稿和预发布标志均关闭。只有一个附件 [HoshiRadio-4.6.7-Windows-x64.exe](https://github.com/huixing1607094461/HoshiRadio/releases/download/v4.6.7/HoshiRadio-4.6.7-Windows-x64.exe)，32,371,200 字节，SHA-256 为 `fa2374659326fa7ced9eb2dd27b366422bc702c26bea47a4c0ef1b28385ed6c3`。

- 独立克隆按允许清单构建，核对 181 份输入、嵌入 ZIP、版本与 x64 GUI 标志。安装包未签名。38 份首开组件依照原清单验证，未新增软件依赖。测试复用部分已验证的本机下载缓存。
- 隔离用户目录实测取消、换盘、暂停及续传、损坏组件重下、安装到含中文和空格的路径。安装包和直接入口都能重新打开。实际安装环境执行访客离线首课，两种资料位置都可回听与续学。
- 发布后匿名回下载逐字节一致，重复打开和首课回归通过。更新服务传入 4.6.6 得到 4.6.7 正式版，传入 4.6.7 无重复推荐。未验证全新 Windows 系统、真实在线账号和使用中拔盘。
- 新增路径记录仅留本机，详见[目录归属与开源参考](specs/locations.md)。内部便携包核对 559 份文件、149 个原生映像和 1,294 个入口及模块，仅用于本机交接。

### 4.6.6 软件更新与迁移

2026-12-29 在原预发行记录上转为正式版并设为 Latest。匿名核对默认发布页和 Latest 接口均指向 v4.6.6，标签、附件标识、大小与 SHA-256 未变。通过 Latest 下载的 EXE 与验收文件逐字节一致。原包「我的」页脚仍显示「测试版」，已安装者无需重装。

2026-12-29 发布的 [v4.6.6](https://github.com/huixing1607094461/HoshiRadio/releases/tag/v4.6.6) 指向 `5a93555`。唯一上传的附件为 `HoshiRadio-4.6.6-Windows-x64.exe`，32,357,376 字节，SHA-256 为 `c8b6d2717b565e7d3d366182560cf17e1ab589ee94ce593592dd95a1eb731999`。Windows x64 图形程序未签名。179 个内嵌文件含 59 份 notices，构建输入与验收快照逐项一致，38 份运行组件的大小和摘要均已核对。

- **更新与安装**　发布前用模拟新版元数据触发实际安装器，核对取消、下载、确认、退出、旧库保留、独立备份、迁移和更新偏好。发布后用[更新服务](../src/update_service.py)匿名访问真实 Releases，传入 4.6.5 可发现新版，传入 4.6.6 不重复推荐。公开附件与原件逐字节相同。4.6.5 本身没有更新入口。
- **首次使用**　在隔离目录使用公开附件和已校验的组件缓存安装，连续两次正常打开和退出。通过离线分词、查词、OCR 空白图、合成视频配日文字幕、回听、已学和重启续学验证。尚未验证全新 Windows 系统、真实账号登录和未来版本的线上升级。

### 4.6.5 首个下载包

2026-12-29 单独核对 4.6.5 Windows x64 测试成品。用户授权发布此下载包。内测 ZIP 仍保留原有分发待办。

[v4.6.5 预发行版](https://github.com/huixing1607094461/HoshiRadio/releases/tag/v4.6.5) 指向 `76eae34`。唯一上传的附件为 `HoshiRadio-4.6.5-Windows-x64.exe`，32,345,600 字节，SHA-256 为 `3a3426dc81438a48b77971af5c5bb6cafcd6d76907706a2ff52bd85c452ca903`。Windows x64 图形程序未签名，内嵌文件 176 个，含 59 份 notices。核对内嵌文件与已验收快照一致，38 份上游下载均通过字节数和摘要检查。

已核对 GitHub 记录与匿名下载文件。用临时 Windows 用户目录和隔离 PATH 验证续传、损坏重试、首次启动和重启。使用公开下载成品及已核验的组件缓存复测合成视频、字幕、离线词典、OCR 空白输入、重听和续学。另在候选包中导入本地资源，验证 CPU 对一秒静音的推理。尚未在全新系统测试，未验证真实账号、联网 AI、GPU、分离质量或在线转写模型完整下载。

- **随 EXE 交付**　自有 C# 启动器、应用 Python 源码、迁移和资源清单、六份公开素材与词典、[两份 OCR](#另行获取的模型)、LICENSE、RoseSI 许可和 notices。项目源码按 MIT 提供，素材及词典见[署名和改动说明](../notices/HoshiRadio.txt)。不含内部 ZIP、Qt 或其他运行库、转写模型、Kim 权重、独立 GPU 包、账号配置和学习资料。
- **首次联网**　[固定清单](../scripts/runtime.tsv)对应 [Python 3.14.11 嵌入包](https://www.python.org/downloads/release/python-31411/)和 [PyPI](https://pypi.org/) 官方托管的 37 个 wheel。版本与[开发依赖](../src/requirements.txt)一致，省去打包工具及两项独立 NVIDIA 包。文件由本机直接从上游取得，保留各 wheel 自带声明和库，包括 CTranslate2 自带组件。清单只用于校验和安装，不能据此将用户安装后的目录重新分发。Qt 与音视频组件分别参见 [Qt 说明](https://www.qt.io/development/open-source-lgpl-obligations) 和 [FFmpeg 说明](https://ffmpeg.org/legal.html)。
- **技术选择**　参考 [CPython Windows 布局](https://github.com/python/cpython/blob/v3.14.0/PC/layout/main.py)（PSF）、[installer 0.7.0](https://github.com/pypa/installer/blob/0.7.0/src/installer/_core.py)（MIT）的 wheel 路径处理和 [Squirrel.Windows 2.0.1](https://github.com/Squirrel/Squirrel.Windows/blob/2.0.1/src/Update/Program.cs)（MIT）的用户安装入口。复用系统 .NET Framework、Python 标准库及原有首次使用流程，未复制外部实现或引入更新服务。详见[构建与复验](构建与资源.md#windows-x64-联网安装包)。

## 源码仓库先核对

| 对象与来源 | 现有许可和分发位置 | 分发要求和核对结果 |
| --- | --- | --- |
| [系统音频环回](../src/audio.py) | 早期版本记录指向 [RoseSI 的 app/audio.py](https://github.com/VeillessRose/Live-interpreter/blob/b50244d8ad75db176cd8ed67051b3c4819df788f/app/audio.py)。提取环回功能并精简配置和采集模式。现版源码与早期版本哈希一致。 | 仓库与测试包均有 [RoseSI 贡献者的 MIT 声明](../src/RoseSI-LICENSE.txt)，后续分发保留全文。 |
| [专名词库](../assets/terms.json)、[LICENSE-DATA](../assets/LICENSE-DATA) | 原 3,808 条中的 LoveLive! 音乐和成员资料改编自 [AuroraCaelum/TakasakiInfo](https://github.com/AuroraCaelum/TakasakiInfo/tree/5db8ce032980e56ab9c477df1922b79decca8c2c)，保留 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 署名与改动说明。另行整理的 [BanG Dream! 与偶像大师](#新增企划词条)沿用同一文件。 | 保留[随包说明](../notices/HoshiRadio.txt)。已核对[莲之空六条](#莲之空补录词条)、[虹咲角色与声优](#虹咲角色与声优)和[三组补录角色与声优](#三组补录角色与声优)。其余来源与权利边界见[源码公开范围](#源码公开范围)。 |
| `assets/ja-zh.sqlite3` | 仓库及包均有。来自 EDRDG 的 JMdict 及 Y1Z 的 [Tomoshi v2026-11-16](https://github.com/tomoshi-app/tomoshi-dict-data/releases/tag/v2026-11-16)。改编数据库使用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。 | 保留[词典署名与改编说明](../notices/日汉词典-CC-BY-SA-4.0.txt)。更新数据时同步来源、版本、改动与相同方式共享声明。 |
| `assets/日中词典.txt` | 仓库及包均有，[精读模块](../src/practice.py)使用的基础释义表，3.1 开发时从常见词形整理短释义，386 条与当时形成的文本逐行相符。作者于 2026-12-28 确认采用 MIT。 | 随附项目版权和许可声明。与后续引入的扩展词典分开，排除用户自定义词库。 |
| `assets/rainbow-feather.png`、`assets/HoshiRadio.ico` | 仓库及包均有，ICO 也嵌入程序。原始彩羽图由项目作者原创，借助图像生成工具改编为 3.5.4.4 背景，3.5.5.3 再由背景改编图标。已与生成记录核对 PNG，ICO 的 17 个尺寸与制作输出一致。 | 作者于 2026-12-28 允许本项目公开分发两份改编素材。保留[素材说明](../notices/HoshiRadio.txt)，图片不在 MIT 授权内。见[品牌资源](构建与资源.md#windows-品牌资源)。 |
| [短信函数](../supabase/functions/hoshi-bind-sms/index.ts) | 源码引用 `npm:standardwebhooks@1.1.1`，[JavaScript 包元数据](https://github.com/standard-webhooks/standard-webhooks/blob/main/libraries/javascript/package.json)标明 MIT。函数单独部署，桌面包不含此服务端运行环境。 | 发布函数源码时保留依赖说明。若打包依赖，另核该版本和传递依赖许可。禁止夹带部署密钥或账号名单。 |

### 源码公开范围

2026-12-29 复核原仓库。以 `3ca5982` 为应用交接基线，随后 `add2865` 仅补充开发计划。源码、文档、测试、部署示例和仓库内列出的素材随 Git 历史提供。自有代码和基础释义沿用 MIT，第三方内容、项目图片与商标不因此获得 MIT 授权。没有一并发布 Windows 包、模型权重、GPU 运行库、个人学习库或部署凭据。

- **历史和附件**　复核应用交接基线的 125 个提交与 1,508 个不同文件对象，检查提交者信息、历史路径、提交说明、文本与二进制。四个二进制对象为两个版本的图标、彩羽横幅和扩展词典。旧图标首次见于 `17e70fd`，用原项目 Qt 绘图步骤在内存中生成九个尺寸，与历史 ICO 的 40,941 字节完全一致。旧版与现版图标均按品牌素材处理。公开前检查远端时只有 main，未见标签、发布附件、工单、合并请求或工作流运行记录。新增文档提交按[历史检查流程](构建与资源.md#仓库历史和文档)单独复验。
- **日汉词典**　[Tomoshi 固定版表级说明](https://github.com/tomoshi-app/tomoshi-dict-data/blob/v2026-11-16/LICENSE.md)列明本项目选用的上游表。改编库有 217,506 条词条，已核对 SQLite 完整性。保留 [JMdict 项目](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project)、[EDRDG 许可](https://www.edrdg.org/edrdg/licence.html)与[改编说明](../notices/日汉词典-CC-BY-SA-4.0.txt)。维护时定期检查上游版本和表级许可，更新时核对压缩包摘要，重建并检查条目和索引，同步署名与变更。另行打包时再核验随包文档。
- **企划词库**　对照 [TakasakiInfo 固定版](https://github.com/AuroraCaelum/TakasakiInfo/tree/5db8ce032980e56ab9c477df1922b79decca8c2c)的成员和曲目元数据。第 1–173 条中有 154 条人名、17 个小队和 2 所学校。去掉姓名空格后与成员表匹配，莲之空的 22 个人名另外对照角色和人物档案的假名。第 174–195 条的补录依据见下文。第 196–237 条为项目选录的企划称呼、地名和常用术语。第 238–3808 条共 3,571 条曲目标题记录，企划、日文题名和读音均与上游八组曲目表匹配，含不同版本和对话轨。沿用[上游数据声明](../assets/LICENSE-DATA)及[改编和来源说明](../notices/HoshiRadio.txt)。
- **检索范围**　第 3809–4094 条是另外整理的姓名、读音、团体与配音关系等检索资料。简称、简体写法和人名变体仅用于查找，未逐一确认官方译名。词库不收录歌词、音频、角色图片、官方标志或角色介绍原文。各项目名称、角色和商标的权利由相应权利人保留。使用这些资料不代表获得企划方背书或对衍生作品的授权。另见 [BanG Dream! 指南](https://bang-dream.com/bdp-guideline/)和[新增企划词条](#新增企划词条)。

源码公开和 Windows 公开测试分别验收。下文内部包清单、静态检查和未解决的二进制分发问题仍保留，不能据此将本机测试包作为 Release 发布。

### 莲之空补录词条

以 [terms.json](../assets/terms.json) 从 1 开始计数。早期制表使用的[成员 CSV](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/members/Hasunosora.csv) 只有 11 组角色与声优。制表脚本在读取 CSV 后手工补入下列三组姓名和读音。同一上游版本另有六份 YAML 记录，表中姓名链接指向这些核对依据。去掉姓名间空格后，词库的日文名和读音与 `names.ja`、`names.kana` 全部一致，三组配音关系也与官网相符。

| 序号 | 类型与上游记录 | 读音 | 第五列检索词及形成方式 | 官网 |
| --- | --- | --- | --- | --- |
| 174 | 角色 [錦上マイカ](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/hasunosora/maika-kinjo.yaml) | きんじょうまいか | 取名「マイカ」，转简体得「锦上マイカ」，另补姓「锦上」 | [成员 12](https://www.lovelive-anime.jp/hasunosora/member/12/) |
| 175 | 声优 [星宮じゅりあ](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/juria-hoshimiya.yaml) | ほしみやじゅりあ | 取名「じゅりあ」，转简体得「星宫じゅりあ」 | [成员 12](https://www.lovelive-anime.jp/hasunosora/member/12/) |
| 176 | 角色 [令沢葵](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/hasunosora/aoi-reisawa.yaml) | れいさわあおい | 取「葵」的读音「あおい」，手工补「令泽葵」 | [成员 13](https://www.lovelive-anime.jp/hasunosora/member/13/) |
| 177 | 声优 [朝陽花菜](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/kana-asahi.yaml) | あさひかな | 简体转换与手工补录均为「朝阳花菜」，去重后保留一次 | [成员 13](https://www.lovelive-anime.jp/hasunosora/member/13/) |
| 178 | 角色 [紫輪みおん](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/hasunosora/mion-shinowa.yaml) | しのわみおん | 取名「みおん」，转简体得「紫轮みおん」，另补姓「紫轮」 | [成员 14](https://www.lovelive-anime.jp/hasunosora/member/14/) |
| 179 | 声优 [湯浅かなえ](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/kanae-yuasa.yaml) | ゆあさかなえ | 取名「かなえ」，转简体得「汤浅かなえ」 | [成员 14](https://www.lovelive-anime.jp/hasunosora/member/14/) |

早期制表脚本用 OpenCC 的 `t2s` 转换全名，保留与原名不同的结果。用 `opencc-python-reimplemented 0.1.7` 复核时，「沢」保持原样，第 176 条的「泽」来自手工补录。以上 13 个检索词用于[精听匹配](../src/study.py)和[搜台词](../src/examples352.py)。匹配后，[单句重识别](../src/Hasu.py)可用日文名作热词，[单句讲解与校对上下文](../src/studio.py)可包含前四列。

[上游许可说明](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/README.md#license)明确将 CC BY 4.0 限于上游自有的数据选编等内容，未授予角色、名称等权利。官网用于核对姓名、读音与配音关系。公开分发前仍须复核名称使用范围。

### 虹咲角色与声优

4.3.3 在第 146、148、180、1502 条的第五列各追加一个检索词。下表及早期脚本的数量记录仍以补录前为准。补充依据为[大西亜玖璃的姓名读法](https://febri.jp/topics/nijigasaki_ova_1/)「おおにしあぐり」、[官网中須かすみ介绍](https://www.lovelive-anime.jp/nijigasaki/detail.php?p=01_6201)中的「かすみん」、[矢野妃菜喜访谈](https://febri.jp/topics/ll_nijigasaki2nd_7/)里的「侑ちゃん」和[演出报道](https://www.edgeline-tokyo.com/entertainment/130035)中 TOKIMEKI Runners 的简称「トキラン」。仅记录称呼、读音与对应关系，不含歌词、曲谱或音频。已在[随包说明](../notices/HoshiRadio.txt)列出来源，公开分发仍待确认。

第 180、181 条由早期制表脚本手工补入。[高咲侑](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/nijigasaki/yu-takasaki.yaml)和[矢野妃菜喜](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/hinaki-yano.yaml)在同版上游另有档案。[官网成员表](https://www.lovelive-anime.jp/nijigasaki/about_nijigasaki.php)确认「たかさき ゆう」与「やの ひなき」。这次仅给第 181 条原本空白的第四列补入「やのひなき」。

- 「ゆうちゃん」「小侑」「ひなきちゃん」均为手填。[矢野妃菜喜访谈](https://febri.jp/topics/ll_nijigasaki2nd_7/)中的「侑ちゃん」与「ゆうちゃん」读音相符。[官方广播活动](https://www.lovelive-anime.jp/nijigasaki/live/live_detail.php?p=gasaraji_anigasaki)有「あぐぽん」「ひなきちゃん」的用例。早期脚本未注明取自哪个页面。「小侑」仅可确认是项目检索写法。
- 其余 25 条姓名与罗马字对应[固定版成员表](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/members/Nijigaku.csv)的 12 行。第 160 条[優木せつ菜](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/nijigasaki/setsuna-yuki.yaml)保留楠木ともり（至 2023-03-31）和林鼓子（自 2023-04-01），便于查旧节目。
- 下表覆盖 13 名角色和 14 名声优。括号外为脚本手填，括号内为全名转简体或按 CSV 空格取名所得，角色另取名字的简体。标 `*` 的词两种方式均得到。41 个手填词与 30 个自动生成词去重后共 66 个。「愛」「爱」「秀」只有一字，不触发别名扩展。

| 序号、角色及检索词 | 序号、声优及检索词 |
| --- | --- |
| 180 高咲侑　ゆうちゃん、小侑 | 181 矢野妃菜喜　ひなきちゃん |
| 145 上原歩夢　あゆむ、步梦（上原歩梦、歩夢、歩梦） | 146 大西亜玖璃　あぐぽん（亜玖璃） |
| 148 中須かすみ　かすみ、霞霞、小霞（中须かすみ） | 149 相良茉優　[まゆち](https://www.animatetimes.com/news/details.php?id=1679307328)（相良茉优、茉優） |
| 151 桜坂しずく　しずく、雫酱 | 152 前田佳織里　[かおりん](https://seigura.com/news/132763/)（前田佳织里、佳織里） |
| 153 朝香果林　かりん、果林`*` | 154 久保田未夢　[みゆたん](https://iris.dive2ent.com/profile/detail.php?id=1000223)（久保田未梦、未夢） |
| 156 宮下愛　あいさん（宫下爱、愛、爱） | 157 村上奈津実　[なっちゃん](https://www.animatetimes.com/news/details.php?id=1635314946)（奈津実） |
| 158 近江彼方　かなた、彼方`*` | 159 鬼頭明里　[あかりん](https://seigura.com/news/166588/)（鬼头明里、明里） |
| 160 優木せつ菜　せつ菜、せつな、雪菜（优木せつ菜） | 161 楠木ともり　[ともりる](https://seigura.com/senior/2975/) · 162 林鼓子　[ここちゃん](https://febri.jp/topics/nijigasaki_ova_3/)（鼓子） |
| 163 エマ・ヴェルデ　エマ、艾玛 | 164 指出毬亜　[ちゅんるん](https://www.animatetimes.com/news/details.php?id=1582251614)（毬亜） |
| 165 天王寺璃奈　りな、璃奈`*` | 166 田中ちえ美　[ちぇみー](https://seigura.com/magazine_books/159303/) |
| 167 三船栞子　しおりこ、栞子`*` | 168 小泉萌香　[もえぴ](https://www.animatetimes.com/news/details.php?id=1614658431&p=2)（萌香） |
| 170 ミア・テイラー　ミア、米娅 | 171 内田秀　[しゅうちゃん](https://www.animatetimes.com/news/details.php?id=1756363608&p=2)（秀） |
| 172 鐘嵐珠　ランジュ、岚珠`*`（钟岚珠、嵐珠） | 173 法元明菜　[ほーみん](https://seigura.com/directory/80802/)（明菜） |

声优栏的链接是称呼用例，包含原文用汉字、词库记读音的情况。中文检索写法与未标来源的昵称仍需另核，不能据此认定是官方译名。

### 三组补录角色与声优

2026-12-29 以 `c7136cf` 为基线核对第 182–195 条。早期制表所用的 [Aqours](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/members/Aqours.csv)、[Liella!](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/members/Liella.csv) 和 [μ’s](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/members/Muse.csv) 成员表与固定版一致，分别收录 9、11、9 组成员，不含下表七组。脚本读表后手工补入姓名，第四列留空。本次复用同版 TakasakiInfo 档案，去掉 `names.kana` 中的空格补齐读音。第五列保留早期脚本用 OpenCC `t2s` 转换全名后排除原名的结果，9 个简体写法仅供检索。

- 第 182–185 条对照 [Saint Snow 名单](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/artists/saint-snow.yaml)与[官网出演表](https://www.lovelive-anime.jp/uranohoshi/sp_saintsnow1st.php)，第 186–189 条对照 [Sunny Passion 名单](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/artists/sunny-passion.yaml)与[官网出演表](https://www.lovelive-anime.jp/yuigaoka/live/sp_1stlive/)。两组角色的假名另见[动画角色与声优表](https://www.animatetimes.com/tag/details.php?id=14436)。
- 第 190–195 条对照 [A-RISE 名单](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/artists/a-rise.yaml)与[发行方日英署名](https://catalog.bandainamcomusiclive.co.jp/release/62812/)，沿用原词库的「μ’s」筛选范围。第 191 条保留当年署名「桜川めぐ」，对应上游档案中的 `former` 写法，与 [现名「櫻川めぐ」](https://www.s-inc.jp/megu-sakuragawa)读音相同。

| 序号及角色档案 | 读音 | 检索词 | 序号及声优档案 | 读音 | 检索词 |
| --- | --- | --- | --- | --- | --- |
| 182 [鹿角聖良](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/aqours/sarah-kazuno.yaml) | かづのせいら | 鹿角圣良 | 183 [田野アサミ](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/asami-tano.yaml) | たのあさみ | 空 |
| 184 [鹿角理亞](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/aqours/leah-kazuno.yaml) | かづのりあ | 鹿角理亚 | 185 [佐藤日向](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/hinata-sato.yaml) | さとうひなた | 空 |
| 186 [柊摩央](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/liella/mao-hiiragi.yaml) | ひいらぎまお | 空 | 187 [結木ゆな](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/yuna-yuuki.yaml) | ゆうきゆな | 结木ゆな |
| 188 [聖澤悠奈](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/liella/yuna-hijirisawa.yaml) | ひじりさわゆうな | 圣泽悠奈 | 189 [吉武千颯](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/chihaya-yoshitake.yaml) | よしたけちはや | 吉武千飒 |
| 190 [綺羅ツバサ](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/muse/tsubasa-kira.yaml) | きらつばさ | 绮罗ツバサ | 191 [桜川めぐ](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/megu-sakuragawa.yaml) | さくらがわめぐ | 空 |
| 192 [統堂英玲奈](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/muse/erena-todo.yaml) | とうどうえれな | 统堂英玲奈 | 193 [松永真穂](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/maho-matsunaga.yaml) | まつながまほ | 空 |
| 194 [優木あんじゅ](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/characters/muse/anju-yuki.yaml) | ゆうきあんじゅ | 优木あんじゅ | 195 [大橋歩夕](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/data/persons/ayuru-ohashi.yaml) | おおはしあゆる | 大桥歩夕 |

上游将 14 个读音标为 `established`，按通行读法收录。另核对《声優グランプリ》的[田野アサミ](https://seigura.com/directory/831/)、[佐藤日向](https://seigura.com/directory/40132/)、[結木ゆな](https://seigura.com/directory/80972/)、[吉武千颯](https://seigura.com/directory/80856/)、[櫻川めぐ](https://seigura.com/directory/57842/)、[大橋歩夕](https://seigura.com/directory/320/)条目。上游数据选编沿用 [CC BY 4.0 的署名和适用范围](https://github.com/AuroraCaelum/TakasakiInfo/blob/5db8ce032980e56ab9c477df1922b79decca8c2c/README.md#license)，名称使用范围仍待复核。

### 新增企划词条

以下编号对应本轮 [terms.json](../assets/terms.json) 的位置。两组由项目另行选编，未采用 TakasakiInfo 数据。仅整理姓名、读音、团体、学校与检索变体，未收录人物简介、图像、音频或歌词。声优读音参考公开署名及事务所资料，部分为项目整理的检索读法。发布前仍须核对名称与数据的使用条件，不能套用自有代码的 MIT 或原词库的 CC BY 4.0。

| 词条范围 | 本轮收录 | 核对依据 |
| --- | --- | --- |
| 3,809–3,825 BanG Dream! | 2 个企划条目、12 个团体或组合、3 所学校 | [企划官网](https://bang-dream.com/about/)、[艺人目录](https://bang-dream.com/artist/)、[角色资料](https://anime.bang-dream.com/avemujica/character/uika/) |
| 3,826–3,915 | Poppin'Party、Afterglow、Pastel＊Palettes、Roselia、ハロー、ハッピーワールド！、Morfonica、RAISE A SUILEN、MyGO!!!!!、Ave Mujica 共 45 组角色与声优 | [演职员表](https://anime.bang-dream.com/bandorichan/staff-cast/)、[逐团角色读音](https://anime.bang-dream.com/bandorichan/character/poppinparty/)、[RAS 舞台名](https://anime.bang-dream.com/3rd/character/raise-a-suilen/)、[Ave Mujica 舞台名](https://bang-dream.com/artist/avemujica/) |
| 3,916–3,920 | 夢限大みゅーたいぷ 5 名成员，按角色检索 | [成员](https://bang-dream.com/artist/yumemita/)、[读音](https://anime.bang-dream.com/bandorichan/character/yumemita/?member=yuno) |
| 3,921–3,945 偶像大师 | 六个品牌相关的 11 个企划条目、13 个组合、1 所学校 | [品牌目录](https://idollist.idolmaster-official.jp/fortunetelling)、[组合与出演者](https://idolmaster-official.jp/live_event/idolworld2023/cast/)、[学园名簿](https://gakuen.idolmaster-official.jp/idol/) |
| 3,946–3,970 | 765PRO ALLSTARS 13 人，双海亜美与双海真美共用一条下田麻美 | [官方名鉴](https://idollist.idolmaster-official.jp/search/detail/10001)编号 10001–10013 |
| 3,971–4,006 | 灰姑娘女孩、百万现场、SideM 各选 6 人及其声优 | [灰姑娘女孩](https://a1p.jp/works/imas-cg/)、[百万现场](https://millionlive-anime.idolmaster-official.jp/character/)、[SideM](https://a1p.jp/works/imas-sidem/) |
| 4,007–4,062 | 闪耀色彩 8 个组合的 28 人及其声优 | [组合与个人档案](https://shinycolors.idolmaster-official.jp/idol/)、[官方名鉴](https://idollist.idolmaster-official.jp/search/detail/50001) |
| 4,063–4,094 | 学园偶像大师 14 名学生、2 名教职员及其声优 | [学生与出演者](https://idolmaster-official.jp/live_event/gkmas_3rdperiod/info/)、[十王邦夫](https://gakuen.idolmaster-official.jp/idol/kunio/)、[根緒亜紗里](https://gakuen.idolmaster-official.jp/idol/asari/) |

人名去掉姓名间空格，读音统一为平假名。简称、简体写法和舞台名放在第五列，如「ポピパ」「高松灯」「ドロリス」「学マス」。声优可在多个企划中分别出现，同企划按姓名去重。各品牌收录范围不同，尚未覆盖全部成员、历任声优、别名和曲目。

## 构建与运行依赖

以下按本地安装元数据及 [notices](../notices) 归类，精确版本以 [requirements.txt](../src/requirements.txt) 为准。除下列 44 项外，嵌入的 Python 解释器另见 [PSF 等许可](../notices/Python.txt)。原生库、内嵌驱动和附带词典还须按文件核查。

| 许可或条款 | 包及核对点 |
| --- | --- |
| MIT | altgraph、anyio、[ctranslate2](https://github.com/OpenNMT/CTranslate2/blob/master/LICENSE)、faster-whisper、filelock、h11、onnxruntime、pefile、pyyaml、setuptools、truststore |
| BSD 系列 | av、click、colorama、fsspec、httpcore2、httpx2、idna、numpy、protobuf、pycparser、pywin32-ctypes、soundcard。NumPy 等随附原生依赖另查。 |
| Apache-2.0 | flatbuffers、hf-xet、huggingface-hub、[tokenizers](https://github.com/huggingface/tokenizers)、[playwright](https://github.com/microsoft/playwright-python)、opencv-python-headless、[sudachipy](https://github.com/WorksApplications/sudachi.rs)、[sudachidict-core](https://github.com/WorksApplications/SudachiDict)。分词器和 Core 词典均入包，核对词典附加声明。 |
| 其他及多重条款 | cffi 主要为 MIT-0，packaging 为 Apache-2.0 或 BSD-2-Clause，greenlet 含 MIT 与 PSF，typing-extensions 为 PSF-2.0，[tqdm](https://github.com/tqdm/tqdm/blob/master/LICENCE) 含 MIT 与 MPL-2.0。soxr 为 LGPL-2.1-or-later，另有 libsoxr 与 PFFFT 声明。 |
| 构建工具 | [pyinstaller](https://pyinstaller.org/en/stable/license.html) 为 GPL-2.0 或更高版本，含打包例外。pyinstaller-hooks-contrib 见[构建钩子与运行时钩子条款](../notices/pyinstaller-hooks-contrib-LICENSE)。核对 bootloader 与实际嵌入代码。 |
| Qt 模块分别核对 | pyside6-essentials、PySide6-Addons、shiboken6。检查所用版本的 LGPL、GPL 或商业条款，尤其是下述插件。 |
| NVIDIA 专有条款 | nvidia-cublas-cu12、nvidia-cudnn-cu12。逐个核对实际复制的 DLL。 |

2026-12-29 复核 Windows 测试包。采用 [pip-licenses 的许可文件核对思路](https://github.com/raimon49/pip-licenses#with-license-file)，直接核对锁定环境的包文件和发行目录。CTranslate2、tokenizers 的 wheel 中未找到许可文本，按对应标签补入 [CTranslate2 4.9.4](https://github.com/OpenNMT/CTranslate2/blob/v4.9.4/LICENSE) 的 [MIT 声明](../notices/ctranslate2-LICENSE)和 [tokenizers 0.23.3](https://github.com/huggingface/tokenizers/blob/v0.23.3/LICENSE) 的 [Apache-2.0 全文](../notices/tokenizers-LICENSE)。[tqdm 声明](../notices/tqdm-LICENCE)取自 4.70.2 的 wheel，含 MIT 及 MPL-2.0 告知，仍需核对[对应源码](https://pypi.org/project/tqdm/4.70.2/#files)的提供方式。

Playwright 1.66.1 的 `driver/LICENSE`（含 Node.js）及 `driver/package/` 下的 LICENSE、NOTICE、ThirdPartyNotices.txt 与旧测试包逐件比对一致。新包还需复核驱动的嵌套声明和原生依赖。

faster-whisper 1.2.1 的 `assets/silero_vad_v6.onnx` 也随包存在，独立于下面的模型清单。本地 wheel 的模型与[上游文件](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/faster_whisper/assets/silero_vad_v6.onnx)的 Git blob 均为 `9febab9bc0aa5ae2b27e69243d813427212bfb36`。[转换记录](https://github.com/SYSTRAN/faster-whisper/pull/1373)说明基于 Silero VAD 6.0 重建。保留 [Silero](../notices/silero-vad-LICENSE) 和 [faster-whisper](../notices/faster-whisper-LICENSE) 的 MIT 声明。

### Windows 包的重点检查项

以下为早期测试包的检查结果。新包另按实际文件复核。

| 测试包所见 | 发布前处理 |
| --- | --- |
| `Qt6VirtualKeyboard.dll` 和 `qtvirtualkeyboardplugin.dll` 随包存在。[Qt Virtual Keyboard](https://doc.qt.io/qt-6/qtvirtualkeyboard-index.html)列明 GPLv3 或商业许可。 | 优先评估移除未使用的虚拟键盘模块和插件，并复测中日文输入、窗口和播放。若保留，需核实适用许可。其余模块按[Qt 的 LGPL 说明](https://www.qt.io/development/open-source-lgpl-obligations)等核对对应版本源码、署名和替换库的能力。包内商业许可说明文件不能证明已获商业授权。 |
| PySide6、OpenCV、PyAV 分别带入 FFmpeg 组件。检查 PE 导入表发现 `av.libs` 下的 avcodec 直接引用 x264、x265。 | 分别记录构建参数、链接库、版本及来源，对照 [FFmpeg 许可说明](https://ffmpeg.org/legal.html)和 [x265 说明](https://x265.readthedocs.io/en/master/introduction.html)。不能仅凭 Python 包声明或 DLL 内的 LGPL 字符串确定整组许可。补齐相应源码与说明，或换用能确认分发条件的构建并复测音视频。 |
| `gpu/cudnn64_9.dll` 与 `ctranslate2/cudnn64_9.dll` 的哈希不同。后者所在目录还含 `libiomp5md.dll`。 | 分别核查 [CUDA 条款](https://docs.nvidia.com/cuda/eula/index.html)、[cuBLAS](../notices/cuBLAS.txt)、[cuDNN](../notices/cuDNN.txt)及 Intel 运行库的实际版本、文件清单与再分发条件。不能确认时改为用户单独安装或构建无相关库的 CPU 包。资源脚本的 `--cpu` 只跳过 GPU 目录复制，打包配置仍收集 CTranslate2 动态库。 |

### 4.0.2 内部包复核

2026-12-29 用[候选包检查](构建与资源.md#候选包检查)复核内部 ZIP。对照 `542c9b6` 的公开文件和资源，并在 `31c6d6c` 的干净克隆复核。可信摘要为 `c038bf922f3518a8e8bde0026dbf7d55cf029f82db3b6f00174b99936a904f62`。559 个文件含 59 份 notices，两份 OCR 模型与清单一致。149 个 PE 映像均为 x64，主程序和 PYZ 合计 1,241 个入口及模块名。错误摘要被拒绝。

- 本包未发现 cuDNN、独立 GPU 库、Kim 或转写权重。CTranslate2 仍导入 `libiomp5md.dll`，需核实 Intel 及系统运行库来源和声明。
- Qt 虚拟键盘插件实际导入 `Qt6VirtualKeyboard.dll`。PyAV 的 avcodec 导入 x264 和 x265。Qt 多媒体也使用 FFmpeg，OpenCV 的视频组件包含 OpenH264 构建标记。须逐组核实适用条款、声明及源码。另核对专名词库与其余数据的许可范围。
- 以上仅为本次内部包的静态证据。公开前须用最终提交重建、复查全包和动态依赖，完成全新系统和真实下载测试。

### 4.6.6 内部包复核

2026-12-29 从独立快照 `7747dd1f3e18e674317f81b9654ed6140100ae34` 构建，按产品提交 `5a93555` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `68320b2a8afc0bff6052fa53842bd52fba91017edf300c381bbe10b4d82756f3`。共 559 个文件、149 个 x64 映像和 1,293 个入口及模块名，错误摘要被拒绝。Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍待分发审查，未上传此 ZIP。

### 4.6.5 内部包复核

2026-12-29 使用独立克隆中的候选快照 `3920062e1c30f309d0acaab64673bfc76545765c` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `5b1986e` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `39d93a6529e707d6a273092dfb1c789cb6fc66a51782da9371c3078413aacf3d`。共 559 个文件、149 个 x64 映像和 1,290 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.6.4 内部包复核

2026-12-29 使用独立克隆中的候选快照 `0d2a88edae9fdcb61399599a8306ee9beba08075` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `769199b` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `fd979a41f393eca2452db7d1719fed22184eab55dcbdf0a80e2eac53c250e489`。共 559 个文件、149 个 x64 映像和 1,285 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.6.3 内部包复核

2026-12-29 使用独立克隆中的候选快照 `cf9ec2ed61e1703a5da6e9dc1388656233b718e8` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `507a3af` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `810986ce3d0c70b2106d70ed871178b8f2e6444df183d75516e61a7a4dd4524b`。共 559 个文件、149 个 x64 映像和 1,284 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.6.2 内部包复核

2026-12-29 使用独立克隆中的候选快照 `90cc55e8bf5934f54498d59f59747a2cbb93ed64` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `154524a` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `cc1140381592e7de09b6ce65e0676b5ff4b9644edd192894f5b5ef7c1010b76b`。共 559 个文件、149 个 x64 映像和 1,284 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.6.1 内部包复核

2026-12-29 使用独立克隆中的候选快照 `673ede22fafd977e9af012d85fce10374eaa730b` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `74f542b` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `f0567e6d4c2a8c28d9c12f096602e72f0825c9d52c3fd4ed986fab677c32c469`。共 559 个文件、149 个 x64 映像和 1,282 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.6.0 内部包复核

2026-12-29 使用独立克隆中的候选快照 `8f648300c6366d2fa9c4d8a7e8c0e1c2e1e44d7e` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `10809a9` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `592fd435aad21b03a2304e6b8fe31f43389a09469138661c537902520c454f38`。共 559 个文件、149 个 x64 映像和 1,280 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.5.7.1 内部包复核

2026-12-29 使用独立克隆中的候选快照 `8df9a6f4e12d36802e7a550da5eab4c9706533a0` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `e2bdafe` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `186ab6c4496d174032add393d2edd421bc7e0e42e334281240b9a810943ea531`。共 559 个文件、149 个 x64 映像和 1,277 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.5.7 内部包复核

2026-12-29 使用独立克隆中的候选快照 `be3851f9978b7b2fa9b748c76c11cdf8d103ebd1` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `a7723d3` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `afe34c96cc17bec5bb0081e4a42bd8f5494a6615bbcb7f5a91e1e4ac509ec772`。共 559 个文件、149 个 x64 映像和 1,277 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.5.6 内部包复核

2026-12-29 使用独立克隆中的候选快照 `8da1c880111486d958b2d92dec9d89382ac7ca16` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `4530439` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `2614be5887d7706dde608b0150fa89bf6996a822e0ef7075bcc3fa829a83fed3`。共 559 个文件、149 个 x64 映像和 1,275 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.5.5 内部包复核

2026-12-29 使用独立克隆中的候选快照 `25b3f26adfaaa867eefcdcb918c86dd26158b97a` 构建，逐项对照程序源文件和 Windows 版本资源。产品推送后按 `55e147d` 的干净克隆执行[候选包检查](构建与资源.md#候选包检查)。本机 ZIP 的 SHA-256 为 `0cc6ed7286d61ab099986c90565b1230751a389804e276b6b0f7b4efcc7bb3aa`。共 559 个文件、149 个 x64 映像和 1,273 个入口及模块名，错误摘要被拒绝。

Qt 虚拟键盘、x264、x265 和 Intel OpenMP 仍在导入清单中。维持原有分发审查，未对外发包。

### 4.5.4 内部包复核

2026-12-29 使用独立临时克隆的候选快照 `57dbf728257915e30cf3f2893c85eda3e8e769b3` 构建。已逐项核对本版程序和版本资源，推送后再对照 `51bfb5d` 的干净克隆做[候选包检查](构建与资源.md#候选包检查)。本地 ZIP 的 SHA-256 为 `ed088bde27d65193cda436d98ff063a72d54ffa5de59c74f0e2d2a217e8a67b2`。共 559 个文件，149 个 x64 映像，1,269 个入口及模块名。错误摘要被拒绝。

仍检出 Qt 虚拟键盘、x264、x265 和 Intel OpenMP 的导入。沿用上列分发待办，另需核查词库来源和使用范围。此摘要仅供本机维护，未发布下载包。

## 另行获取的模型

3.6.5.2 测试包曾包含下表三组资源。[开发资源脚本](../scripts/resources.py)可从本地或网络补齐。4.0.1 [打包配置](../HoshiRadio.spec)只直接引用两份 OCR 权重。转写模型用[独立资源准备器](../src/resource_setup.py)从[固定修订](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/tree/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf)下载或本地导入。Kim 和可选 GPU 组件仅从已有目录导入。4.0.1 内部包曾含 CTranslate2 自带的 cuDNN，4.0.2 已限定 DLL 搜索路径并排除此文件，VC 和 UCRT 来源仍须核实。内部验收不代表已具备对外分发条件。

| 文件 | 证据与待办 |
| --- | --- |
| `model/` 下 5 个转写文件 | [faster-whisper-large-v3-turbo 模型卡](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo)标 MIT，另有 [OpenAI Whisper 声明](../notices/Whisper.txt)。记录实际下载修订号，核对转换权重、分词器和配置文件各自的声明。 |
| PP-OCRv4 检测与识别 ONNX | 来自 [rapidocr-onnxruntime 1.4.4](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/) 的 wheel。两个文件的 SHA-256 与 [RapidOCR 固定版清单](https://github.com/RapidAI/RapidOCR/blob/7273a2a8f96ec140036b21888f7256e4d035078f/python/rapidocr/default_models.yaml#L312-L330) 中的检测及识别模型相符。[上游声明](https://github.com/RapidAI/RapidOCR/blob/7273a2a8f96ec140036b21888f7256e4d035078f/python/MODEL_LICENSES.md#L143-L170)涵盖转换后的模型，适用 Apache-2.0。分发时保留[模型声明](../notices/RapidOCR-models-LICENSE.txt)、[许可全文](../notices/tokenizers-LICENSE)与[来源及转换说明](../notices/HoshiRadio.txt)。字典和字体单独核对。 |
| `Kim_Vocal_2.onnx` | [下载镜像](https://huggingface.co/aaatmy/uvr-mdx-net-onnx)及[作者讨论](https://github.com/KimberleyJensen/kmdx-net_music-source-separation/issues/3)不足以确认该权重可随本项目再分发。取得明确依据前建议公开包排除此文件，保留按需导入或关闭分离功能的路径。 |

## 发布验收

- [ ] 对目标提交执行 `git ls-files`，复查源码、图片、基础词表、改编数据和署名。另核对拟公开的历史、标签及附件，不包含个人数据、凭据、私有配置或无授权资源。
- [ ] 在干净目录按[构建说明](构建与资源.md)重建，导出依赖、EXE 内嵌模块、外部文件及哈希清单。按实际文件复查 DLL 的导入关系、插件与模型。`resources.py --check` 仅覆盖模型清单。
- [ ] 对每项保留的第三方内容记录来源、版本或修订号、许可与必要的源码获取方式。将所需的署名、改动、声明和许可全文随成品交付。仍无法核实的项目单列并在发布物中移除或替换。
- [ ] 解压最终候选包，使用隔离测试资料验证离线启动、词典、输入法、播放、转写、OCR、分离功能及缺失资源提示。升级测试只用合成数据，确认不会覆盖已有词库与学习记录。保存验收结果及未解决事项。
