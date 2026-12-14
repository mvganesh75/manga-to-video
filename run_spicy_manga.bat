@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
title Spicy Manga - Automated YouTube Pipeline
color 0C

:: If arguments are provided directly via command line, execute them directly
if not "%~1"=="" (
    python run_pipeline.py %*
    exit /b !ERRORLEVEL!
)

:MENU
cls
echo ===============================================================================
echo           SPICY MANGA - AUTOMATED YOUTUBE MANGA-TO-VIDEO PIPELINE
echo ===============================================================================
echo.
echo   [1] Pipeline 1: Extract ^& Slice Frames
echo       (Download manga pages from URL/folder ^& slice into 6 vertical panels)
echo.
echo   [2] Pipeline 2: Extract Dialogues
echo       (Smart OCR vision detection, clean duplicate text ^& chapter script)
echo.
echo   [3] Pipeline 3: Make Voice ^& 1080p Video
echo       (Voiceover narration + pauses + 1080p video composition)
echo.
echo   [4] Pipeline 4: Create Summary Video ^& Final Thumbnail
echo       (Merge chapters into master video + high-CTR thumbnail + YouTube titles)
echo.
echo   [5] Run All Pipelines (Complete End-to-End)
echo       (Executes Steps 1, 2, 3 ^& 4 automatically for all chapters)
echo.
echo   [0] Exit
echo.
echo ===============================================================================
set /p CHOICE="Choose an option (0-5): "

if "%CHOICE%"=="1" goto OPTION_1
if "%CHOICE%"=="2" goto OPTION_2
if "%CHOICE%"=="3" goto OPTION_3
if "%CHOICE%"=="4" goto OPTION_4
if "%CHOICE%"=="5" goto OPTION_5
if "%CHOICE%"=="0" goto EXIT
goto MENU

:OPTION_1
cls
echo ===============================================================================
echo [1] Pipeline 1: Extract ^& Slice Frames (Ingestion)
echo ===============================================================================
echo.
set /p SOURCE="Enter Manga URL or Local Folder [Press Enter for default: https://hentai20.io/manga/milf-exchange-plan/]: "
if "!SOURCE!"=="" set SOURCE=https://hentai20.io/manga/milf-exchange-plan/
set /p CH_RANGE="Enter Chapter Range (e.g. all, 1, 1-3) [Press Enter for all]: "
if "!CH_RANGE!"=="" set CH_RANGE=all
echo.
python run_pipeline.py --input "!SOURCE!" --chapters !CH_RANGE! --pipeline ingest
goto END

:OPTION_2
cls
echo ===============================================================================
echo [2] Pipeline 2: Extract Dialogues (OCR ^& Dialogue Polishing)
echo ===============================================================================
echo.
set /p SOURCE="Enter Manga URL or Local Folder [Press Enter for default: https://hentai20.io/manga/milf-exchange-plan/]: "
if "!SOURCE!"=="" set SOURCE=https://hentai20.io/manga/milf-exchange-plan/
set /p CH_RANGE="Enter Chapter Range (e.g. all, 1, 1-3) [Press Enter for all]: "
if "!CH_RANGE!"=="" set CH_RANGE=all
echo.
python run_pipeline.py --input "!SOURCE!" --chapters !CH_RANGE! --pipeline extract -w 2
goto END

:OPTION_3
cls
echo ===============================================================================
echo [3] Pipeline 3: Make Voice ^& 1080p Video (Media Composition)
echo ===============================================================================
echo.
set /p SOURCE="Enter Manga URL or Local Folder [Press Enter for default: https://hentai20.io/manga/milf-exchange-plan/]: "
if "!SOURCE!"=="" set SOURCE=https://hentai20.io/manga/milf-exchange-plan/
set /p CH_RANGE="Enter Chapter Range (e.g. all, 1, 1-3) [Press Enter for all]: "
if "!CH_RANGE!"=="" set CH_RANGE=all
set /p VOICE="Enter Voice (e.g. adam, george, recap_male) [Press Enter for default: adam]: "
if "!VOICE!"=="" set VOICE=adam
echo.
python run_pipeline.py --input "!SOURCE!" --chapters !CH_RANGE! --pipeline media -v !VOICE! --intro --pause 1.2 -w 2
goto END

:OPTION_4
cls
echo ===============================================================================
echo [4] Pipeline 4: Create Summary Video ^& Final Thumbnail
echo ===============================================================================
echo.
set /p SOURCE="Enter Manga URL or Local Folder [Press Enter for default: https://hentai20.io/manga/milf-exchange-plan/]: "
if "!SOURCE!"=="" set SOURCE=https://hentai20.io/manga/milf-exchange-plan/
set /p CH_RANGE="Enter Chapter Range (e.g. all, 1, 1-3) [Press Enter for all]: "
if "!CH_RANGE!"=="" set CH_RANGE=all
echo.
python run_pipeline.py --input "!SOURCE!" --chapters !CH_RANGE! --pipeline summary
goto END

:OPTION_5
cls
echo ===============================================================================
echo [5] Run All Pipelines (Complete End-to-End)
echo ===============================================================================
echo.
set /p SOURCE="Enter Manga URL or Local Folder [Press Enter for default: https://hentai20.io/manga/milf-exchange-plan/]: "
if "!SOURCE!"=="" set SOURCE=https://hentai20.io/manga/milf-exchange-plan/
set /p CH_RANGE="Enter Chapter Range (e.g. all, 1, 1-3) [Press Enter for all]: "
if "!CH_RANGE!"=="" set CH_RANGE=all
set /p VOICE="Enter Voice (e.g. adam, george, recap_male) [Press Enter for default: adam]: "
if "!VOICE!"=="" set VOICE=adam
echo.
python run_pipeline.py --input "!SOURCE!" --chapters !CH_RANGE! --pipeline all -v !VOICE! --intro --pause 1.2 -w 2
goto END

:END
if !ERRORLEVEL! NEQ 0 (
    echo.
    echo ===============================================================================
    echo [ERROR] Pipeline stopped with exit code !ERRORLEVEL!. Please check the error above.
    echo ===============================================================================
    echo.
    pause
    goto MENU
)
echo.
echo ===============================================================================
echo [SUCCESS] Run Finished! Generated videos and thumbnails are in the 'output' folder.
echo ===============================================================================
echo.
pause
goto MENU

:EXIT
echo Exiting Spicy Manga Pipeline.
exit /b 0
