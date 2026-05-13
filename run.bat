@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ========================================
echo   DJI Bot - 大疆官网自动抢购工具
echo ========================================
echo.
echo 请选择运行模式:
echo   1. 定时模式 (等待11:00开售)
echo   2. 立即开始 (不等待)
echo   3. 检查库存
echo   4. 账号登录设置
echo   5. 查看配置状态
echo.
set /p choice="请输入 (1-5): "

if "%choice%"=="1" python main.py
if "%choice%"=="2" python main.py --now
if "%choice%"=="3" python main.py --check
if "%choice%"=="4" python main.py --setup
if "%choice%"=="5" python main.py --status

pause
