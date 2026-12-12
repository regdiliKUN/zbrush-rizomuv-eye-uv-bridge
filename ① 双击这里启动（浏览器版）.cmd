@echo off
rem ASCII only on purpose. Chinese text lives in bridge\launcher_msg.txt (UTF-8).
setlocal disabledelayedexpansion
title Figure Decal Auto UV (browser panel)
set "HERE=%~dp0"
set "SYS=%SystemRoot%\System32"
set "SAVED=%HERE%bridge\rizomuv_dir.txt"
set "RZ="

if not exist "%HERE%bridge\bridge.py" goto NOFILES

rem --- 1) folder remembered from an earlier run ---
if not exist "%SAVED%" goto STEP2
set "D="
set /p D=<"%SAVED%"
if not defined D goto STEP2
set "D=%D:"=%"
call :TRY "%D%"
if defined RZ goto RUN

:STEP2
rem --- 2) fixed place used in the virtual machine ---
call :TRY "C:\RizomUV\2024.1"
if defined RZ goto RUN

rem --- 3) wherever the RizomUV 2024.1 installer registered itself ---
for /f "delims=" %%K in ('%SYS%\reg.exe query "HKLM\SOFTWARE\Rizom Lab" /reg:64 2^>nul ^| %SYS%\findstr.exe /e /c:" 2024.1"') do call :TRYREG "%%K"
if defined RZ goto RUN

rem --- 4) default install folder ---
call :TRY "%ProgramFiles%\Rizom Lab\RizomUV 2024.1"
if defined RZ goto RUN

rem --- not found: explain in Chinese, let the user drop the folder here ---
rem (no chcp here: switching the code page back wipes the console, message included)
set "MSGFILE=%HERE%bridge\launcher_msg.txt"
call :SHOW
:ASK
echo.
set "D="
set /p "D=> "
if not defined D exit /b 1
set "D=%D:"=%"
if not defined D exit /b 1
if /i "%D:~-12%"=="\rizomuv.exe" set "D=%D:~0,-12%"
call :TRY "%D%"
if defined RZ goto REMEMBER
set "MSGFILE=%HERE%bridge\launcher_msg_bad.txt"
call :SHOW
goto ASK

:REMEMBER
>"%SAVED%" echo "%RZ%"

:RUN
echo Starting Figure Decal Auto UV...
echo   RizomUV: "%RZ%"
start "Figure Decal Auto UV" "%RZ%\python.exe" "%HERE%bridge\bridge.py"
exit /b 0

rem --- print a UTF-8 text file ---
:SHOW
%SYS%\WindowsPowerShell\v1.0\powershell.exe -NoProfile -Command "Get-Content -Encoding UTF8 -LiteralPath $env:MSGFILE" <nul
exit /b

rem --- accept a folder only if it is a complete RizomUV 2024.1 ---
:TRY
if "%~1"=="" exit /b
if not exist "%~1\rizomuv.exe" exit /b
if not exist "%~1\python.exe" exit /b
if not exist "%~1\python310.dll" exit /b
if not exist "%~1\RizomUVLink\win\rizomuvlink_python310.pyd" exit /b
set "RZ=%~1"
exit /b

rem --- registry value is "<folder>\rizomuv" (no .exe) ---
:TRYREG
if defined RZ exit /b
for /f "tokens=2,*" %%A in ('%SYS%\reg.exe query "%~1\rizomuv.exe" /ve /reg:64 2^>nul ^| %SYS%\findstr.exe /c:"REG_SZ"') do call :TRYPARENT "%%B"
exit /b

:TRYPARENT
set "D=%~dp1"
call :TRY "%D:~0,-1%"
exit /b

:NOFILES
rem the escaped text is Chinese: the bridge folder is missing, unzip the whole package first
echo.
%SYS%\WindowsPowerShell\v1.0\powershell.exe -NoProfile -Command "[regex]::Unescape('\u6ca1\u6709\u542f\u52a8\uff1a\u542f\u52a8\u5668\u65c1\u8fb9\u7f3a\u5c11\u0020\u0062\u0072\u0069\u0064\u0067\u0065\u0020\u6587\u4ef6\u5939\u3002\u000a\u8bf7\u5148\u628a\u6574\u4e2a\u538b\u7f29\u5305\u89e3\u538b\uff0c\u4fdd\u6301\u6240\u6709\u6587\u4ef6\u5728\u540c\u4e00\u4e2a\u6587\u4ef6\u5939\u91cc\uff0c\u518d\u53cc\u51fb\u542f\u52a8\u5668\u3002')"
echo.
pause
exit /b 1
