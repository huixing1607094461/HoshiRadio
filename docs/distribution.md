# 4.0.0 开源准备与第三方分发清单

核查日期为 2026-12-28。基线为提交 `bde3b16` 与 3.6.5.2 Windows 测试构建。项目自有源码及 386 条基础释义采用 [MIT 许可](../LICENSE)，第三方代码、数据、模型和二进制各按相应条款处理。按[开发计划](roadmap.md)，**源码公开前须处理仓库中的待核实项，4.0.4 公开测试前还须按新包重新验收。**

| 范围 | 核查结果 |
| --- | --- |
| Git 跟踪内容 | 包括源码、构建脚本、下表 6 个 `assets` 文件、[词库模板](../词库模板.tsv)、[第三方声明](../notices)及 RoseSI 许可。模型权重、GPU 运行库、虚拟环境和成品程序另行获取或构建。 |
| Windows 测试包 | 对照 [打包配置](../HoshiRadio.spec)、[资源脚本](../scripts/resources.py)和测试产物。6 个素材与数据文件、53 个 notices 文件、1 个 RoseSI 许可文件逐一核对 SHA-256 一致，[模型清单](../scripts/models.json)中的 8 个文件也全部匹配。哈希用于核对内容，分发权限须另查。 |
| 外部环境 | [安装脚本](../scripts/setup.ps1)按 [依赖表](../src/requirements.txt)安装 44 项固定版本。构建环境与清单一致，最终入包范围要看 EXE 内嵌模块、插件和 DLL。系统浏览器、用户节目、个人词库、学习数据、凭据均排除在公开发布物之外。 |

本次新增[项目许可](../LICENSE)与[随包素材说明](../notices/HoshiRadio.txt)。今后使用资源脚本导出目录时两者一并复制，表中 53 份声明是本次调整前的测试包记录。已用临时目录验证导出结果，尚未据此重建公开包。

## 源码仓库先核对

| 对象与来源 | 现有许可和分发位置 | 公开前需补齐 |
| --- | --- | --- |
| [系统音频环回](../src/audio.py) | 早期版本记录指向 [RoseSI 的 app/audio.py](https://github.com/VeillessRose/Live-interpreter/blob/b50244d8ad75db176cd8ed67051b3c4819df788f/app/audio.py)。提取环回功能并精简配置和采集模式。现版源码与早期版本哈希一致。 | 仓库与测试包均有 [RoseSI 贡献者的 MIT 声明](../src/RoseSI-LICENSE.txt)，后续分发保留全文。 |
| `assets/terms.json`、[LICENSE-DATA](../assets/LICENSE-DATA) | 仓库及包均有。音乐和成员资料改编自 [AuroraCaelum/TakasakiInfo](https://github.com/AuroraCaelum/TakasakiInfo/tree/5db8ce032980e56ab9c477df1922b79decca8c2c)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。筛选、整合名称与读音并补充别名等，详见[数据与许可](使用说明.md#数据与许可)。 | 将作者、来源、许可链接和改动说明随包提供。操作手册列出[成员官网](https://www.lovelive-anime.jp/hasunosora/member/)与[资料站](https://wikiwiki.jp/llll_wiki/)。仍需逐项核对补录成员、别名与来源的对应关系及使用范围。 |
| `assets/ja-zh.sqlite3` | 仓库及包均有。来自 EDRDG 的 JMdict 及 Y1Z 的 [Tomoshi v2026-11-16](https://github.com/tomoshi-app/tomoshi-dict-data/releases/tag/v2026-11-16)。改编数据库使用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。 | 保留[词典署名与改编说明](../notices/日汉词典-CC-BY-SA-4.0.txt)。更新数据时同步来源、版本、改动与相同方式共享声明。 |
| `assets/日中词典.txt` | 仓库及包均有，[精读模块](../src/practice.py)使用的基础释义表，3.1 开发时从常见词形整理短释义，386 条与当时形成的文本逐行相符。作者于 2026-12-28 确认采用 MIT。 | 随附项目版权和许可声明。与后续引入的扩展词典分开，排除用户自定义词库。 |
| `assets/rainbow-feather.png`、`assets/HoshiRadio.ico` | 仓库及包均有，ICO 也嵌入程序。原始彩羽图由项目作者原创，借助图像生成工具改编为 3.5.4.4 背景，3.5.5.3 再由背景改编图标。已与生成记录核对 PNG，ICO 的 17 个尺寸与制作输出一致。 | 作者于 2026-12-28 允许本项目公开分发两份改编素材。保留[素材说明](../notices/HoshiRadio.txt)，图片不在 MIT 授权内。见[品牌资源](构建与资源.md#windows-品牌资源)。 |
| [短信函数](../supabase/functions/hoshi-bind-sms/index.ts) | 源码引用 `npm:standardwebhooks@1.1.1`，[JavaScript 包元数据](https://github.com/standard-webhooks/standard-webhooks/blob/main/libraries/javascript/package.json)标明 MIT。函数单独部署，桌面包不含此服务端运行环境。 | 发布函数源码时保留依赖说明。若打包依赖，另核该版本和传递依赖许可。禁止夹带部署密钥或账号名单。 |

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

测试包 EXE 内能看到 CTranslate2、tokenizers、tqdm 等模块。当前 `notices/` 缺少这三项的独立同名声明，应连同包内 `.dist-info` 核对是否已有完整版权、许可证、NOTICE 和源码获取说明，缺项补齐。测试包还包含 `playwright/driver/node.exe`，需保留 Node.js 和 Playwright 驱动自身的许可。

### Windows 包的重点检查项

| 测试包所见 | 发布前处理 |
| --- | --- |
| `Qt6VirtualKeyboard.dll` 和 `qtvirtualkeyboardplugin.dll` 随包存在。[Qt Virtual Keyboard](https://doc.qt.io/qt-6/qtvirtualkeyboard-index.html)列明 GPLv3 或商业许可。 | 优先评估移除未使用的虚拟键盘模块和插件，并复测中日文输入、窗口和播放。若保留，需核实适用许可。其余模块按[Qt 的 LGPL 说明](https://www.qt.io/development/open-source-lgpl-obligations)等核对对应版本源码、署名和替换库的能力。包内商业许可说明文件不能证明已获商业授权。 |
| PySide6、OpenCV、PyAV 分别带入 FFmpeg 组件。检查 PE 导入表发现 `av.libs` 下的 avcodec 直接引用 x264、x265。 | 分别记录构建参数、链接库、版本及来源，对照 [FFmpeg 许可说明](https://ffmpeg.org/legal.html)和 [x265 说明](https://x265.readthedocs.io/en/master/introduction.html)。不能仅凭 Python 包声明或 DLL 内的 LGPL 字符串确定整组许可。补齐相应源码与说明，或换用能确认分发条件的构建并复测音视频。 |
| `gpu/cudnn64_9.dll` 与 `ctranslate2/cudnn64_9.dll` 的哈希不同。后者所在目录还含 `libiomp5md.dll`。 | 分别核查 [CUDA 条款](https://docs.nvidia.com/cuda/eula/index.html)、[cuBLAS](../notices/cuBLAS.txt)、[cuDNN](../notices/cuDNN.txt)及 Intel 运行库的实际版本、文件清单与再分发条件。不能确认时改为用户单独安装或构建无相关库的 CPU 包。资源脚本的 `--cpu` 只跳过 GPU 目录复制，打包配置仍收集 CTranslate2 动态库。 |

## 另行获取的模型

当前 [资源脚本](../scripts/resources.py)支持从既有资源目录复制或联网获取。打包配置直接引用下方 3 个 ONNX 文件，转写模型由资源步骤补齐。三组文件都已进入所查测试包。若决定改成用户自行获取，需要同步调整打包配置、资源脚本、功能不可用提示和测试。

| 文件 | 证据与待办 |
| --- | --- |
| `model/` 下 5 个转写文件 | [faster-whisper-large-v3-turbo 模型卡](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo)标 MIT，另有 [OpenAI Whisper 声明](../notices/Whisper.txt)。记录实际下载修订号，核对转换权重、分词器和配置文件各自的声明。 |
| PP-OCRv4 检测与识别 ONNX | 来自 [rapidocr-onnxruntime 1.4.4](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/) 的 wheel。软件包标 Apache-2.0，需继续追溯 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) 原始权重和转换文件的发布条件。 |
| `Kim_Vocal_2.onnx` | [下载镜像](https://huggingface.co/aaatmy/uvr-mdx-net-onnx)及[作者讨论](https://github.com/KimberleyJensen/kmdx-net_music-source-separation/issues/3)不足以确认该权重可随本项目再分发。取得明确依据前建议公开包排除此文件，保留按需导入或关闭分离功能的路径。 |

## 发布验收

- [ ] 对目标提交执行 `git ls-files`，复查源码、图片、基础词表、改编数据和署名。另核对拟公开的历史、标签及附件，不包含个人数据、凭据、私有配置或无授权资源。
- [ ] 在干净目录按[构建说明](构建与资源.md)重建，导出依赖、EXE 内嵌模块、外部文件及哈希清单。按实际文件复查 DLL 的导入关系、插件与模型。`resources.py --check` 仅覆盖模型清单。
- [ ] 对每项保留的第三方内容记录来源、版本或修订号、许可与必要的源码获取方式。将所需的署名、改动、声明和许可全文随成品交付。仍无法核实的项目单列并在发布物中移除或替换。
- [ ] 解压最终候选包，使用隔离测试资料验证离线启动、词典、输入法、播放、转写、OCR、分离功能及缺失资源提示。升级测试只用合成数据，确认不会覆盖已有词库与学习记录。保存验收结果及未解决事项。
