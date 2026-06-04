"""gaze 入口:启动 FastAPI(REST + WebSocket + 静态前端)。

用法(gaze conda 环境):
    D:\\Anaconda\\Anaconda\\envs\\gaze\\python.exe run.py
然后浏览器打开 http://localhost:8080
前端需先 build:cd web && npm install && npm run build(产物输出到 gaze/server/static)。
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

if __name__ in {"__main__", "__mp_main__"}:
    import uvicorn

    uvicorn.run("gaze.server.app:app", host="127.0.0.1", port=8080, reload=False)
