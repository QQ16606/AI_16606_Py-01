@echo off
chcp 65001 >nul
setlocal
REM ============================================================
REM  Al_16606 一键发布到 GitHub（源码 + Releases 二进制附件）
REM  用法：
 REM    1) 先在 GitHub 网页新建空仓库（例如 https://github.com/<你的账号>/Al_16606）
 REM    2) 双击本脚本，按提示输入仓库地址
 REM  依赖：git（已装）；gh（推荐，用于建 Release+传附件；没装则走手动提示）
REM ============================================================

cd /d "%~dp0"

set /p REPO_URL="请输入 GitHub 仓库地址（https://github.com/用户名/仓库名.git）: "
if "%REPO_URL%"=="" (echo 未输入地址，退出。 & pause & exit /b 1)

echo.
echo [1/4] 关联远程仓库...
git remote remove origin 2>nul
git remote add origin "%REPO_URL%"

echo [2/4] 推送源码到 main 分支...
git branch -M main
git push -u origin main
if errorlevel 1 (echo 推送失败：请检查网络、仓库地址与凭据。 & pause & exit /b 1)

echo [3/4] 打 tag...
git tag -f v1.0.0
git push -f origin v1.0.0

echo [4/4] 创建 Release 并上传二进制/源码附件...
where gh >nul 2>nul
if errorlevel 1 (
  echo.
  echo  [提示] 未检测到 GitHub CLI (gh)。
  echo  请到 https://github.com/<你的账号>/Al_16606/releases/new 手动新建 Release：
  echo    - Tag: v1.0.0
  echo    - 标题: Al_16606 v1.0.0
  echo    - 把 releases\ 下的 Al_16606.exe（及可选 ffmpeg.exe/ffprobe.exe/ffplay.exe）拖入附件
  echo    - 【重要】务必把 releases\ffmpeg-9.1-source.tar.xz 也拖入附件（GPLv3 对应源码）
  echo    - 把 releases\SHA256SUMS.txt 一并上传
  echo    - 说明可复制 releases\RELEASE_NOTES.md
  echo.
) else (
  gh release create v1.0.0 ^
    "releases/Al_16606.exe" ^
    "releases/ffmpeg.exe#FFmpeg 9.1 (可选)" ^
    "releases/ffprobe.exe#FFprobe 9.1 (可选)" ^
    "releases/ffplay.exe#FFplay 9.1 (可选)" ^
    "releases/ffmpeg-9.1-source.tar.xz#FFmpeg 9.1 对应源码 (GPLv3 必需)" ^
    "releases/SHA256SUMS.txt" ^
    --title "Al_16606 v1.0.0" ^
    --notes-file "releases/RELEASE_NOTES.md"
)

echo.
echo 完成。仓库地址：%REPO_URL%
pause
