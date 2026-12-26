from .base import ImageProtocol
from .gpt_image_json import GPTImageJsonProtocol

IMAGE_PROTOCOLS: dict[str, ImageProtocol] = {GPTImageJsonProtocol.id: GPTImageJsonProtocol()}


def catalog(videos):
    return {
        kind: [{"id": item.id, "name": item.name} for item in protocols.values()]
        for kind, protocols in (("image", IMAGE_PROTOCOLS), ("video", videos))
    }


def resolve_protocol(kind: str, protocol_id: str | None, videos) -> str | None:
    if protocol_id is None:
        return GPTImageJsonProtocol.id if kind == "image" else None
    if protocol_id not in (IMAGE_PROTOCOLS if kind == "image" else videos):
        raise ValueError("请求协议不存在或与模型类型不匹配")
    return protocol_id
