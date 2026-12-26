from fastapi import APIRouter, HTTPException, Request
from pydantic import SecretStr

from backend.api.dependencies import DatabaseConnection
from backend.services.runtime import RuntimeSettings, read_settings

router = APIRouter(prefix="/api/settings/runtime")


class SettingsInput(RuntimeSettings):
    clear_keys: bool = False


@router.get("")
def get_settings(db: DatabaseConnection):
    return read_settings(db).public()


@router.put("")
async def save_settings(data: SettingsInput, db: DatabaseConnection, request: Request):
    old = read_settings(db)
    ak, sk = data.access_key.get_secret_value().strip(), data.secret_key.get_secret_value().strip()
    if data.clear_keys:
        ak = sk = ""
    elif not ak and not sk:
        ak, sk = old.access_key.get_secret_value(), old.secret_key.get_secret_value()
    elif not ak or not sk:
        raise HTTPException(422, "请同时填写 Access Key 和 Secret Key")
    if ak and not data.tos_bucket:
        raise HTTPException(422, "请填写 TOS 存储桶")
    if data.url_margin >= min(data.tos_expires, data.unknown_url_ttl):
        raise HTTPException(422, "有效期余量必须小于 TOS 签名时长和图床缓存时长")
    settings = RuntimeSettings(**data.model_dump(exclude={"clear_keys"}),
                               access_key=SecretStr(ak), secret_key=SecretStr(sk))
    with db:
        db.execute("INSERT OR REPLACE INTO runtime_settings VALUES (1, ?, ?, ?)",
                   (settings.model_dump_json(), ak, sk))
        if data.clear_keys:
            db.execute("DELETE FROM upload_cache WHERE provider='tos'")
    request.app.state.uploaders.configure(settings)
    await request.app.state.stages.configure(settings)
    for queue in list(request.app.state.video_queues.values()):
        await queue.resize(settings.video_concurrency)
    for queue in list(request.app.state.image_queues.values()):
        async with queue.condition:
            queue.limit = settings.image_concurrency
            queue.condition.notify_all()
    return settings.public()
