# Drama Workflow

一个面向 AI 短剧制作的本地工作台。从资产卡和分镜提示词开始，批量生成素材、管理分镜视频版本，最后把选中的片段交给剪映继续剪辑。

## 工作流程

1. **新建项目**，上传 Markdown 资产卡和分镜提示词。资产卡自动提取角色、场景和道具，分镜文档按 `## 区块1`、`## 区块2` 等二级标题划分。
2. **管理资产**，编辑生图提示词、手动补充资产、为角色上传声音参考，并批量生成图片。
3. **生成分镜**，核对参考素材和声音，编辑分镜提示词，再单条或批量生成视频。任务中心可查看状态、重试失败任务，以及继续查询暂停的视频任务。
4. **选片与交付**，预览并切换分镜视频版本，按分镜顺序将当前选用版导出为可编辑的剪映草稿。

## Windows 启动

需要 Python 3.12 和 Node.js 22.12+（推荐使用 Node.js 24）。在项目根目录安装依赖并启动。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run desktop
```

`desktop` 会构建 Vue 前端并启动 Electron。Electron 会自动启动本地 FastAPI 服务。

开发时也可以打开两个终端，分别运行 `npm.cmd run dev:api` 和 `npm.cmd run dev`。浏览器访问 Vite 输出的地址，默认是 `http://127.0.0.1:5173`。

## 下载 Windows 安装版

前往 [GitHub Releases](https://github.com/sinvotheone/drama-workflow/releases) 下载 Windows x64 安装程序。安装版自带 Electron 和 Python 后端，可直接启动。剪映草稿仍需用剪映专业版打开。

安装版默认把用户数据保存在 `%LOCALAPPDATA%\DramaWorkflow`。开发环境的 `data/` 不会打入安装包或自动迁移。可在安装版的「设置 → 应用更新」检查、下载并安装 GitHub Releases 上的新版本。

维护者可在 Windows x64 上运行 `npm.cmd run dist:win` 构建安装包。构建机需要前文所列开发环境和网络连接，产物位于 `release/`。

## 渠道配置

首次生成前，在「设置 → 模型服务」配置服务地址、密钥和可用模型。

- 生图提供 GPT Image JSON 协议。
- 视频内置天悦插件，并提供器灵 Seedance 示例。可以通过 [视频插件开发指南](examples/video-plugins/README.md) 接入其他渠道。
- 根据渠道需要，在「设置 → 任务与上传」配置并发、请求超时、轮询间隔和 TOS。天悦使用渠道自带的图床。

## 导出到剪映

草稿生成模块已随项目提供。打开和编辑草稿需要安装剪映专业版。

1. 在「设置 → 数据存储」填写剪映正在使用的草稿根目录。
2. 在分镜页点击「导出到剪映」，确认选用版本和缺失分镜。应用会新建草稿，将可用视频按顺序放在主轨，保留独立片段和原声。

每次导出都会创建独立草稿，已有草稿可以继续手工剪辑。环境准备详见 [剪映草稿导出](剪映草稿导出.md)。

## 本地数据与测试

开发环境默认将数据库和项目文件保存在 `data/`。项目目录可以在存储设置中修改，此设置只影响之后创建的项目。数据库可能包含渠道密钥和临时素材链接，请妥善保管。

```powershell
npm.cmd run build
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests
```

剪映草稿集成测试使用临时目录，不会写入你配置的剪映草稿目录。
