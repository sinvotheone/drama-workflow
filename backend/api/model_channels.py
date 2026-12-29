from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, TypeAdapter

from backend.plugins import VideoModel
from backend.plugins.registry import VideoRegistry
from backend.protocols.base import Connection

from backend.api.dependencies import DatabaseConnection
from backend.db import model_channels as channel_db
from backend.protocols.registry import catalog, resolve_protocol
from backend.schemas.model_channels import Channel, ChannelInput, ChannelKey, ProbeInput, ProbeResult
from backend.services.model_connections import probe_models_endpoint

router = APIRouter(prefix="/api/settings/channels")


def registry(request: Request) -> VideoRegistry:
    return request.app.state.video_plugins


Plugins = Annotated[VideoRegistry, Depends(registry)]


@router.get("/protocols")
def list_protocols(plugins: Plugins):
    return catalog(plugins.enabled())


@router.get("/plugins")
def list_plugins(plugins: Plugins):
    return plugins.report()


@router.get("/plugins/{key}/source")
def plugin_source(key: str, plugins: Plugins, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return plugins.source(key)
    except KeyError:
        raise HTTPException(404, "插件不存在，请重新扫描") from None
    except (OSError, ValueError, RuntimeError):
        raise HTTPException(409, "插件文件已变化或无法读取，请检查文件并重新扫描") from None


@router.post("/plugins/scan")
def scan_plugins(plugins: Plugins):
    return plugins.scan()


class PluginSwitch(BaseModel):
    fingerprint: str
    enabled: bool


@router.put("/plugins/{key}")
def switch_plugin(key: str, data: PluginSwitch, plugins: Plugins):
    try:
        return plugins.enable(key, data.fingerprint, data.enabled)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "无法保存插件启用状态") from exc


def selected_protocol(data: ChannelInput, plugins: VideoRegistry):
    try:
        return resolve_protocol(data.kind, data.protocol_id, plugins.enabled())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/video-models", response_model=list[VideoModel])
def video_models(data: ProbeInput, protocol_id: str, plugins: Plugins, db: DatabaseConnection):
    saved = None
    if data.channel_id is not None:
        saved = channel_db.get_connection_settings(db, data.channel_id)
        if saved is None or saved["kind"] != "video" or saved["protocol_id"] != protocol_id:
            raise HTTPException(422, "请先保存视频渠道和所选插件")
    base = str(data.base_url) if data.base_url else saved["base_url"]
    key = data.api_key.get_secret_value().strip()
    if not key and saved:
        if saved["base_url"] != base:
            raise HTTPException(422, "地址已变更，请先保存渠道或重新输入密钥")
        key = saved["api_key"]
    if protocol_id not in plugins.enabled():
        raise HTTPException(422, "请先启用视频插件")
    try:
        plugin = plugins.create(protocol_id, Connection(base, key))
        models = TypeAdapter(list[VideoModel]).validate_python(plugin.get_models())
        if len({model.id for model in models}) != len(models):
            raise ValueError("重复的模型 ID")
        return models
    except (Exception, SystemExit) as exc:
        raise HTTPException(502, f"插件读取模型失败（{type(exc).__name__}），请检查渠道和模型能力配置") from None


@router.get("", response_model=list[Channel])
def list_channels(db: DatabaseConnection):
    """list all channels"""
    return channel_db.list_channels(db)


@router.post("", response_model=Channel, status_code=201)
def create_channel(data: ChannelInput, db: DatabaseConnection, plugins: Plugins):
    """create channel"""
    return channel_db.create_channel(
        db, name=data.name, kind=data.kind, protocol_id=selected_protocol(data, plugins),
        base_url=str(data.base_url), models=data.models,
        api_key=data.api_key.get_secret_value().strip(), max_reference_images=data.max_reference_images,
    )


@router.post("/test", response_model=ProbeResult)
def test_channel(data: ProbeInput, db: DatabaseConnection):
    """test /v1/models"""
    saved = None
    if data.channel_id is not None:
        saved = channel_db.get_connection_settings(db, data.channel_id)
        if saved is None:
            raise HTTPException(404, "模型渠道不存在")

    base_url = str(data.base_url) if data.base_url is not None else saved["base_url"]
    api_key = data.api_key.get_secret_value().strip()
    if not api_key and saved is not None:
        api_key = saved["api_key"]

    return probe_models_endpoint(base_url, api_key)


@router.get("/{channel_id}/key", response_model=ChannelKey)
def reveal_channel_key(channel_id: int, response: Response, db: DatabaseConnection):
    saved = channel_db.get_connection_settings(db, channel_id)
    if saved is None:
        raise HTTPException(404, "模型渠道不存在")
    response.headers["Cache-Control"] = "no-store"
    return ChannelKey(api_key=saved["api_key"])


@router.put("/{channel_id}", response_model=Channel)
def update_channel(channel_id: int, data: ChannelInput, db: DatabaseConnection, plugins: Plugins):
    channel = channel_db.update_channel(
        db, channel_id, name=data.name, kind=data.kind, protocol_id=selected_protocol(data, plugins),
        base_url=str(data.base_url),
        models=data.models, api_key=data.api_key.get_secret_value().strip(), max_reference_images=data.max_reference_images,
    )
    if channel is None:
        raise HTTPException(404, "模型渠道不存在")
    return channel


@router.delete("/{channel_id}", status_code=204)
def delete_channel(channel_id: int, db: DatabaseConnection):
    if not channel_db.delete_channel(db, channel_id):
        raise HTTPException(404, "模型渠道不存在")
    return Response(status_code=204)
