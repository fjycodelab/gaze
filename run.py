"""gaze 原型入口。

用法(在项目根目录,用 gaze conda 环境):
    D:\\Anaconda\\Anaconda\\envs\\gaze\\python.exe run.py
然后浏览器自动打开 http://localhost:8080
"""
from gaze.ui.app import main

if __name__ in {"__main__", "__mp_main__"}:
    main()
