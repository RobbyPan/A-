#Requires -Version 5.1
# Push to GitHub when network is reachable. Uses HTTP/1.1 + schannel (more reliable on some Windows networks).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$env:Path = "$env:ProgramFiles\GitHub CLI;$env:Path"

Write-Host "Checking GitHub auth..." -ForegroundColor Cyan
$auth = & gh auth status 2>&1
if ($LASTEXITCODE -ne 0) {
  Write-Host @"

尚未登录 GitHub。请任选其一：

1) 交互登录（推荐）
   gh auth login -h github.com -p https -w

2) 粘贴 Personal Access Token（repo 权限）
   gh auth login -h github.com -p https --with-token
   （然后粘贴 token，回车，再 Ctrl+Z 回车结束输入）

登录成功后再运行本脚本。
"@ -ForegroundColor Yellow
  exit 1
}

Write-Host $auth
Write-Host "`nPushing main -> origin..." -ForegroundColor Cyan
git -c http.version=HTTP/1.1 -c http.sslBackend=schannel push -u origin main
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "`nDone: https://github.com/RobbyPan/A-" -ForegroundColor Green
