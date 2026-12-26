<h1 align="center"><img src="frontend/src/app/icon.svg" width="38" height="38" align="absmiddle" alt=""> Bounce</h1>

<p align="center">
  <strong>对话式 AI 广告创作工作台</strong><br>
  从一句想法开始，和 AI 一起挑参考、设计分镜、修改画面，确认后再生成视频。
</p>

<p align="center">
  <a href="docs/last-bell/README.md">创作案例</a>　·　<a href="#本地运行">本地运行</a>　·　<a href="#代码与创作方法">Agent 设计</a>
</p>

![Bounce 深色首页，可输入创意、添加素材，或从运动时尚、香氛、汽车与手绘动画四个示例开始](docs/home-dark.png)

<details>
<summary>查看浅色首页</summary>

![Bounce 浅色首页，白色背景与绿色主题](docs/home.png)

</details>

## 创作案例 · 《最后一声，我来》

**adidas Originals** · 15 秒圣诞提案 · 非官方

怎样让观众记住红外套上的三道白纹？在这版构想里，宋雨琦伸手拨响三只银铃，袖纹随手臂展开。下一拍，她托住铃，抢唱最后一个音。刚一松手，铃又响了一声。

![《最后一声，我来》的完整对话界面，包含用户需求、初步创意、红袖与银铃的 AI 静态试帧和改稿输入框](docs/last-bell/workspace.png)

**这张 AI 试帧为什么留到第 9 秒？** 开场就让她托住铃，会提前揭晓抢唱的动作。Bounce V5.4T 把这张图用作第三个镜头的构图参考，前两镜先让观众听见一只铃，再看清三只铃的位置。

[**完整案例 →**](docs/last-bell/README.md)　[分镜表](docs/last-bell/README.md#分镜表)　[视频草稿（未提交）](docs/last-bell/README.md#视频草稿)

## 和 Bounce 一起创作

- **找参考**　带上自己的素材，或让 Agent 搜索广告片和摄影作品。它可以逐秒抽帧、复看局部片段，分析动作和剪辑节奏。
- **定方向**　比较创意、主参考和视觉方向，选图或直接说出偏好。例如「只留这张图的侧光，把影棚换成夜里的街角」。
- **看依据**　在参考板和分镜表里查看每个镜头的景别、机位和切点。展开决策记录，看看哪些图用于研究，哪些随请求发给了生成模型。
- **改草稿**　图片可以逐批确认或设置自动出图额度。视频提交前可以换参考图、改提示词和生成参数，也可以暂缓某一段，回到对话继续改。

## 本地运行

**主线 V5.4W（当前分支）** · [导演创作 V5.4T](https://github.com/a2766729885-maker/bounce/tree/v5.4t) · [参考共选 V5.4V](https://github.com/a2766729885-maker/bounce/tree/v5.4v)

建议使用 Windows 11、64 位 Python 3.13、Node.js 24（含 npm）和 Microsoft Edge。公开网页取景和本地 Three.js 渲染使用 Edge，部分排版与剪辑功能依赖 Windows 字体和进程接口。

只体验界面时，可以先跳过[模型配置](#2-配置模型)，安装后直接[启动工作台](#3-启动)。实际调用模型可能产生费用。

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
