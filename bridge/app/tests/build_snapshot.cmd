@echo off
rem Build the offscreen screenshot tool from the same UI sources as the app. ASCII only.
setlocal
set "HERE=%~dp0"
set "APP=%HERE%.."
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
set "OUT=%~1"
if "%OUT%"=="" set "OUT=%TEMP%\UiSnapshot.exe"
"%CSC%" /nologo /target:exe /codepage:65001 /main:FigureDecalAutoUV.UiSnapshot ^
  /win32manifest:"%APP%\app.manifest" /resource:"%APP%\app.ico",app.ico /resource:"%APP%\logo.png",logo.png ^
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll ^
  /r:System.Web.Extensions.dll /r:System.Management.dll ^
  /out:"%OUT%" "%APP%\BridgeApp.cs" "%APP%\BridgeUi.cs" "%HERE%UiSnapshot.cs"
exit /b %ERRORLEVEL%
