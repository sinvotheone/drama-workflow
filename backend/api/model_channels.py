from fastapi import APIRouter, HTTPException, Response

from backend.api.dependencies import DatabaseConnection
from backend.db import model_channels as channel_db
from backend.protocols.registry import catalog
from backend.schemas.model_channels import Channel, ChannelInput, ChannelKey, ProbeInput, ProbeResult
from backend.services.model_connections import probe_models_endpoint

router = APIRouter(prefix="/api/settings/channels")


@router.get("/protocols")
def list_protocols():
    return catalog()


@router.get("", response_model=list[Channel])
def list_channels(db: DatabaseConnection):
    """list all channels"""
    return channel_db.list_channels(db)


@router.post("", response_model=Channel, status_code=201)
def create_channel(data: ChannelInput, db: DatabaseConnection):
    """create channel"""
    return channel_db.create_channel(
        db, name=data.name, kind=data.kind, protocol_id=data.protocol_id,
        base_url=str(data.base_url), models=data.models,
        api_key=data.api_key.get_secret_value().strip(),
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
def update_channel(channel_id: int, data: ChannelInput, db: DatabaseConnection):
    channel = channel_db.update_channel(
        db, channel_id, name=data.name, kind=data.kind, protocol_id=data.protocol_id,
        base_url=str(data.base_url),
        models=data.models, api_key=data.api_key.get_secret_value().strip(),
    )
    if channel is None:
        raise HTTPException(404, "模型渠道不存在")
    return channel


@router.delete("/{channel_id}", status_code=204)
def delete_channel(channel_id: int, db: DatabaseConnection):
    if not channel_db.delete_channel(db, channel_id):
        raise HTTPException(404, "模型渠道不存在")
    return Response(status_code=204)
