# Bounce

**对话式 AI 广告创作工作台** · V5.4W · Windows · [MIT](LICENSE)

用一句话描述想拍的短片。Bounce 可以查找参考作品、分析镜头、提出创意，和你一起确定画面，再准备图片和视频生成请求。你可以随时提出修改意见，也可以把具体的创作选择交给 Agent。

[主线 V5.4W](https://github.com/a2766729885-maker/bounce/tree/main) · [导演创作 V5.4T](https://github.com/a2766729885-maker/bounce/tree/v5.4t) · [参考共选 V5.4V](https://github.com/a2766729885-maker/bounce/tree/v5.4v)

## 界面预览 · 《最后一声，我来》

[查看完整案例](docs/last-bell/README.md)　·　[分镜与审片](docs/last-bell/shots.png)　·　[视频草稿](docs/last-bell/settings.png)

[![Bounce 深色工作台，用户提出圣诞广告需求，Agent 在对话里展示红袖与银铃的概念画面](docs/last-bell/workspace.png)](docs/last-bell/README.md)

**15 秒里，谁唱最后一声？** 她拨响三只银铃，红袖上的三道白纹随动作展开。等到下一拍，她一把托住铃，自己唱出最后一音。手一松，铃又抢答了一声。

这是用 V5.4T 制作的 adidas Originals 非官方概念提案。图中为 AI 静态试帧，视频草稿尚未提交。点击上图可查看参考取舍、三个镜头和试帧后的修改。

<details>
<summary>查看 V5.4W 浅色首页 · 输入需求、添加素材或从创作灵感开始</summary>

![Bounce 浅色首页，含对话输入框、素材入口和四个灵感示例](docs/home.png)

</details>

## 从一条需求开始

> 给一家独立咖啡店做一支 15 秒广告。想拍出早高峰里难得的一分钟安静。先让我选创意和主参考，暂不生成图片和视频。

- **找参考**　可以从零开始，也可以带上商品图、场景或已有视频。Agent 结合创作问题找作品，在可访问的片源上抽帧、复看局部片段。
- **一起决定怎么拍**　比较创意、主参考和视觉方向。直接说「我只喜欢这张的光线，保留人物动作，换个空间」，让 Agent 在原项目里调整。
- **检查方案**　在参考板和分镜里查看景别、动作、机位和节奏。展开每轮记录，可以区分哪些图用于研究，哪些作为附件发给了模型。
- **控制生成**　图片可以逐批确认或设置自动出图额度。视频先展示可编辑的草稿，可调整模型、时长、提示词及参考素材，确认后才提交。可以暂缓某一段，后续回到对话继续改稿。

## 本地运行

本仓库提供 V5.4W 的独立 Web 版本。建议使用 Windows 11、64 位 Python 3.13、Node.js 24（含 npm）和 Microsoft Edge。公开网页取景和本地 Three.js 渲染使用 Edge，部分排版与剪辑功能依赖 Windows 字体和进程接口。

### 1. 安装

在 PowerShell 中执行以下命令。

```powershell
git clone https://github.com/a2766729885-maker/bounce.git
cd bounce
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --prefix frontend
Copy-Item .env.example .env
```

如果没有安装 Python 启动器，可用本机的 Python 3.13 解释器替代 `py -3.13`。已有 `.env` 时保留原配置。

### 2. 配置模型

用文本编辑器打开仓库根目录的 `.env`。只想查看界面或运行离线测试时可以留空。

| 配置项 | 用途 |
| --- | --- |
| `OPENAI_OFFICIAL_API_KEY` | 开始创作时需要。对话、检索和生图使用 OpenAI API。 |
| `TVC_88_VIDEO_KEY` | 可选。连接 88API 查询视频模型并提交用户确认过的任务。 |
| `TVC54W_CHAT_MODEL` | 支持 Responses API、工具调用与读图的主模型。按自己账号的权限选择。 |
| `TVC54W_SEARCH_MODEL`、`TVC54W_IMAGE_HOST_MODEL` | 分别指定执行搜索和调用生图工具的模型。留空时沿用主模型。 |
| `TVC54W_IMAGE_MODEL` | 生图模型。 |
| `TVC54W_REASONING_EFFORT`、`TVC54W_BACKGROUND` | 设为 `off` 可省略推理强度，后台模式设为 `0` 可使用同步响应。 |
| `TVC54W_IMAGE_LIMIT` | 单次生图的参考附件数量上限，默认 8，可设 1–16。实际还受服务商限制。 |

[配置示例](.env.example)沿用开发环境的模型名称。模型可用性取决于各自的 API 账号。修改模型设置后重启后端并新建项目，已有项目沿用创建时保存的模型配置。

### 3. 启动

在仓库根目录打开两个 PowerShell 窗口。第一个运行后端。

```powershell
.\.venv\Scripts\python.exe -m server
```

第二个运行前端。

```powershell
npm.cmd run dev --prefix frontend
```

打开 [Bounce 工作台](http://127.0.0.1:3040)。[后端状态](http://127.0.0.1:2043/tvc/health) 应显示 `5.4W`。关闭服务时在两个终端分别按 `Ctrl+C`。

## 使用边界

- **费用**　发送需求可能产生对话、读图和搜索费用。自动出图开关默认关闭。视频授权独立于出图授权。停止本地任务无法撤销服务商已接收的请求。
- **数据**　项目记录及素材保存在 `agent/runs/`，参考缓存保存在 `agent/backend/.references/`。使用在线模型和搜索时，请求内容、相关素材或检索词会发送给相应服务。请只使用有权处理的素材。勿将密钥放入前端、提交记录或问题截图。
- **运行范围**　工作台只监听本机回环地址，面向单机使用。公开播放器的地区、登录和播放限制可能导致无法取得画面。没有可用的视频服务时，可以先研究参考和制作分镜。
- **发布范围**　仓库保留独立运行的工作台、Agent 和内置 Studio 工具。历史版本、个人项目、下载的参考素材与依赖本机插件的 Illustrator 桥接未随仓库分发。

## 代码与创作方法

[Agent 循环](agent/loop.py)管理工具调用、任务恢复和授权。[上下文构建](agent/guidance.py)根据当前项目加载方法，模型也可按需调用 `load_skill`。五份创作方法可以分别阅读和修改。

| Skill | 解决的问题 |
| --- | --- |
| [参考检索](agent/backend/skills/scout-creative-references/SKILL.md) | 应当找什么作品，如何写检索词和比较候选？ |
| [导演设计](agent/backend/skills/tvc-direction/SKILL.md) | 如何把参考中的叙事、运镜、剪辑转成这支片子的选择？ |
| [视觉美术](agent/backend/skills/visual-direction/SKILL.md) | 如何确定商品、服装、空间、光色与调度？ |
| [AI 制作](agent/backend/skills/ai-production/SKILL.md) | 如何组织素材和提示词，选择分段、整段或本地合成？ |
| [审片](agent/backend/skills/review-frame/SKILL.md) | 生成结果偏离目标时，应该修改制作方法还是创意方案？ |

[前端](frontend/src/components/thread/)使用 Next.js。[本地服务](server/tvc_web.py)提供项目读写、进度和草稿接口。[Studio](agent/studio_mcp.py)通过 MCP 提供本地图片处理、时间线剪辑和三维渲染工具。

## 验证

从仓库根目录运行。离线测试使用模拟模型响应和临时文件，部分集成用例会启动本地 Edge 与 FFmpeg。两个依赖历史项目的回放用例默认跳过。

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest server.test_local
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s agent
npm.cmd run build --prefix frontend
```

## 许可证

Bounce 以 [MIT](LICENSE) 发布。保留的上游许可包括 [LangChain](licenses/langchain.txt)、[Agent Chat UI](licenses/agent-chat-ui.txt) 和 [Three.js](agent/vendor/three/LICENSE)。第三方模型、服务及用户导入的素材各自适用其原有条款。
