@echo off
chcp 65001 >nul
title gaze
echo ============================================
echo   gaze - 代码领读  启动中...
echo   浏览器将自动打开 http://localhost:8080
echo   按 Ctrl+C 或关闭本窗口可停止
echo ============================================
"D:\Anaconda\Anaconda\envs\gaze\python.exe" "D:\code\cc_s\codereview\gaze\run.py"
pause
