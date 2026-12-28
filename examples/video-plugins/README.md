# 视频插件开发指南

在视频渠道编辑器点击「查看源码」，可对照当前插件、插件基类和 [plugin-example.py](./plugin-example.py)。将示例另存为插件目录下的 main.py，并按文件开头的说明创建 manifest.json。分镜页按所选渠道加载已启用的插件，目前使用参考图模式。

## 本地试用

1. 把 `local-demo` 整个目录复制到设置 → 模型服务 → 视频插件显示的目录。开发环境默认是 `data/plugins/video/local-demo/`。
2. 点击「重新扫描」，检查来源后启用「本地演示」。演示只读取两个固定模型，不发出网络请求。
3. 新增视频渠道，选择演示协议，Base URL 填 `https://example.org`，密钥留空。按「从插件读取模型」，勾选需要的模型，保存。
4. 「测试连接」沿用通用的模型端点探测，会访问网络。离线演示无需执行这一步。

## 入口与信任

每个目录放一个 `manifest.json` 和一个 `main.py`，可以附带本地模型数据。参考同目录的示例。插件 ID 应保持稳定且唯一，渠道用它查找插件。接口版本为 1。主程序会校验清单和入口文件指纹，更新任一文件后需重新扫描并确认启用。请勿修改自动生成的 `enabled-video.json`。

插件是进程内 Python 代码，拥有后端进程的文件和网络权限。只安装可信插件。指纹仅覆盖清单和入口，不能验证作者或外部依赖。启用、重启和重新加载时可能执行模块顶层代码，避免在模块顶层发请求、创建线程或修改文件。停用会阻止新调用，无法撤销已经执行的代码。

## API v1

从 `backend.plugins` 导入类型。入口导出 `class Plugin(VideoPlugin)`，沿用基类构造器。通过 `self.context.connection.base_url` 和 `self.context.connection.api_key` 获取当前渠道的连接信息。用 `self.context.directory` 读取本地数据文件。当前版本使用单文件 Python 入口和主程序依赖，不自动安装依赖。不要在代码或清单中写密钥。

| 同步方法 | 约定 |
| --- | --- |
| `get_models()` | 返回 ID 唯一的 VideoModel 列表。固定配置、远程读取或合并由插件决定。 |
| `validate_request(request, model)` | 可选。通用校验后、整批入队前执行，失败时抛出带有安全提示的 ValueError。 |
| `prepare_references(request)` | 依据模型和模式处理图片、视频、音频。保留素材顺序，返回提交用的渠道字段字典。 |
| `submit(request, media)` | 只提交一次，返回远程任务 ID。提交状态未知时禁止自动重复扣费请求。 |
| `query(task_id)` | 查询一次并返回 TaskResult。状态为 queued、running、completed、failed，进度为 0 到 100，失败需说明原因。 |
| `download(result, output_path)` | 将成片写入指定文件。仅对可信渠道地址附带密钥，外部下载链接不携带密钥。 |

能力表以每个模型为单位。模式支持 text、reference、first_frame 和 first_last_frame。时长以秒计，比例、分辨率和时长使用可选值列表。未声明的各类素材数量上限默认为 0，首尾帧也占用图片数量。提交前可通过 `request.validate_for(model)` 检查通用限制，渠道的额外限制由插件检查。

设置页通过 get_models 读取并保存勾选的模型 ID。分镜页使用已启用的插件处理参考素材、提交任务、查询状态并下载结果。需要公共上传服务的插件可使用下文的接口。


## 共享上传服务

在插件的 prepare_references 中可以按参考项顺序获取 TOS 链接。

```python
def prepare_references(self, request):
    uploads = self.context.uploaders
    return {"image_urls": [uploads.upload("tos", ref.path).url for ref in request.references]}
```

用户在「设置 → 任务与上传」填写区域、Endpoint、存储桶和密钥。需要上传和读取对象的权限。内置天悦插件使用自己的图床，无需配置 TOS。插件发起 HTTP 请求时可用 self.context.request_timeout 作为超时秒数。

同一存储配置下，内容和扩展名相同的文件可跨项目复用。接近过期时，TOS 会检查对象并重新签名，只有对象丢失时才重新上传。清除密钥只删除本机 TOS 缓存，云端 drama-workflow/ 中的文件可通过存储桶生命周期管理。数据库包含明文密钥和临时链接，请妥善保管，避免记录完整链接。

### 自定义图床

在 prepare_references 中调用 self.context.uploaders.upload_custom(provider, account_id, path, uploader)。回调接收 Path，返回 backend.uploaders.UploadResult(url, object_key=None, expires_at=None)，时间为 Unix 秒。provider 使用独立名称，account_id 按网关、账号与转换方式隔离，存储时会哈希。多个任务可能共用同一个插件实例，避免将单个任务的素材存在实例字段中。

模型可通过 Capabilities 的 upload_notice 和 note 向用户说明上传目的地和限制。分镜页只列出 modes 包含 reference 且 max_images 大于零的已选模型。运行时检查所有选中分镜后才提交。

## 器灵统一视频协议

复制 qiling-seedance 文件夹到视频插件目录。重新扫描，查看源码并启用后，新增视频渠道，选择 Qiling · 器灵，填写 https://api.qilingze.com 和 API Key。从插件读取模型，勾选并保存。账号模型与统一能力表取交集，原协议专属型号不会出现。渠道未验证的模型会显示提醒。

首版分镜使用图片参考。https 型号需先在「任务与上传」设置 TOS。qiling_image 和 cb_r2 型号使用器灵文档中的 /qiling-reference-upload，后者仍需实测确认。提交、查询使用版本 1，下载只对本站对应任务的 content 地址携带密钥。任务暂停后可继续查询下载，无需重新提交。
