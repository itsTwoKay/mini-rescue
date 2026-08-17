@echo off
setlocal enabledelayedexpansion
title Mini Rescue - publish to GitHub
color 0F

echo.
echo   Mini Rescue - publish to GitHub
echo   ===============================
echo.
echo   This uploads the project to your GitHub account and starts the
echo   automatic build that produces MiniRescue.exe.
echo.

REM ---- 1. Is Git installed? -------------------------------------------------
where git >nul 2>nul
if errorlevel 1 (
    echo   [X] Git is not installed on this computer.
    echo.
    echo       Download "Git for Windows" from:
    echo           https://git-scm.com/download/win
    echo.
    echo       Accept every default option in the installer, then close
    echo       this window and run publish.bat again.
    echo.
    pause
    exit /b 1
)
echo   [OK] Git is installed.

REM ---- 2. Have you created the empty repository yet? ------------------------
echo.
echo   Before continuing, create the empty repository:
echo.
echo       1. Go to  https://github.com/new
echo       2. Repository name:  mini-rescue
echo       3. Choose Public
echo       4. Do NOT tick "Add a README file"
echo       5. Click "Create repository"
echo.
set /p READY=  Have you done that? (y/n):
if /i not "!READY!"=="y" (
    echo.
    echo   No problem - do that first, then run publish.bat again.
    echo.
    pause
    exit /b 0
)

REM ---- 3. Who are you? -----------------------------------------------------
echo.
set /p GHUSER=  Your GitHub username:
if "!GHUSER!"=="" (
    echo.
    echo   [X] No username entered. Nothing was changed.
    pause
    exit /b 1
)

echo.
echo   Publishing to https://github.com/!GHUSER!/mini-rescue
echo.

REM ---- 4. Prepare the repository -------------------------------------------
if not exist ".git" (
    git init -b main >nul 2>nul
    if errorlevel 1 git init >nul 2>nul
)

git config user.name "!GHUSER!" >nul 2>nul
git config user.email "!GHUSER!@users.noreply.github.com" >nul 2>nul

git add -A >nul
git diff --cached --quiet >nul 2>nul
if errorlevel 1 (
    git commit -q -m "Mini Rescue 1.0.0" -m "Wi-Fi provisioning for Google Home Mini and Chromecast devices that the Google Home app can no longer configure." -m "Co-Authored-By: Claude <noreply@anthropic.com>"
    echo   [OK] Files committed.
) else (
    echo   [OK] Nothing new to commit.
)

git branch -M main >nul 2>nul

REM ---- 5. Push -------------------------------------------------------------
git remote remove origin >nul 2>nul
git remote add origin https://github.com/!GHUSER!/mini-rescue.git

echo.
echo   Uploading. A browser window may open asking you to sign in to
echo   GitHub - that is normal and it only happens once.
echo.

git push -u origin main
if errorlevel 1 (
    echo.
    echo   [X] The upload failed.
    echo.
    echo       Most likely causes:
    echo         - the repository name is not exactly "mini-rescue"
    echo         - the username was mistyped
    echo         - the sign-in window was closed
    echo.
    echo       Nothing was damaged. Fix and run publish.bat again.
    echo.
    pause
    exit /b 1
)

REM ---- 6. Tag, which triggers the build ------------------------------------
git tag -f v1.0.0 >nul 2>nul
git push -f origin v1.0.0
if errorlevel 1 (
    echo.
    echo   [!] The code uploaded, but the version tag did not.
    echo       You can start the build by hand at:
    echo       https://github.com/!GHUSER!/mini-rescue/actions
    echo.
    pause
    exit /b 0
)

REM ---- 7. Done -------------------------------------------------------------
echo.
echo   ===============================================================
echo    Done. The build has started.
echo   ===============================================================
echo.
echo    Watch it run (takes about 5 minutes):
echo       https://github.com/!GHUSER!/mini-rescue/actions
echo.
echo    MiniRescue.exe will appear here when it finishes:
echo       https://github.com/!GHUSER!/mini-rescue/releases
echo.
echo    Your project page:
echo       https://github.com/!GHUSER!/mini-rescue
echo.
set /p OPENIT=  Open the build page now? (y/n):
if /i "!OPENIT!"=="y" start "" "https://github.com/!GHUSER!/mini-rescue/actions"

echo.
pause
