@echo off
setlocal
cd /d "%~dp0" || exit /b 1
for %%V in (3.14 3.13 3.12) do (
    py -%%V -V >nul 2>nul && (
        py -%%V -X utf8 start.py %*
        goto done
    )
)
python -X utf8 start.py %*
:done
set "status=%errorlevel%"
if not "%status%"=="0" pause
exit /b %status%
