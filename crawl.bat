@echo off
cd /d "%~dp0"

if not exist ".venv311\Scripts\python.exe" (
    echo.
    echo   .venv311 not found. Create a 64-bit env for ddddocr first:
    echo.
    echo     uv venv .venv311 --python 3.11
    echo     uv pip install --python .venv311\Scripts\python.exe ddddocr httpx beautifulsoup4 lxml pillow
    echo.
    pause
    exit /b 1
)

echo.
echo   Crawling classroom occupancy: current term, weeks 1-16, all campuses
echo.
".venv311\Scripts\python.exe" -m roomlens crawl --weeks 1-16

if errorlevel 1 (
    echo.
    echo   Crawl failed. If session expired, log in again:
    echo     .venv311\Scripts\python.exe -m roomlens login -u YOUR_ID --ocr
    echo.
)

echo.
pause