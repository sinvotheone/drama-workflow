from .base import ImageProtocol, VideoProtocol
from .gpt_image_json import GPTImageJsonProtocol

IMAGE_PROTOCOLS: dict[str, ImageProtocol] = {GPTImageJsonProtocol.id: GPTImageJsonProtocol()}
VIDEO_PROTOCOLS: dict[str, VideoProtocol] = {}


def catalog():
    return {
        kind: [{"id": item.id, "name": item.name} for item in protocols.values()]
        for kind, protocols in (("image", IMAGE_PROTOCOLS), ("video", VIDEO_PROTOCOLS))
    }


def resolve_protocol(kind: str, protocol_id: str | None) -> str | None:
    protocols = {"image": IMAGE_PROTOCOLS, "video": VIDEO_PROTOCOLS}[kind]
    if protocol_id is None:
        return GPTImageJsonProtocol.id if kind == "image" else None
    if protocol_id not in protocols:
        raise ValueError("请求协议不存在或与模型类型不匹配")
    return protocol_id
