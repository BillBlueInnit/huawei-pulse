"""Test-only ASGI entry point. Transports never leave the process."""
import json
import time
import httpx
from pulse.cloud import AUTH, POINTS
from pulse.web import create_app


def fake(request):
    body = json.loads(request.content)
    if str(request.url) == AUTH + "query":
        return httpx.Response(200, json=dict(resultCode=0, uid="fixture", nationalCode="CN", siteId=1))
    if str(request.url) == POINTS and body["type"] == 7:
        stamp = int(time.time() // 60) * 60000 - 60000
        point = dict(startTime=stamp, endTime=stamp, dataId="fictional-record", deviceCode="fictional-watch",
                     samplePoints=[dict(key=2002, value=74)])
        return httpx.Response(200, json=dict(resultCode=0, detailInfos=[point]))
    raise AssertionError("Unexpected request in offline fixture")


app = create_app(transport=httpx.MockTransport(fake))


if __name__ == "__main__":
    import sys
    import threading
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=int(sys.argv[1]), access_log=False))

    def wait_for_parent():
        sys.stdin.buffer.read()
        server.should_exit = True

    threading.Thread(target=wait_for_parent, daemon=True).start()
    server.run()

