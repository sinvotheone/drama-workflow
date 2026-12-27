import httpx

from backend.services.image_requests import download_request


def download_mp4(url, auth, path, timeout):
    target = httpx.URL(url)
    for hop in range(5):
        request = (httpx.Request("GET", target, headers=auth) if auth and hop == 0
                   else download_request(target))
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            response = client.send(request, stream=True)
            try:
                if response.has_redirect_location:
                    target = target.join(response.headers["location"])
                    continue
                response.raise_for_status()
                with path.open("wb") as stream:
                    for block in response.iter_bytes(256 * 1024):
                        if stream.tell() == 0 and block[4:8] != b"ftyp":
                            raise ValueError("响应不是 MP4 视频")
                        stream.write(block)
                    if stream.tell() < 16:
                        raise ValueError("视频内容为空")
                return
            finally:
                response.close()
    raise ValueError("视频重定向次数过多")
