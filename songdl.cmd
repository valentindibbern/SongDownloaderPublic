@echo off
setlocal DisableDelayedExpansion
where.exe uv.exe >nul 2>nul
if errorlevel 1 (
  echo uv is required. Install it using https://docs.astral.sh/uv/getting-started/installation/ 1>&2
  exit /b 1
)
uv.exe run --locked --project "%~dp0." -- python "%~dp0songdl.py" %*
exit /b %errorlevel%
