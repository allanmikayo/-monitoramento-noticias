@echo off
REM Indices ANBIMA (30/11/2026): resultados diarios do IDA e do IMA para os
REM graficos "Desempenho dos Indices" da pagina inicial. Na nuvem roda sozinho
REM (GitHub Actions, indices_anbima.yml); use este arquivo so para forcar uma
REM rodada.
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
python -m scripts.fetch_indices_anbima
echo.
pause
