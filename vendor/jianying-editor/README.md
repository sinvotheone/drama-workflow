# 剪映草稿库

`pyJianYingDraft/` 来自 [jianying-editor-skill](https://github.com/harveyzhang/jianying-editor-skill/tree/f9201074189649c7e37ac53c6ce0d157b26dc5a3/scripts/vendor/pyJianYingDraft) 的 `f9201074189649c7e37ac53c6ce0d157b26dc5a3` 版本。保留了草稿模板、时间线、素材和序列化模块。

本项目移除了 Windows 客户端自动化入口，并为 `VideoMaterial` 增加了传入已读取的视频信息的参数，以便复用项目已有的 PyAV。调用入口在 `backend/services/jianying_worker.py`。

上游 skill 的 [MIT 许可证](LICENSE) 和底层库的 [Apache 2.0 许可证](pyJianYingDraft/LICENSE) 均随源码保留。上游改动记录见 [UPSTREAM-NOTES.md](UPSTREAM-NOTES.md)。
