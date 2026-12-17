#requires -Version 5.1
<#
.SYNOPSIS
    下载并安装 Al_16606 的固定版本依赖（Python 3.13.17 / pip 包 / FFmpeg 9.1 full）。

.DESCRIPTION
    默认行为：
      1. 约定的 Python 3.13.17 不存在或版本不符时，下载官方安装包并静默安装；
      2. pip 安装 requirements.txt 中锁定的版本（缺失时自动下载）；
      3. FFmpeg 9.1 full build 缺失或版本不符时，从 GyanD/codexffmpeg 下载并解压到 ffmpeg\；
      4. 运行 verify_env.py 做最终校验。

    参数：
      -SkipFfmpeg   跳过 FFmpeg 检查/下载
      -CheckOnly    只检查，不下载/安装
      -Build        环境准备好后执行 build_exe.py，产物为 out\Al_16606.exe
#>
[CmdletBinding()]
param(
    [switch]$SkipFfmpeg,
    [switch]$CheckOnly,
    [switch]$Build
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
if (-not $Root) { $Root = Split-Path -Parent $MyInvocation.MyCommand.Path }

try {
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
} catch {
}
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"

$PythonVersion = "3.13.17"
$PythonBase = Join-Path $env:LOCALAPPDATA "Programs\Python\Python313"
$PythonExe = Join-Path $PythonBase "python.exe"
$PythonInstallerName = "python-$PythonVersion-amd64.exe"
$PythonUrls = @(
    "https://www.python.org/ftp/python/$PythonVersion/$PythonInstallerName",
    "https://mirrors.huaweicloud.com/python/$PythonVersion/$PythonInstallerName"
)
# 官方 python-3.13.17-amd64.exe 的 SHA256
$PythonSha256 = "5da012101ba2e17113a9a1cd901e9ce1441086f2b7ecb5de06ec94163899a190"

$FfmpegVersion = "9.1"
$FfmpegZipName = "ffmpeg-$FfmpegVersion-full_build.zip"
$FfmpegZipUrl = "https://github.com/GyanD/codexffmpeg/releases/download/$FfmpegVersion/$FfmpegZipName"
# GitHub 发布资产 ffmpeg-9.1-full_build.zip 的 SHA256（取自 release API 的 digest 字段）
$FfmpegZipSha256 = "f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48"

function Write-Step([string]$Message) {
    Write-Host "`n== $Message ==" -ForegroundColor Cyan
}

function Write-Info([string]$Message) {
    Write-Host "   $Message"
}

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-PythonPatchVersion {
    if (-not (Test-Path -LiteralPath $PythonExe)) { return $null }
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $v = & $PythonExe -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>$null
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $old
    }
    if ($LASTEXITCODE -ne 0) { return $null }
    return ([string]($v | Select-Object -First 1)).Trim()
}

function Get-Download([string[]]$Urls, [string]$Destination, [string]$Sha256, [string]$Label) {
    $expected = $Sha256.ToLowerInvariant()
    if (Test-Path -LiteralPath $Destination) {
        if ((Get-Sha256 $Destination) -eq $expected) {
            Write-Info "$Label 已有缓存且校验通过"
            return
        }
        Remove-Item -LiteralPath $Destination -Force
    }

    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    foreach ($url in $Urls) {
        Write-Info "下载 $Label"
        Write-Info "  $url"
        $ok = $false
        $old = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            if ($curl) {
                & $curl.Source -L --fail --retry 5 --retry-delay 2 --connect-timeout 30 -C - -o $Destination $url
                $ok = ($LASTEXITCODE -eq 0)
            } else {
                $ProgressPreference = "SilentlyContinue"
                Invoke-WebRequest -Uri $url -OutFile $Destination -UseBasicParsing -TimeoutSec 1800
                $ok = $true
            }
        } catch {
            $ok = $false
            Write-Warning "$Label 下载失败: $($_.Exception.Message)"
        } finally {
            $ErrorActionPreference = $old
        }
        if ($ok) {
            $actual = Get-Sha256 $Destination
            if ($actual -eq $expected) {
                Write-Info "$Label SHA256 校验通过"
                return
            }
            Write-Warning "$Label SHA256 不匹配: $actual"
            Remove-Item -LiteralPath $Destination -Force -ErrorAction SilentlyContinue
        }
    }
    throw "$Label 下载失败（已尝试 $($Urls.Count) 个地址）。"
}

# ---------------------------------------------------------------------------
# 1) Python 3.13.17
# ---------------------------------------------------------------------------
Write-Step "检查 Python $PythonVersion"
$current = Get-PythonPatchVersion
if ($current -ne $PythonVersion) {
    $currentText = if ($current) { $current } else { "未安装" }
    if ($CheckOnly) {
        throw "需要 Python $PythonVersion，当前: $currentText"
    }
    Write-Info "当前: $currentText；将安装 Python $PythonVersion 到 $PythonBase"
    $installer = Join-Path $env:TEMP $PythonInstallerName
    Get-Download -Urls $PythonUrls -Destination $installer -Sha256 $PythonSha256 -Label "Python $PythonVersion 安装包"
    $installArgs = "/quiet InstallAllUsers=0 TargetDir=`"$PythonBase`" PrependPath=1 Include_launcher=1 Include_pip=1 Include_test=0 Include_doc=0 AssociateFiles=0 Shortcuts=0"
    $proc = Start-Process -FilePath $installer -ArgumentList $installArgs -PassThru -Wait
    if ($proc.ExitCode -ne 0) {
        throw "Python 安装失败，退出码 $($proc.ExitCode)"
    }
    $current = Get-PythonPatchVersion
    if ($current -ne $PythonVersion) {
        throw "Python 安装后版本仍为 $current，期望 $PythonVersion"
    }
    Write-Info "Python $current 安装完成"
} else {
    Write-Info "已安装 Python $current"
}

# 当前会话立即生效（新开的终端由安装器写入的用户 PATH 生效）
$env:Path = "$PythonBase;$PythonBase\Scripts;" + $env:Path

# ---------------------------------------------------------------------------
# 2) pip 固定版本依赖
# ---------------------------------------------------------------------------
Write-Step "安装固定版本依赖"
if ($CheckOnly) {
    Write-Info "CheckOnly：跳过 pip 安装"
} else {
    $requirements = Join-Path $Root "requirements.txt"
    if (-not (Test-Path -LiteralPath $requirements)) {
        throw "找不到 requirements.txt: $requirements"
    }
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $PythonExe -m pip install --disable-pip-version-check --no-input --only-binary=:all: -r $requirements
    $pipExit = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($pipExit -ne 0) {
        throw "pip 安装依赖失败（退出码 $pipExit）"
    }
    Write-Info "pip 安装完成"
}

# ---------------------------------------------------------------------------
# 3) FFmpeg 9.1 full build
# ---------------------------------------------------------------------------
$ffmpegExe = Join-Path $Root "ffmpeg\ffmpeg.exe"
if ($SkipFfmpeg) {
    Write-Step "跳过 FFmpeg"
} else {
    Write-Step "检查 FFmpeg $FfmpegVersion full build"
    $needFfmpeg = $true
    if (Test-Path -LiteralPath $ffmpegExe) {
        $old = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $line = ([string](& $ffmpegExe -hide_banner -version 2>$null | Select-Object -First 1)).Trim()
        $ErrorActionPreference = $old
        $verPattern = "ffmpeg version " + [regex]::Escape($FfmpegVersion)
        if ($line -match $verPattern -and $line -match "full_build") {
            $needFfmpeg = $false
            Write-Info "已存在 FFmpeg 9.1 full build: $ffmpegExe"
        } else {
            Write-Info "现有 FFmpeg 版本不符: $line"
        }
    } else {
        Write-Info "未找到 $ffmpegExe"
    }

    if ($needFfmpeg) {
        if ($CheckOnly) {
            throw "需要 FFmpeg $FfmpegVersion full build（缺失或版本不符）"
        }
        $zip = Join-Path $env:TEMP $FfmpegZipName
        Get-Download -Urls @($FfmpegZipUrl) -Destination $zip -Sha256 $FfmpegZipSha256 -Label "FFmpeg $FfmpegVersion full build"
        $extract = Join-Path $env:TEMP "al16606_ffmpeg_$FfmpegVersion"
        if (Test-Path -LiteralPath $extract) {
            Remove-Item -LiteralPath $extract -Recurse -Force
        }
        Write-Info "解压 FFmpeg（解压后约 700 MB，请稍候）"
        Expand-Archive -LiteralPath $zip -DestinationPath $extract -Force
        $src = Get-ChildItem -LiteralPath $extract -Recurse -Filter "ffmpeg.exe" -File |
            Where-Object { $_.Directory.Name -eq "bin" } | Select-Object -First 1
        if (-not $src) {
            throw "压缩包里没有找到 bin\ffmpeg.exe"
        }
        $ffDir = Join-Path $Root "ffmpeg"
        New-Item -ItemType Directory -Force -Path $ffDir | Out-Null
        foreach ($name in @("ffmpeg.exe", "ffprobe.exe", "ffplay.exe")) {
            $f = Join-Path $src.Directory.FullName $name
            if (Test-Path -LiteralPath $f) {
                Copy-Item -LiteralPath $f -Destination (Join-Path $ffDir $name) -Force
            }
        }
        $releaseRoot = $src.Directory.Parent.FullName
        foreach ($doc in @("LICENSE", "README.txt")) {
            $srcDoc = Join-Path $releaseRoot $doc
            if (Test-Path -LiteralPath $srcDoc) {
                Copy-Item -LiteralPath $srcDoc -Destination (Join-Path $ffDir $doc) -Force
            }
        }
        Write-Info "已安装 FFmpeg 到 $ffDir"
    }
}

# ---------------------------------------------------------------------------
# 4) 校验
# ---------------------------------------------------------------------------
Write-Step "校验环境"
$verify = Join-Path $Root "verify_env.py"
$old = $ErrorActionPreference
$ErrorActionPreference = "Continue"
if ($SkipFfmpeg) {
    & $PythonExe $verify --skip-ffmpeg
} else {
    & $PythonExe $verify --ffmpeg $ffmpegExe
}
$verifyExit = $LASTEXITCODE
$ErrorActionPreference = $old
if ($verifyExit -ne 0) {
    throw "环境校验失败（退出码 $verifyExit）"
}

# ---------------------------------------------------------------------------
# 5) 可选：打包
# ---------------------------------------------------------------------------
if ($Build) {
    Write-Step "开始打包 Al_16606.exe"
    $buildExe = Join-Path $Root "build_exe.py"
    $outDir = Join-Path $Root "out"
    $workDir = Join-Path $Root "build"
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $PythonExe $buildExe --ffmpeg $ffmpegExe --out $outDir --work $workDir
    $buildExit = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($buildExit -ne 0) {
        throw "打包失败（退出码 $buildExit）"
    }
    Write-Step "打包完成: $(Join-Path $outDir 'Al_16606.exe')"
}

Write-Host "`n全部完成。Python: $PythonExe" -ForegroundColor Green
