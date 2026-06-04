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
    import threading
    import webbrowser

    import uvicorn

    # 启动后稍等再自动打开浏览器(等 uvicorn 起好)。
    threading.Timer(1.5, lambda: webbrowser.open("http://localhost:8080")).start()
    print("gaze 启动中… 浏览器将自动打开 http://localhost:8080  (Ctrl+C 停止)")
    uvicorn.run("gaze.server.app:app", host="127.0.0.1", port=8080, reload=False)
