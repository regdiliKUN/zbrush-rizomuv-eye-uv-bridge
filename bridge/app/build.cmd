@echo off
rem Build the desktop window with the .NET Framework 4.x compiler that ships with Windows. ASCII only.
setlocal
set "HERE=%~dp0"
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
set "OUT=%~1"
if "%OUT%"=="" set "OUT=%HERE%..\..\FigureDecalAutoUV.exe"
"%CSC%" /nologo /target:winexe /optimize+ /codepage:65001 /platform:anycpu ^
  /win32icon:"%HERE%app.ico" /win32manifest:"%HERE%app.manifest" /resource:"%HERE%app.ico",app.ico /resource:"%HERE%logo.png",logo.png ^
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll ^
  /r:System.Web.Extensions.dll /r:System.Management.dll ^
  /out:"%OUT%" "%HERE%BridgeApp.cs" "%HERE%BridgeUi.cs"
exit /b %ERRORLEVEL%
