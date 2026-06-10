@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

cd /d "%~dp0"
title Zayaanify Control Center
color 0A

:MENU
cls
echo ========================================
echo     ZAYAANIFY CONTROL CENTER v2.4
echo ========================================
echo.
echo Current Folder: %CD%
echo.

:: Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Python not found! Please install Python.
    pause
    exit
)

:: Check mode
if exist dev_mode.skip (
    echo MODE: Development (No License Check)
) else (
    echo MODE: Testing (License Required)
)

if exist license.key (
    echo License: Present
) else (
    echo License: Not Found
)

echo.
echo ========================================
echo.
echo 1. Run Zayaanify ERP
echo 2. Generate License (For Yourself)
echo 3. Generate License (For Client)
echo 4. Toggle Mode (Dev/Test)
echo 5. Verify Current License
echo 6. Show Hardware ID
echo 7. Backup Database
echo 8. License Status and Info
echo 9. Exit
echo.
set /p choice="Select option (1-9): "

if "%choice%"=="1" goto RUN_APP
if "%choice%"=="2" goto GEN_SELF
if "%choice%"=="3" goto GEN_CLIENT
if "%choice%"=="4" goto TOGGLE_MODE
if "%choice%"=="5" goto VERIFY
if "%choice%"=="6" goto SHOW_HWID
if "%choice%"=="7" goto BACKUP
if "%choice%"=="8" goto LICENSE_INFO
if "%choice%"=="9" goto EXIT

echo Invalid option!
timeout /t 2 >nul
goto MENU

:RUN_APP
cls
echo Starting Zayaanify ERP...
echo ========================================
python zayaanify.py
echo ========================================
pause
goto MENU

:GEN_SELF
cls
echo Generate License for Yourself
echo ========================================
if not exist generate_license.py (
    echo ERROR: generate_license.py not found!
    echo Please put generate_license.py in the same folder.
    pause
    goto MENU
)
python generate_license.py self
goto MENU

:GEN_CLIENT
cls
echo Generate License for Client
echo ========================================
if not exist generate_license.py (
    echo ERROR: generate_license.py not found!
    echo Please put generate_license.py in the same folder.
    pause
    goto MENU
)
python generate_license.py client
goto MENU

:TOGGLE_MODE
cls
echo Toggling Mode...
echo ========================================
if exist dev_mode.skip (
    del dev_mode.skip
    echo Switched to TESTING Mode (License Required)
) else (
    echo. > dev_mode.skip
    echo Switched to DEVELOPMENT Mode (No License)
)
timeout /t 2 >nul
goto MENU

:VERIFY
cls
echo Verifying License...
echo ========================================
python -c "from secure_license import SecureLicenseManager; m=SecureLicenseManager(); v,msg,data=m.verify_license(); print('Status: VALID' if v else 'Status: INVALID'); print('Message:', msg)"
echo ========================================
pause
goto MENU

:SHOW_HWID
cls
echo Your Hardware ID:
echo ========================================
python -c "from secure_license import SecureLicenseManager; m=SecureLicenseManager(); print(m.hardware_id)"
echo ========================================
echo.
echo Tip: Right-click title bar then Edit then Mark to copy
echo.
pause
goto MENU

:BACKUP
cls
echo Backing up database...
echo ========================================
if not exist backups mkdir backups

for /f %%i in ('powershell -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set TIMESTAMP=%%i

set BACKUP_FILE=backups\Zayaanify_%TIMESTAMP%.db

if exist Zayaanify.db (
    copy Zayaanify.db "%BACKUP_FILE%" >nul
    if exist "%BACKUP_FILE%" (
        echo Backup created: %BACKUP_FILE%
    ) else (
        echo Backup failed!
    )
) else if exist zayaanify.db (
    copy zayaanify.db "%BACKUP_FILE%" >nul
    if exist "%BACKUP_FILE%" (
        echo Backup created: %BACKUP_FILE%
    ) else (
        echo Backup failed!
    )
) else (
    echo Database file not found!
)

echo ========================================
pause
goto MENU

:LICENSE_INFO
cls
echo License Information
echo ========================================
python -c "from secure_license import SecureLicenseManager; m=SecureLicenseManager(); v,msg,data=m.verify_license(); print('Hardware ID:', m.hardware_id); print('Status: VALID' if v else 'Status: INVALID'); print('Message:', msg)"
echo ========================================
pause
goto MENU

:EXIT
echo.
echo Goodbye!
echo.
echo ========================================
echo Zayaanify ERP - Developed by Md. Hussainuzzaman Hannan
echo Contact: 01719074004
echo ========================================
timeout /t 3 >nul
exit