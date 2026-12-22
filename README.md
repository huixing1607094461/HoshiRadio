# 絵星☆放送部

**HoshiRadio · 绘星的日语影音精听工具**  
Windows x64 · Python 3.12 · PySide6 · **3.4.3** · 原名莲听

把喜欢的 LoveLive! 生放送回放、广播、综艺和演唱会 MC 变成可以反复听、逐句查、回到原片复习的日语教材。界面和讲解使用简体中文，适合刚学完五十音的学习者。

## 桌面版 3.4.3

[查看更新日志](CHANGELOG.md) · [操作手册](docs/使用说明.md)

从安装目录启动 **HoshiRadio.exe**。窗口标题为「絵星☆放送部 3.4.3  ·  视频精学」。视频窗口会显示下载进度。「讲解设置」按服务加密保存 API Key、接口地址和模型。主窗口按空格播放或暂停，↑ ↓ 调音量，← → 切换台词。

从旧版原地升级时保留原安装目录、媒体路径及学习数据。程序仍使用独立的 Edge 登录配置，旧版快捷方式可以移除。源码仓库不包含已打包的 EXE，构建方法见下文。

## 试着听懂一句话

拖入本地视频，先选一段 20～40 秒的对白。按 **F8** 遮住字幕，听不清时点「重听」，再按住「按住看答案」。

例如听见「コメントにぜひ書いてみてください」，单击「書い」查看原形「書く」，拖选「書いてみてください」查看「～てみる」和「～てください」怎样组合。收藏这个表达后，在「今日复习」里先听原声，再揭晓答案。

| 想做什么 | 在哪里操作 |
| --- | --- |
| 导入节目 | 拖入音视频，或粘贴 B 站录播链接。下载 MP4 后可选视频精学、仅分析音频或稍后学习 |
| 核对原话 | 对照听写、中文 OCR 和企划词库。橙色标记提示疑点，单句重识别后回听确认 |
| 查词和看语法 | 本地 Sudachi 分词、汉字注音、217,506 条日汉词条、48 条句型匹配规则 |
| 练习听力 | 逐句停、单句循环、A–B 循环、变速和字幕偏移 |
| 积累和复习 | 收藏词语、语块和整句，保留音频片段。导出日语 SRT 和讲解 TXT |

**原声是校对依据。** 字幕翻译可能有省略或意译。多人抢话、人名和节目花字容易出错，语法提示也可能误匹配。请在确认前回听。AI 讲解为可选功能。

## 从源码运行

使用 Windows 11 x64 和 Python 3.12 x64，以下 PowerShell 命令在仓库根目录执行。基础查词测试仅用 Python 标准库。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r src/requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

模型和 GPU 动态库未提交。下面两种方式任选一种准备资源。

**已有莲听 3.4.1 安装目录**，把示例路径换成包含 model 和 assets 的目录。此脚本只复制模型及 GPU 库，已有自定义词库会保留。

```powershell
.\.venv\Scripts\python.exe scripts/resources.py --from-dir ..\Hasu34
```

**新电脑**可从上游下载模型。建议先选 CPU 运行。在线资源版本若有变化，脚本会在校验失败时停止，详见[构建与资源](docs/构建与资源.md)。

```powershell
.\.venv\Scripts\python.exe scripts/resources.py --download
```

核对资源并启动应用。

```powershell
.\.venv\Scripts\python.exe scripts/resources.py --check
.\.venv\Scripts\python.exe src/Hasu.py
```

## 隐私和使用范围

- 本地文件可离线分析。B 站功能需要 Edge 和网络，仅保存你有权下载的内容。可用画质由网页实际提供的播放轨道决定。
- 默认记住登录，使用独立 Edge 配置。共用电脑请在登录前取消勾选。云端校对或讲解会发送台词、上下文、字幕参考和词条，可能产生费用。
- 仓库不含私人视频、学习记录、登录资料、API 密钥或打包程序。迁移时单独备份 lessons、收藏.sqlite3、自定义词库.tsv 和原始媒体。请勿上传整个安装目录。
- 这是个人学习项目，与 LoveLive! 官方无隶属关系。第三方代码及数据保留各自许可，见 [notices](notices)、[词库许可](assets/LICENSE-DATA)和 [RoseSI 许可](src/RoseSI-LICENSE.txt)。

[操作手册](docs/使用说明.md) · [构建与资源](docs/构建与资源.md) · [源码](src)

