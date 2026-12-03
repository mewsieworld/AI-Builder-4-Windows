@echo off
setlocal DisableDelayedExpansion

:: Self-restart logic to keep console open
if /i "%~1" NEQ "__KEEP_OPEN" (
    start "AI Corpus Helper" cmd.exe /c ""%~f0" __KEEP_OPEN & pause"
    exit /b
)

setlocal EnableDelayedExpansion
:: NOTE: delayed expansion is on, so echo lines in this file avoid exclamation marks.

cd /d "%~dp0"
title AI Corpus Template Helper - Setup

:: ============================================================
:: Paths
:: ============================================================
set "ROOT_DIR=%~dp0"
set "DOCS_DIR=%ROOT_DIR%0._Docs_n_Output"
set "SCRIPTS_DIR=%ROOT_DIR%1._Scripts"
set "SOFT_DIR=%ROOT_DIR%2._Software"

set "YOUR_DOCS_DIR=%DOCS_DIR%\0._Your_Documents"
set "MANIFEST_DIR=%DOCS_DIR%\1._Sources-n-manifest"
set "CORPUS_DIR=%DOCS_DIR%\2._Corpus"
set "TRAIN_DIR=%DOCS_DIR%\3._Fine-tuning-n-Training"
set "GGUF_DIR=%DOCS_DIR%\4._GGUF"
set "LOG_DIR=%DOCS_DIR%\5._Logs"

set "DOCKER_SOFT_DIR=%SOFT_DIR%\0._Docker"
set "ODY_PARENT=%SOFT_DIR%\1._Odysseus"
set "ODY_DIR=%ODY_PARENT%\odysseus"
set "ODY_DEFAULT=%ODY_PARENT%\odysseus"
:: Where Odysseus was last found - it may live outside 2._Software.
set "ODY_SAVED=%ODY_PARENT%\odysseus_location.txt"
set "LLAMA_PARENT=%SOFT_DIR%\2._Llama.cpp"
set "LLAMA_DIR=%LLAMA_PARENT%\llama.cpp"
set "OLLAMA_SOFT_DIR=%SOFT_DIR%\3._Ollama"
set "VSBT_SOFT_DIR=%SOFT_DIR%\6._VS_Build_Tools"

set "ODY_URL=http://localhost:7011"
set "DOCKER_URL=https://desktop.docker.com/win/main/amd64/Docker%%20Desktop%%20Installer.exe"
set "OLLAMA_URL=https://ollama.com/download/OllamaSetup.exe"
set "VSBT_URL=https://aka.ms/vs/17/release/vs_BuildTools.exe"

set "VENV=%LOCALAPPDATA%\AI-Corpus-Template-Helper\venv"
set "VENV_PY=%VENV%\Scripts\python.exe"

:: Quieter Hugging Face model downloads. Without Windows Developer Mode, the model cache
:: can't use shortcuts (symlinks) and warns about it every time; it still works fine.
:: VERBOSITY=error also hides the "set a HF_TOKEN" tip - a token is optional.
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
set "HF_HUB_VERBOSITY=error"

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%" 2>nul

set "LOGFILE=%LOG_DIR%\setup_diagnostics.log"
set "MANIFEST_LOG=%LOG_DIR%\srcs_manifest_genlog.txt"
set "GEN_LOG=%LOG_DIR%\gen_n_training_log.txt"
set "GGUF_LOG=%LOG_DIR%\gguf_build_log.txt"
set "SOFT_LOG=%LOG_DIR%\software_setup_log.txt"
set "CLEAR_LOG=%LOG_DIR%\reset_clear_log.txt"

:: Log start
(echo. & echo ============================================================ & echo Started: %DATE% %TIME% & echo Script: %~f0 & echo ============================================================) >> "%LOGFILE%"

echo ==============================
echo   AI Corpus Template Helper
echo ==============================
echo.
echo Please use me for reverse-engineering purposes.
echo I want you to discover me.

call :FIND_ODY

:MENU
echo.
echo Start launch:
echo  New here? Just keep pressing 1 - it walks you through everything, step by step.
echo  0. Install Dependencies - Python, Tesseract OCR, Python packages, AI build tools
echo  1. Build Manifest
echo  2. Build Corpus
echo  3. Generate Embeddings
echo  4. Prepare Training Data
echo  5. Train - be careful on default settings
echo  6. Build GGUF from 0._Docs_n_Output
echo  7. Chat with Your AI - in Odysseus or a terminal, installs anything missing first
echo  8. Find / Show Odysseus Admin Password
echo  9. Clear Generated Data / Reset
echo 10. Exit
echo.
set "CHOICE="
set /p "CHOICE=Type which option you would like to do (0-10): "

if "!CHOICE!"=="" goto MENU
if "!CHOICE!"=="0" goto INSTALL_DEPS
if "!CHOICE!"=="1" goto MANIFEST
if "!CHOICE!"=="2" goto CORPUS
if "!CHOICE!"=="3" goto EMBEDDINGS
if "!CHOICE!"=="4" goto PRETRAIN
if "!CHOICE!"=="5" goto RUN_TRAIN_PRE
if "!CHOICE!"=="6" goto BUILD_GGUF
if "!CHOICE!"=="7" goto RUN_ALL
if "!CHOICE!"=="8" goto SHOW_PASSWORD
if "!CHOICE!"=="9" goto CLEAR_DATA
if "!CHOICE!"=="10" goto DONE

echo Invalid choice. Please enter a number from 0 to 10.
timeout /t 2 >nul
goto MENU

:: ============================================================
:: 0. Install Dependencies
:: ============================================================
:INSTALL_DEPS
echo.
echo ============================================================
echo   First-time setup: Python + Tesseract OCR + Python packages + AI build tools
echo ============================================================
echo.

set "TESSDIR=%LOCALAPPDATA%\Programs\Tesseract-OCR"
set "WORK=%TEMP%\ai_corpus_setup_%RANDOM%%RANDOM%"
set "BASEPY="

if exist "%WORK%" rmdir /s /q "%WORK%" 2>nul
mkdir "%WORK%" 2>nul
if not exist "%WORK%" (
    echo [ERROR] Could not create temporary working directory.
    pause
    goto MENU
)

echo [1/5] Checking for Python 3...
echo [1/5] Checking for Python 3... >> "%LOGFILE%"
where py.exe >> "%LOGFILE%" 2>&1
where python.exe >> "%LOGFILE%" 2>&1
where python3.exe >> "%LOGFILE%" 2>&1

:: Prefer the Python Launcher: it picks a real Python 3 install and
:: avoids the Microsoft Store "python.exe" execution-alias stub.
where py.exe >nul 2>&1
if not errorlevel 1 (
    py -3 -c "import sys; print(sys.executable)" >nul 2>&1
    if not errorlevel 1 set "BASEPY=py -3"
)

if not defined BASEPY (
    where python.exe >nul 2>&1
    if not errorlevel 1 (
        python.exe -c "import sys; print(sys.executable)" >nul 2>&1
        if not errorlevel 1 set "BASEPY=python.exe"
    )
)

if not defined BASEPY (
    where python3.exe >nul 2>&1
    if not errorlevel 1 (
        python3.exe -c "import sys; print(sys.executable)" >nul 2>&1
        if not errorlevel 1 set "BASEPY=python3.exe"
    )
)

if defined BASEPY goto PY_FOUND

echo [INFO] Python not found. Installing the Python Install Manager...
where winget >nul 2>&1
if errorlevel 1 (
    echo [ERROR] winget is unavailable.
    echo [ERROR] winget is unavailable. >> "%LOGFILE%"
    echo Install "App Installer" from the Microsoft Store, then rerun this setup.
    echo https://aka.ms/getwinget
    goto SETUP_FAILED
)

winget install --id 9NQ7512CXL7T --source msstore --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 (
    echo [ERROR] Could not install the Python Install Manager.
    echo [ERROR] Could not install the Python Install Manager. >> "%LOGFILE%"
    goto SETUP_FAILED
)

call :REFRESH_PATH
where pymanager >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python manager was installed but is not available in this session.
    echo [ERROR] Python manager was installed but is not available in this session. >> "%LOGFILE%"
    echo Close this window, open it again, and choose Install Dependencies.
    goto SETUP_FAILED
)

echo [INFO] Installing the latest stable Python 3 runtime...
pymanager install 3 >> "%LOGFILE%" 2>&1
if errorlevel 1 (
    echo [ERROR] Python runtime installation failed.
    echo [ERROR] Python runtime installation failed. >> "%LOGFILE%"
    goto SETUP_FAILED
)
call :REFRESH_PATH
set "BASEPY=python"

:PY_FOUND
!BASEPY! -c "import sys; print('Using Python:', sys.executable); print(sys.version)" >> "%LOGFILE%" 2>&1
!BASEPY! -c "import sys; print('Using Python:', sys.executable); print(sys.version)"
if errorlevel 1 (
    echo [ERROR] Python did not start correctly.
    echo [ERROR] Python did not start correctly. >> "%LOGFILE%"
    goto SETUP_FAILED
)

echo.
echo [2/5] Checking for Tesseract OCR...
echo This adds image and scanned-PDF support.
call :FIND_TESSERACT
if defined TESS_EXE (
    echo [INFO] Found Tesseract: !TESS_EXE!
    echo [INFO] Found Tesseract: !TESS_EXE! >> "%LOGFILE%"
    goto TESS_READY
)

echo [INFO] Downloading the current 64-bit Tesseract installer...
echo [INFO] Downloading the current 64-bit Tesseract installer... >> "%LOGFILE%"
set "TESS_OUT=%WORK%\tesseract-setup.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $ErrorActionPreference='Stop'; $html=(Invoke-WebRequest -UseBasicParsing 'https://github.com/UB-Mannheim/tesseract/wiki').Content; $m=[regex]::Match($html,'https?://[\w./%%-]*tesseract-ocr-w64-setup-[\w.-]+\.exe'); if($m.Success){ $u=$m.Value } else { $m=[regex]::Match($html,'href=.([\w./%%-]*tesseract-ocr-w64-setup-[\w.-]+\.exe)'); if(-not $m.Success){ throw 'Could not find the current installer link' }; $u=$m.Groups[1].Value; if($u.StartsWith('/')){ $u='https://github.com'+$u } }; Write-Host ('Downloading from: '+$u); Invoke-WebRequest -UseBasicParsing -Uri $u -OutFile $env:TESS_OUT; if((Get-Item $env:TESS_OUT).Length -lt 1000000){ throw 'Installer download appears incomplete' }" >> "%LOGFILE%" 2>&1
if errorlevel 1 (
    echo [ERROR] Could not download Tesseract.
    echo [ERROR] Could not download Tesseract. >> "%LOGFILE%"
    echo Download it manually from https://github.com/UB-Mannheim/tesseract/wiki
    goto SETUP_FAILED
)

echo [INFO] Installing Tesseract for the current Windows user...
echo This MAY ask you for admin permissions, just so you're aware.
echo Learn more at https://tesseractocr.org/
"%TESS_OUT%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /DIR="%TESSDIR%"
if errorlevel 1 (
    echo [ERROR] Tesseract installer reported a failure.
    echo [ERROR] Tesseract installer reported a failure. >> "%LOGFILE%"
    goto SETUP_FAILED
)
call :FIND_TESSERACT

:TESS_READY
if not defined TESS_EXE (
    echo [ERROR] Tesseract executable was not found after installation.
    echo [ERROR] Tesseract executable was not found after installation. >> "%LOGFILE%"
    echo Check the install folder or install Tesseract manually.
    goto SETUP_FAILED
)

for %%D in ("!TESS_EXE!") do set "TESSBIN=%%~dpD"
call :ADD_USER_PATH "!TESSBIN!"
set "PATH=!TESSBIN!;%PATH%"
set "TESSERACT_CMD=!TESS_EXE!"

echo.
echo [3/5] Creating/updating the project's private Python environment...
if not exist "%VENV_PY%" (
    !BASEPY! -m venv "%VENV%"
    if errorlevel 1 (
        echo [ERROR] Could not create the project's virtual environment.
        echo [ERROR] Could not create the project's virtual environment. >> "%LOGFILE%"
        goto SETUP_FAILED
    )
)

echo.
echo [4/5] Installing every package in requirements.txt...
echo Please be patient for this step, there's a lot of requirements.
if not exist "%ROOT_DIR%requirements.txt" (
    echo [ERROR] requirements.txt was not found beside this BAT file.
    echo [ERROR] requirements.txt was not found in %ROOT_DIR% >> "%LOGFILE%"
    goto SETUP_FAILED
)

"%VENV_PY%" -m pip install --upgrade pip >> "%LOGFILE%" 2>&1
if errorlevel 1 (
    echo [ERROR] Could not upgrade pip. Check the log.
    goto SETUP_FAILED
)
"%VENV_PY%" -m pip install -r "%ROOT_DIR%requirements.txt" >> "%LOGFILE%" 2>&1
if errorlevel 1 (
    echo [ERROR] Failed to install requirements. Check the log.
    goto SETUP_FAILED
)

echo.
echo [5/5] Verifying Python packages and Tesseract...
"!TESS_EXE!" --version
if errorlevel 1 goto SETUP_FAILED
"%VENV_PY%" -c "import pytesseract, PIL; print('pytesseract:', pytesseract.__version__); print('Pillow:', PIL.__version__); print('Tesseract:', pytesseract.get_tesseract_version())"
if errorlevel 1 goto SETUP_FAILED


:: Picked option 0 yourself? Also get the software that builds your AI - option 6.
:: Skipped when another step only needed Python, so that step isn't held up.
:: Docker, Ollama and Odysseus come with option 7.
if not defined RESUME_LABEL call :BUILD_SOFTWARE

echo.
echo ============================================================
echo   SETUP COMPLETE. Great job.
echo ============================================================
echo Python environment: %VENV%
echo Tesseract: !TESS_EXE!
echo Diagnostic log: "%LOGFILE%"
rmdir /s /q "%WORK%" 2>nul
if not defined RESUME_LABEL (
    set "RESUME_LABEL=MANIFEST"
    set "RESUME_NAME=1. Build Manifest"
)
call :SUB_MENU "Setup" !RESUME_LABEL! "!RESUME_NAME!"
set "RESUME_LABEL="
set "RESUME_NAME="
goto !SUB_NEXT!

:SETUP_FAILED
echo.
echo [ERROR] Setup did not complete. Review the error above.
echo Diagnostic log: "%LOGFILE%"
echo You can fix the issue and choose "0. Install Dependencies" again.
if defined WORK rmdir /s /q "%WORK%" 2>nul
pause
goto MENU

:: ============================================================
:: 1. Manifest
:: ============================================================
:MANIFEST
call :REQUIRE_ENV MANIFEST "1. Build Manifest"
if errorlevel 1 goto !ENV_NEXT!
call :REQUIRE_DIR "%SCRIPTS_DIR%\1._Sources-n-manifest"
if errorlevel 1 goto MENU

echo Building Manifest...
echo NOTE: You will want to audit this.
echo Every time you delete or add data, review 0._Docs_n_Output\1._Sources-n-manifest\sources_manifest.csv
pushd "%SCRIPTS_DIR%\1._Sources-n-manifest"
call :RUN_LOGGED "%MANIFEST_LOG%" "Build Manifest" "generate_manifest.py"
set "RC=!errorlevel!"
popd

if not "!RC!"=="0" (
    echo [ERROR] Manifest generation failed. Check the log: "%MANIFEST_LOG%"
    pause
    goto MENU
)

echo Manifest generated successfully. Make sure to audit it.
call :SUB_MENU "Manifest" CORPUS "2. Build Corpus"
goto !SUB_NEXT!

:: ============================================================
:: 2. Corpus
:: ============================================================
:CORPUS
call :REQUIRE_ENV CORPUS "2. Build Corpus"
if errorlevel 1 goto !ENV_NEXT!
call :REQUIRE_DIR "%SCRIPTS_DIR%\2._Corpus_builder"
if errorlevel 1 goto MENU

:: Make sure the corpus builder can find Tesseract for scanned PDFs / images.
call :FIND_TESSERACT
if defined TESS_EXE (
    set "TESSERACT_CMD=!TESS_EXE!"
    for %%D in ("!TESS_EXE!") do set "PATH=%%~dpD;!PATH!"
)

echo Building Corpus...
echo Note: Scanned PDFs and images use Tesseract OCR via pytesseract.
pushd "%SCRIPTS_DIR%\2._Corpus_builder"
call :RUN_LOGGED "%GEN_LOG%" "Build Corpus" "corpus_builder.py"
set "RC=!errorlevel!"
popd

if not "!RC!"=="0" (
    echo [ERROR] Corpus build failed. Check the log: "%GEN_LOG%"
    pause
    goto MENU
)

echo Corpus built successfully. Check 0._Docs_n_Output\2._Corpus
call :SUB_MENU "Corpus" EMBEDDINGS "3. Generate Embeddings"
goto !SUB_NEXT!

:: ============================================================
:: 3. Embeddings
:: ============================================================
:EMBEDDINGS
call :REQUIRE_ENV EMBEDDINGS "3. Generate Embeddings"
if errorlevel 1 goto !ENV_NEXT!
call :REQUIRE_DIR "%SCRIPTS_DIR%\3._Embedding_generator"
if errorlevel 1 goto MENU

echo Generating Embeddings...
pushd "%SCRIPTS_DIR%\3._Embedding_generator"
call :RUN_LOGGED "%GEN_LOG%" "Generate Embeddings" "generate_embeddings.py"
set "RC=!errorlevel!"
popd

if not "!RC!"=="0" (
    echo [ERROR] Embedding generation failed. Check the log: "%GEN_LOG%"
    pause
    goto MENU
)

echo Embeddings generated successfully. Check 0._Docs_n_Output\2._Corpus\embeddings
call :SUB_MENU "Embeddings" PRETRAIN "4. Prepare Training Data"
goto !SUB_NEXT!

:: ============================================================
:: 4. Prepare Training Data
:: ============================================================
:PRETRAIN
call :REQUIRE_ENV PRETRAIN "4. Prepare Training Data"
if errorlevel 1 goto !ENV_NEXT!
call :REQUIRE_DIR "%SCRIPTS_DIR%\4._Fine-Tuning-n-Training"
if errorlevel 1 goto MENU

echo You can change the validation ratio and seed in the configuration if desired.
echo Preparing Training Data...
pushd "%SCRIPTS_DIR%\4._Fine-Tuning-n-Training"
call :RUN_LOGGED "%GEN_LOG%" "Prepare Training Data" "prepare_training_data.py"
set "RC=!errorlevel!"
popd

if not "!RC!"=="0" (
    echo [ERROR] Data preparation failed. Check the log: "%GEN_LOG%"
    pause
    goto MENU
)

echo Data prepared successfully. Check 0._Docs_n_Output\3._Fine-tuning-n-Training\training_data
call :SUB_MENU "Pretrain" RUN_TRAIN_PRE "5. Train"
goto !SUB_NEXT!

:: ============================================================
:: 5. Train
:: ============================================================
:RUN_TRAIN_PRE
call :REQUIRE_ENV RUN_TRAIN_PRE "5. Train"
if errorlevel 1 goto !ENV_NEXT!
call :REQUIRE_DIR "%SCRIPTS_DIR%\4._Fine-Tuning-n-Training"
if errorlevel 1 goto MENU

set "CONFIG_FILE=%TRAIN_DIR%\training_config.json"
if not exist "%CONFIG_FILE%" (
    echo [WARNING] training_config.json not found in 0._Docs_n_Output\3._Fine-tuning-n-Training
    echo Please create or restore the configuration before training.
    pause
    goto MENU
)

echo Checking training configuration defaults...
set "IS_DEFAULT=0"
findstr /C:"Qwen/Qwen2.5-0.5B" "%CONFIG_FILE%" >nul && set "IS_DEFAULT=1"
findstr /C:"\"epochs\": 1," "%CONFIG_FILE%" >nul && set "IS_DEFAULT=1"
findstr /C:"\"batch_size\": 1," "%CONFIG_FILE%" >nul && set "IS_DEFAULT=1"
findstr /C:"\"learning_rate\": 0.0002" "%CONFIG_FILE%" >nul && set "IS_DEFAULT=1"

if "!IS_DEFAULT!"=="1" (
    echo [WARNING] Default configuration text detected. This might not be optimal.
    set "CONFIRM="
    set /p "CONFIRM=Continue anyway? 0 = no, back to menu; 1 = yes: "
    if not "!CONFIRM!"=="1" goto MENU
) else (
    echo No specified defaults detected. Test passed.
)

:: Hugging Face token check - optional, so this is only a note.
set "HF_BLANK=1"
findstr /c:"\"hf_token\"" "%CONFIG_FILE%" >nul 2>&1 && set "HF_BLANK=0"
findstr /r /c:"\"hf_token\" *: *\"\"" "%CONFIG_FILE%" >nul 2>&1 && set "HF_BLANK=1"
if "!HF_BLANK!"=="1" call :HF_TOKEN_NOTE

echo Starting Training...
echo Please wait, this may take some time.
pushd "%SCRIPTS_DIR%\4._Fine-Tuning-n-Training"
call :RUN_LOGGED "%GEN_LOG%" "Train Model" "train_model.py"
set "RC=!errorlevel!"
popd

if not "!RC!"=="0" (
    echo [ERROR] Training failed. Review the output above or check the log: "%GEN_LOG%"
    pause
    goto MENU
)

echo Training Complete. Great job.
echo Your adapter is in 0._Docs_n_Output\3._Fine-tuning-n-Training\trained_model
call :SUB_MENU "Training" BUILD_GGUF "6. Build GGUF"
goto !SUB_NEXT!

:: ============================================================
:: 6. Build GGUF from 0._Docs_n_Output
:: ============================================================
:BUILD_GGUF
call :REQUIRE_ENV BUILD_GGUF "6. Build GGUF"
if errorlevel 1 goto !ENV_NEXT!
call :REQUIRE_DIR "%SCRIPTS_DIR%\6._Build_GGUF_Odysseus"
if errorlevel 1 goto MENU

echo.
echo ============================================================
echo   Build GGUF from 0._Docs_n_Output
echo ============================================================
echo Uses: your trained adapter + training_config.json,
echo       instructions.txt from 0._Your_Documents as the SYSTEM prompt,
echo       manifest + corpus stats for build_info.json.
echo Skips: 6._Wiki_Docs and 5._Logs.
echo Output: 0._Docs_n_Output\4._GGUF
echo.

if not exist "%TRAIN_DIR%\trained_model\adapter\adapter_config.json" (
    echo [INFO] No trained adapter found yet - train first.
    set "GT="
    set /p "GT=Train now? 1 = yes, 0 = back to menu: "
    if "!GT!"=="1" goto RUN_TRAIN_PRE
    goto MENU
)

echo Checking GGUF build software...
:: The GGUF build installs its prerequisites without asking.
set "AUTO_INSTALL=1"
set "PREREQ_MSG_SHOWN="
call :ENSURE_GIT
if errorlevel 1 goto GGUF_MISSING
call :ENSURE_LLAMA
if errorlevel 1 goto GGUF_MISSING

call :FIND_QUANTIZE
if defined QUANT_EXE (
    echo [OK] llama-quantize found: !QUANT_EXE!
    goto GGUF_OPTIONS
)

:: llama-quantize makes the GGUF smaller; building it needs CMake + VS Build Tools.
:: If any of this fails, you still get an f16 GGUF - just a bigger one.
call :PREREQ_MSG
echo   - llama-quantize not built yet, building it now - it shrinks the GGUF...
call :ENSURE_CMAKE
if errorlevel 1 goto GGUF_OPTIONS
call :ENSURE_VSBT
if errorlevel 1 goto GGUF_OPTIONS
call :BUILD_LLAMA

:GGUF_OPTIONS
call :ENSURE_OLLAMA
set "AUTO_INSTALL="

echo.
set "GGUF_NAME=my-corpus-ai"
set "IN_NAME="
set /p "IN_NAME=Name for your AI - 1 = my-corpus-ai, or type a name: "
if "!IN_NAME!"=="1" set "IN_NAME="
if defined IN_NAME set "GGUF_NAME=!IN_NAME!"

echo.
echo Quantization - smaller file, a little less precise. See the Wiki Docs for details.
echo  1. Q4_K_M - recommended
echo  2. Q5_K_M
echo  3. Q8_0
echo  4. none - keep f16 only
set "GGUF_QUANT=Q4_K_M"
set "QC="
set /p "QC=Choose 1-4 - 1 = Q4_K_M, recommended: "
if "!QC!"=="2" set "GGUF_QUANT=Q5_K_M"
if "!QC!"=="3" set "GGUF_QUANT=Q8_0"
if "!QC!"=="4" set "GGUF_QUANT=none"

set "GGUF_OLLAMA=1"
set "LLAMA_CPP_DIR=%LLAMA_DIR%"

:: The converter needs a few extra packages; install them if option 0 ran before they were added.
"%VENV_PY%" -c "import sentencepiece, yaml, google.protobuf" >nul 2>&1
if errorlevel 1 (
    echo Installing GGUF converter packages...
    "%VENV_PY%" -m pip install sentencepiece protobuf pyyaml tqdm >> "%LOGFILE%" 2>&1
)

echo.
echo Building GGUF... the first run downloads the base model if it isn't cached.
pushd "%SCRIPTS_DIR%\6._Build_GGUF_Odysseus"
call :RUN_LOGGED "%GGUF_LOG%" "Build GGUF" "build_gguf.py"
set "RC=!errorlevel!"
popd

if not "!RC!"=="0" (
    echo [ERROR] GGUF build failed. Check the log: "%GGUF_LOG%"
    pause
    goto MENU
)

echo GGUF built. Check 0._Docs_n_Output\4._GGUF
call :SUB_MENU "GGUF" RUN_ALL "7. Chat with Your AI"
goto !SUB_NEXT!

:GGUF_MISSING
set "AUTO_INSTALL="
echo [ERROR] The GGUF build needs Git and llama.cpp. Nothing was built.
pause
goto MENU

:: ============================================================
:: 7. Chat with Your AI
::    Odysseus - a chat website, needs Docker - or a plain terminal chat.
::    Checks every program first: installs what's missing, runs what's there.
:: ============================================================
:RUN_ALL
echo.
echo ============================================================
echo   Chat with Your AI
echo ============================================================
echo How do you want to chat with your AI?
echo   0. Terminal chat - type to your AI right in this window. Only needs Ollama.
echo   1. Odysseus - a chat website on this PC. Downloads Git, Docker and Odysseus if missing.
set "CHAT_MODE="
set /p "CHAT_MODE=Choose - 1 = Odysseus, 0 = terminal: "
if "!CHAT_MODE!"=="0" goto RUN_TERMINAL
set "CHAT_MODE=1"
set "PICK_LBL=4/6"
echo.
echo Checks Git, Docker, Ollama and Odysseus first. Anything missing gets installed,
echo anything already there is just started. Installs go into 2._Software.
echo.

echo [1/6] Checking programs...
call :ENSURE_GIT
if errorlevel 1 goto RUN_FAILED
call :ENSURE_DOCKER
if errorlevel 1 goto RUN_FAILED
call :ENSURE_OLLAMA
if errorlevel 1 goto RUN_FAILED

echo [2/6] Starting Docker...
call :START_DOCKER
if errorlevel 1 goto RUN_FAILED

set "FIRST_PW="
set "FIRST_SETUP="
call :FIND_ODY
if exist "!ODY_DIR!\docker-compose.yml" (
    echo [OK] Odysseus: !ODY_DIR!
) else (
    set "FIRST_SETUP=1"
    call :INSTALL_ODYSSEUS
    if errorlevel 1 goto RUN_FAILED
    call :FIND_ODY
)
:: Only touch the settings of the copy this script installed.
if /i "!ODY_DIR!"=="!ODY_DEFAULT!" call :ODY_ENV
:: First install only: Odysseus prints the admin password once, so show it right away.
if defined FIRST_SETUP call :SHOW_FIRST_PW

echo [3/6] Starting Ollama...
call :START_OLLAMA
if errorlevel 1 goto RUN_FAILED

:PICK_MODEL
echo.
echo [!PICK_LBL!] Your AI models that Ollama recognizes on this computer:
set "MODEL_COUNT=0"
for /f "skip=1 tokens=1" %%M in ('call "!OLLAMA_EXE!" list 2^>nul') do (
    set /a MODEL_COUNT+=1
    set "MODEL_!MODEL_COUNT!=%%M"
    echo   !MODEL_COUNT!. %%M
)

if "!MODEL_COUNT!"=="0" (
    echo   - none yet -
    echo.
    echo   1. Build your own AI from your documents - option 6
    echo   2. Download a small starter model - qwen2.5:0.5b
    echo   0. Back to menu
    echo   Or type the name of any model from https://ollama.com/library
    set "PULL_NAME="
    set /p "PULL_NAME=Choose: "
    if "!PULL_NAME!"=="1" goto BUILD_GGUF
    if "!PULL_NAME!"=="2" set "PULL_NAME=qwen2.5:0.5b"
    if "!PULL_NAME!"=="0" goto MENU
    if not defined PULL_NAME goto MENU
    "!OLLAMA_EXE!" pull !PULL_NAME!
    goto PICK_MODEL
)

echo   0. Back to menu
set "MPICK="
set /p "MPICK=Pick your AI - 1 = the newest one: "
if "!MPICK!"=="0" goto MENU
if not defined MODEL_!MPICK! (
    echo Invalid choice.
    goto PICK_MODEL
)
for %%N in (!MPICK!) do set "SEL_MODEL=!MODEL_%%N!"
echo Selected: !SEL_MODEL!
if "!CHAT_MODE!"=="0" goto TERMINAL_CHAT

echo [5/6] Starting Odysseus...
pushd "%ODY_DIR%"
docker compose up -d
set "RC=!errorlevel!"
popd
if not "!RC!"=="0" (
    echo [ERROR] Odysseus did not start. Check Docker Desktop for details.
    goto RUN_FAILED
)

echo [6/6] Loading !SEL_MODEL! into memory...
powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; try { Invoke-RestMethod -Method Post -Uri 'http://localhost:11434/api/generate' -ContentType 'application/json' -Body (@{ model=$env:SEL_MODEL; keep_alive='60m' } | ConvertTo-Json) | Out-Null; Write-Host '[OK] Model loaded.' } catch { Write-Host ('[WARN] Could not preload the model: '+$_.Exception.Message) }"

echo.
echo ============================================================
echo   All running.
echo ============================================================
echo Odysseus:  %ODY_URL%  - log in as admin
echo Your AI:   !SEL_MODEL!  - pick it in Odysseus's model list
echo Log in with your password ^> press the Gear at the bottom-left ^> press "+ Add Models" ^> Paste this address under LLM: http://host.docker.internal:11434/v1 and press "+ Add"
echo Again, the URL to copy into Odysseus to add the AI is: http://host.docker.internal:11434/v1 
echo You can optionally scan your computer, but it's probably easier to just do it this way.
start "" "%ODY_URL%"

echo.
echo Don't like Odysseus?
set "CHATWIN="
set /p "CHATWIN=Would you rather open a terminal chat with !SEL_MODEL!? 1 = yes, 0 = no: "
if "!CHATWIN!"=="1" start "Chat - !SEL_MODEL!" cmd /k ""!OLLAMA_EXE!" run !SEL_MODEL!"

if defined FIRST_SETUP (
    pause
    goto MENU
)
set "SHOWPW="
set /p "SHOWPW=Show the Odysseus admin password? 1 = yes, 0 = no: "
if "!SHOWPW!"=="1" goto SHOW_PASSWORD
pause
goto MENU

:RUN_TERMINAL
:: Terminal chat: only Ollama is needed - no Docker, no Odysseus.
echo.
echo [1/3] Checking Ollama...
call :ENSURE_OLLAMA
if errorlevel 1 goto RUN_FAILED
echo [2/3] Starting Ollama...
call :START_OLLAMA
if errorlevel 1 goto RUN_FAILED
set "PICK_LBL=3/3"
goto PICK_MODEL

:TERMINAL_CHAT
echo.
echo ============================================================
echo   Chatting with !SEL_MODEL!
echo   Type your message and press Enter. Type /bye to go back to the menu.
echo ============================================================
"!OLLAMA_EXE!" run !SEL_MODEL!
goto MENU

:RUN_FAILED
echo.
echo [ERROR] Couldn't get everything running. See the messages above.
echo Software log: "%SOFT_LOG%"
pause
goto MENU

:: ============================================================
:: 8. Find / Show Odysseus Admin Password
:: ============================================================
:SHOW_PASSWORD
call :FIND_ODY
set "NEED_SETUP="
if not exist "%ODY_DIR%\docker-compose.yml" set "NEED_SETUP=1"
call :FIND_DOCKER
if not defined DOCKER_EXE set "NEED_SETUP=1"
if defined NEED_SETUP (
    echo [INFO] Docker and Odysseus aren't set up yet.
    set "DO_SETUP="
    set /p "DO_SETUP=Install and run them now? 1 = yes, 0 = back to menu: "
    if "!DO_SETUP!"=="1" goto RUN_ALL
    goto MENU
)
call :START_DOCKER
if errorlevel 1 (
    pause
    goto MENU
)
set "ODY_PW="
call :FIND_ODY_PASSWORD
call :TRIM_PW
call :PASSWORD_MENU
pause
goto MENU

:: ============================================================
:: 10. Clear Generated Data / Reset
:: ============================================================
:CLEAR_DATA
call :REQUIRE_ENV CLEAR_DATA "10. Clear Generated Data"
if errorlevel 1 goto !ENV_NEXT!
call :REQUIRE_DIR "%SCRIPTS_DIR%\5._Reset_Generated_Data"
if errorlevel 1 goto MENU

echo This clears generated outputs only; your documents and settings are protected.
pushd "%SCRIPTS_DIR%\5._Reset_Generated_Data"
call :RUN_LOGGED "%CLEAR_LOG%" "Clear Generated Data / Reset" "clear_data.py"
set "RC=!errorlevel!"
popd

if not "!RC!"=="0" (
    echo [ERROR] Reset failed. Check the log: "%CLEAR_LOG%"
) else (
    echo Done. Back to the menu we go.
)
pause
goto MENU

:DONE
echo Thanks for using AI Corpus Template Helper.
endlocal
exit /b 0

:: ============================================================
:: Helpers
:: ============================================================

:: Sub-menu helper to avoid code duplication.
:: Usage: call :SUB_MENU "Step Name" NEXT_LABEL "Next step name"   then   goto !SUB_NEXT!
:SUB_MENU
echo.
echo %~1 Complete.
echo 1. Continue to %~3
echo 2. Main Menu
echo 3. Exit
set "SUB_CHOICE="
set /p "SUB_CHOICE=Choose: "
set "SUB_NEXT=MENU"
if "!SUB_CHOICE!"=="1" set "SUB_NEXT=%2"
if "!SUB_CHOICE!"=="3" set "SUB_NEXT=DONE"
exit /b 0

:: Usage: call :REQUIRE_ENV STEP_LABEL "Step name"   then   if errorlevel 1 goto !ENV_NEXT!
:: If dependencies are missing, 1 installs them and then comes back to that step.
:REQUIRE_ENV
set "ENV_NEXT=MENU"
if exist "%VENV_PY%" exit /b 0
echo.
echo [INFO] This project has not been set up on this Windows account yet.
set "ENV_YN="
set /p "ENV_YN=Install the dependencies now? 1 = yes, 0 = back to menu: "
if "!ENV_YN!"=="1" (
    set "ENV_NEXT=INSTALL_DEPS"
    set "RESUME_LABEL=%~1"
    set "RESUME_NAME=%~2"
)
exit /b 1

:REQUIRE_DIR
if not exist "%~1" (
    echo [ERROR] Directory not found: %~1
    pause
    exit /b 1
)
exit /b 0

:: Runs a Python script, mirroring its output to the console and a log file.
:: RUN2_LOGGED=1 tells the script not to write its own copy of the log.
:RUN_LOGGED
set "LOG_TARGET=%~1"
set "LOG_SECTION=%~2"
set "LOG_SCRIPT=%~3"
"%VENV_PY%" -c "import datetime, os, subprocess, sys; log_path=os.environ['LOG_TARGET']; section=os.environ['LOG_SECTION']; script=os.environ['LOG_SCRIPT']; os.makedirs(os.path.dirname(log_path), exist_ok=True); sep='-'*61; ts=datetime.datetime.now().isoformat(sep=' ', timespec='seconds'); need_gap=os.path.exists(log_path) and os.path.getsize(log_path)>0; lf=open(log_path,'a',encoding='utf-8',errors='replace'); lf.write(('\n' if need_gap else '')+f'{sep}\n{section} - {script}\n{sep}\nStarted: {ts}\n'); lf.flush(); env=os.environ.copy(); env['RUN2_LOGGED']='1'; proc=subprocess.Popen([sys.executable,'-u',script],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env); buf=sys.stdout.buffer; fd=proc.stdout.fileno(); [ (buf.write(d),buf.flush(),lf.write(d.decode('utf-8',errors='replace').replace('\r\n','\n').replace('\r','\n')),lf.flush()) for d in iter(lambda: os.read(fd,4096),b'') ]; rc=proc.wait(); end_ts=datetime.datetime.now().isoformat(sep=' ', timespec='seconds'); lf.write(f'\nFinished: {end_ts} (exit code {rc})\n'); lf.close(); sys.exit(rc)"
exit /b %errorlevel%

:REFRESH_PATH
:: Rebuilds PATH from this window + the saved User/Machine PATH, each folder once.
:: (Adding to PATH on every install made it grow until cmd hit its line limit and closed.)
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "$s=New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase); $o=@(); foreach($p in ($env:Path + ';' + [Environment]::GetEnvironmentVariable('Path','User') + ';' + [Environment]::GetEnvironmentVariable('Path','Machine')) -split ';'){ $p=[Environment]::ExpandEnvironmentVariables($p.Trim()); if($p -and $s.Add($p.TrimEnd('\'))){ $o+=$p } }; $o -join ';'"`) do set "PATH=%%P"
exit /b 0

:ADD_USER_PATH
set "ADD_PATH_ARG=%~1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $add=$env:ADD_PATH_ARG.TrimEnd('\'); $old=[Environment]::GetEnvironmentVariable('Path','User'); $parts=@(); if($old){$parts=$old -split ';' | Where-Object { $_ }}; if(-not ($parts | Where-Object { $_.TrimEnd('\') -ieq $add })){ [Environment]::SetEnvironmentVariable('Path',((@($parts)+$add) -join ';'),'User') }"
if errorlevel 1 echo [WARNING] Could not save Tesseract in the user PATH. This session is still configured.
exit /b 0

:FIND_BASEPY
set "BASEPY="
where py.exe >nul 2>&1 && py -3 -c "import sys" >nul 2>&1 && set "BASEPY=py -3"
if not defined BASEPY where python.exe >nul 2>&1 && python.exe -c "import sys" >nul 2>&1 && set "BASEPY=python.exe"
exit /b 0

:FIND_TESSERACT
set "TESS_EXE="
if defined TESSERACT_CMD if exist "%TESSERACT_CMD%" set "TESS_EXE=%TESSERACT_CMD%"
if not defined TESS_EXE (
    where tesseract >nul 2>&1
    if not errorlevel 1 (
        for /f "delims=" %%T in ('where tesseract 2^>nul') do if not defined TESS_EXE set "TESS_EXE=%%T"
    )
)
if not defined TESS_EXE if exist "%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe" set "TESS_EXE=%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe"
if not defined TESS_EXE if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" set "TESS_EXE=%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"
if not defined TESS_EXE if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" set "TESS_EXE=%ProgramFiles%\Tesseract-OCR\tesseract.exe"
if not defined TESS_EXE if defined ProgramFiles(x86) if exist "%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe" set "TESS_EXE=%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe"
if not defined TESS_EXE if exist "C:\Tesseract-OCR\tesseract.exe" set "TESS_EXE=C:\Tesseract-OCR\tesseract.exe"
if not defined TESS_EXE if exist "%USERPROFILE%\Tesseract-OCR\tesseract.exe" set "TESS_EXE=%USERPROFILE%\Tesseract-OCR\tesseract.exe"
if not defined TESS_EXE if exist "%USERPROFILE%\scoop\shims\tesseract.exe" set "TESS_EXE=%USERPROFILE%\scoop\shims\tesseract.exe"
if not defined TESS_EXE if exist "%USERPROFILE%\scoop\apps\tesseract\current\tesseract.exe" set "TESS_EXE=%USERPROFILE%\scoop\apps\tesseract\current\tesseract.exe"
if not defined TESS_EXE if exist "%ProgramData%\chocolatey\bin\tesseract.exe" set "TESS_EXE=%ProgramData%\chocolatey\bin\tesseract.exe"
if not defined TESS_EXE if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\tesseract.exe" set "TESS_EXE=%LOCALAPPDATA%\Microsoft\WinGet\Links\tesseract.exe"
if defined TESS_EXE exit /b 0
for /f "usebackq delims=" %%T in (`powershell -NoProfile -Command "$keys=@('HKCU:\SOFTWARE\Tesseract-OCR','HKLM:\SOFTWARE\Tesseract-OCR','HKLM:\SOFTWARE\WOW6432Node\Tesseract-OCR'); foreach($k in $keys){ if(Test-Path $k){ $p=Get-ItemProperty $k -ErrorAction SilentlyContinue; foreach($v in @($p.InstallDir,$p.Path,$p.'(default)')){ if($v){ $exe=Join-Path $v 'tesseract.exe'; if(Test-Path $exe){ $exe; break } } } } }"`) do if not defined TESS_EXE if exist "%%T" set "TESS_EXE=%%T"
exit /b 0

:HF_TOKEN_NOTE
echo.
echo [NOTE] No Hugging Face token set - "hf_token" in training_config.json is blank.
echo        That's fine for public models like the default Qwen.
echo        Gated or private models - e.g. Llama - need one. Make a free "Read" token at
echo        https://huggingface.co/settings/tokens and paste it between the quotes.
echo.
exit /b 0

:: ------------------------------------------------------------
:: Software detection: each FIND_ sets a variable when found.
:: ------------------------------------------------------------
:FIND_GIT
set "GIT_EXE="
for /f "delims=" %%G in ('where git.exe 2^>nul') do if not defined GIT_EXE set "GIT_EXE=%%G"
if not defined GIT_EXE if exist "%ProgramFiles%\Git\cmd\git.exe" set "GIT_EXE=%ProgramFiles%\Git\cmd\git.exe"
if not defined GIT_EXE if exist "%LOCALAPPDATA%\Programs\Git\cmd\git.exe" set "GIT_EXE=%LOCALAPPDATA%\Programs\Git\cmd\git.exe"
exit /b 0

:FIND_DOCKER
set "DOCKER_EXE="
for /f "delims=" %%G in ('where docker.exe 2^>nul') do if not defined DOCKER_EXE set "DOCKER_EXE=%%G"
if not defined DOCKER_EXE if exist "%ProgramFiles%\Docker\Docker\resources\bin\docker.exe" set "DOCKER_EXE=%ProgramFiles%\Docker\Docker\resources\bin\docker.exe"
if defined DOCKER_EXE for %%D in ("!DOCKER_EXE!") do set "PATH=%%~dpD;!PATH!"
exit /b 0

:FIND_OLLAMA
set "OLLAMA_EXE="
for /f "delims=" %%G in ('where ollama.exe 2^>nul') do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%G"
if not defined OLLAMA_EXE if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
exit /b 0

:FIND_CMAKE
set "CMAKE_EXE="
for /f "delims=" %%G in ('where cmake.exe 2^>nul') do if not defined CMAKE_EXE set "CMAKE_EXE=%%G"
if not defined CMAKE_EXE if exist "%ProgramFiles%\CMake\bin\cmake.exe" set "CMAKE_EXE=%ProgramFiles%\CMake\bin\cmake.exe"
if defined CMAKE_EXE for %%D in ("!CMAKE_EXE!") do set "PATH=%%~dpD;!PATH!"
exit /b 0

:FIND_VSBT
set "VSBT_OK="
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "!VSWHERE!" exit /b 0
for /f "usebackq delims=" %%V in (`call "!VSWHERE!" -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2^>nul`) do set "VSBT_OK=%%V"
exit /b 0

:FIND_QUANTIZE
set "QUANT_EXE="
if exist "%LLAMA_DIR%\build\bin\Release\llama-quantize.exe" set "QUANT_EXE=%LLAMA_DIR%\build\bin\Release\llama-quantize.exe"
if not defined QUANT_EXE if exist "%LLAMA_DIR%\build\bin\llama-quantize.exe" set "QUANT_EXE=%LLAMA_DIR%\build\bin\llama-quantize.exe"
exit /b 0

:: ------------------------------------------------------------
:: ENSURE_ helpers: check first, offer to install only if missing.
:: Each returns errorlevel 1 if the software is still missing.
:: ------------------------------------------------------------
:ASK_INSTALL
:: Usage: call :ASK_INSTALL "Name"  -> errorlevel 0 = yes
:: With AUTO_INSTALL=1 (GGUF build) it doesn't ask - it just says so and installs.
if "!AUTO_INSTALL!"=="1" (
    call :PREREQ_MSG
    echo   - %~1 not found, installing now...
    exit /b 0
)
set "ASK_YN="
set /p "ASK_YN=%~1 is not installed. Install it now? 1 = yes, 0 = no: "
if "!ASK_YN!"=="1" exit /b 0
exit /b 1

:WINGET_INSTALL
:: Usage: call :WINGET_INSTALL PackageId
where winget >nul 2>&1
if errorlevel 1 (
    echo [ERROR] winget is unavailable. Install "App Installer" from the Microsoft Store: https://aka.ms/getwinget
    exit /b 1
)
echo Installing %~1 with winget...
winget install -e --id %~1 --source winget --accept-source-agreements --accept-package-agreements
set "WG_RC=!errorlevel!"
echo winget install %~1 exit code !WG_RC! >> "%SOFT_LOG%"
call :REFRESH_PATH
exit /b 0

:DOWNLOAD
:: Usage: call :DOWNLOAD "url" "outfile"
set "DL_URL=%~1"
set "DL_OUT=%~2"
echo Downloading %~nx2...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $ErrorActionPreference='Stop'; Invoke-WebRequest -UseBasicParsing -Uri $env:DL_URL -OutFile $env:DL_OUT" >> "%SOFT_LOG%" 2>&1
if errorlevel 1 (
    echo [ERROR] Download failed: %~1
    del /q "%~2" 2>nul
    exit /b 1
)
exit /b 0

:ENSURE_GIT
call :FIND_GIT
if defined GIT_EXE (
    echo [OK] Git: !GIT_EXE!
    exit /b 0
)
call :ASK_INSTALL "Git"
if errorlevel 1 exit /b 1
call :WINGET_INSTALL Git.Git
call :FIND_GIT
if defined GIT_EXE exit /b 0
echo [ERROR] Git still not found. Get it from https://git-scm.com/download/win
exit /b 1

:ENSURE_DOCKER
call :FIND_DOCKER
if defined DOCKER_EXE (
    echo [OK] Docker: !DOCKER_EXE!
    exit /b 0
)
call :ASK_INSTALL "Docker Desktop"
if errorlevel 1 exit /b 1
if not exist "%DOCKER_SOFT_DIR%" mkdir "%DOCKER_SOFT_DIR%"
set "DOCKER_SETUP=%DOCKER_SOFT_DIR%\DockerDesktopInstaller.exe"
if not exist "!DOCKER_SETUP!" (
    call :DOWNLOAD "%DOCKER_URL%" "!DOCKER_SETUP!"
    if errorlevel 1 exit /b 1
)
echo Running the Docker Desktop installer. Follow its prompts and accept its license there.
echo Docker uses WSL 2; Windows may ask you to restart afterwards.
start "" /wait "!DOCKER_SETUP!" install
call :REFRESH_PATH
call :FIND_DOCKER
if defined DOCKER_EXE exit /b 0
echo [INFO] Docker isn't available yet. If the installer asked for a restart, restart and run this again.
exit /b 1

:ENSURE_OLLAMA
call :FIND_OLLAMA
if defined OLLAMA_EXE (
    echo [OK] Ollama: !OLLAMA_EXE!
    exit /b 0
)
call :ASK_INSTALL "Ollama"
if errorlevel 1 exit /b 1
if not exist "%OLLAMA_SOFT_DIR%" mkdir "%OLLAMA_SOFT_DIR%"
set "OLLAMA_SETUP=%OLLAMA_SOFT_DIR%\OllamaSetup.exe"
if not exist "!OLLAMA_SETUP!" (
    call :DOWNLOAD "%OLLAMA_URL%" "!OLLAMA_SETUP!"
    if errorlevel 1 exit /b 1
)
echo Running the Ollama installer...
start "" /wait "!OLLAMA_SETUP!"
call :REFRESH_PATH
call :FIND_OLLAMA
if defined OLLAMA_EXE exit /b 0
echo [ERROR] Ollama still not found. Get it from https://ollama.com/download/windows
exit /b 1

:ENSURE_CMAKE
call :FIND_CMAKE
if defined CMAKE_EXE (
    echo [OK] CMake: !CMAKE_EXE!
    exit /b 0
)
call :ASK_INSTALL "CMake"
if errorlevel 1 exit /b 1
call :WINGET_INSTALL Kitware.CMake
call :FIND_CMAKE
if defined CMAKE_EXE exit /b 0
echo [ERROR] CMake still not found. Get it from https://cmake.org/download/
exit /b 1

:ENSURE_VSBT
call :FIND_VSBT
if defined VSBT_OK (
    echo [OK] Visual Studio Build Tools C++: !VSBT_OK!
    exit /b 0
)
call :ASK_INSTALL "Visual Studio Build Tools - C++"
if errorlevel 1 exit /b 1
if not exist "%VSBT_SOFT_DIR%" mkdir "%VSBT_SOFT_DIR%"
set "VSBT_SETUP=%VSBT_SOFT_DIR%\vs_BuildTools.exe"
if not exist "!VSBT_SETUP!" (
    call :DOWNLOAD "%VSBT_URL%" "!VSBT_SETUP!"
    if errorlevel 1 exit /b 1
)
echo Installing the C++ build tools. This is a big download and can take a while...
start "" /wait "!VSBT_SETUP!" --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended --passive --wait --norestart
call :FIND_VSBT
if defined VSBT_OK exit /b 0
echo [ERROR] C++ build tools not found. Get them from https://visualstudio.microsoft.com/visual-cpp-build-tools/
exit /b 1

:BUILD_SOFTWARE
:: Git, llama.cpp, CMake, VS Build Tools and llama-quantize - what option 6 needs.
:: Installs without asking. If something fails, the rest of setup still counts.
echo.
echo Extra: software for building your AI - option 6 uses it
set "AUTO_INSTALL=1"
set "PREREQ_MSG_SHOWN="
call :ENSURE_GIT
call :ENSURE_LLAMA
call :ENSURE_CMAKE
call :ENSURE_VSBT
call :FIND_QUANTIZE
if defined QUANT_EXE (
    echo [OK] llama-quantize: !QUANT_EXE!
) else (
    call :PREREQ_MSG
    echo   - llama-quantize not built yet, building it now - it shrinks the GGUF...
    call :BUILD_LLAMA
)
set "AUTO_INSTALL="
exit /b 0

:PREREQ_MSG
if defined PREREQ_MSG_SHOWN exit /b 0
set "PREREQ_MSG_SHOWN=1"
echo.
echo Prerequisites for building not found, installing now...
exit /b 0

:ENSURE_LLAMA
set "LLAMA_OK="
call :FIND_GIT
if exist "%LLAMA_DIR%\convert_hf_to_gguf.py" (
    set "LLAMA_OK=1"
    if defined GIT_EXE call :REPAIR_LLAMA
    echo [OK] llama.cpp: %LLAMA_DIR%
    exit /b 0
)
if not defined GIT_EXE (
    echo [ERROR] llama.cpp needs Git to download.
    exit /b 1
)
call :ASK_INSTALL "llama.cpp"
if errorlevel 1 exit /b 1
if not exist "%LLAMA_PARENT%" mkdir "%LLAMA_PARENT%"
"!GIT_EXE!" clone -c core.longpaths=true --depth 1 https://github.com/ggml-org/llama.cpp.git "%LLAMA_DIR%"
call :REPAIR_LLAMA
if not exist "%LLAMA_DIR%\convert_hf_to_gguf.py" (
    echo [ERROR] Could not download llama.cpp.
    exit /b 1
)
set "LLAMA_OK=1"
exit /b 0

:: Some llama.cpp files have very long paths. If an earlier download hit Windows'
:: path limit, finish it now. Long paths are turned on for this folder only.
:REPAIR_LLAMA
if not exist "%LLAMA_DIR%\.git" exit /b 0
"!GIT_EXE!" -C "%LLAMA_DIR%" config core.longpaths true
"!GIT_EXE!" -C "%LLAMA_DIR%" diff --quiet HEAD -- >nul 2>&1
if errorlevel 1 (
    echo Finishing the llama.cpp download...
    "!GIT_EXE!" -C "%LLAMA_DIR%" restore --source=HEAD --staged --worktree :/
)
exit /b 0

:BUILD_LLAMA
:: CPU build of llama-quantize only, as in the Wiki Docs.
call :FIND_CMAKE
if not defined CMAKE_EXE exit /b 1
echo Building llama-quantize with CMake. This can take several minutes...
pushd "%LLAMA_DIR%"
"!CMAKE_EXE!" -B build -DCMAKE_BUILD_TYPE=Release >> "%SOFT_LOG%" 2>&1
if not errorlevel 1 "!CMAKE_EXE!" --build build --config Release -j 8 --target llama-quantize >> "%SOFT_LOG%" 2>&1
popd
call :FIND_QUANTIZE
if defined QUANT_EXE (
    echo [OK] llama-quantize built.
    exit /b 0
)
echo [ERROR] llama-quantize did not build. Check the log: "%SOFT_LOG%"
exit /b 1

:START_DOCKER
call :FIND_DOCKER
if not defined DOCKER_EXE (
    echo [ERROR] Docker isn't installed.
    exit /b 1
)
docker info >nul 2>&1
if not errorlevel 1 (
    echo [OK] Docker is running.
    exit /b 0
)
set "DD_EXE=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if exist "!DD_EXE!" (
    echo Starting Docker Desktop...
    start "" "!DD_EXE!"
) else (
    echo Please start Docker Desktop yourself.
)
echo Waiting for Docker to be ready - up to 3 minutes...
for /l %%I in (1,1,60) do (
    docker info >nul 2>&1
    if not errorlevel 1 (
        echo [OK] Docker is running.
        exit /b 0
    )
    timeout /t 3 /nobreak >nul
)
echo [ERROR] Docker didn't start in time. Open Docker Desktop, wait for it to say it's running, then try again.
exit /b 1

:START_OLLAMA
call :FIND_OLLAMA
if not defined OLLAMA_EXE exit /b 1
"!OLLAMA_EXE!" list >nul 2>&1
if not errorlevel 1 (
    echo [OK] Ollama is running.
    if not "!CHAT_MODE!"=="0" echo If Odysseus can't see your models: quit Ollama from the tray, then run this option again.
    exit /b 0
)
echo Odysseus runs inside Docker, so Ollama has to accept connections from Docker.
echo That makes Ollama listen on your network too; Windows Firewall may ask about it.
set "OL_NET="
set /p "OL_NET=Allow Docker to reach Ollama? 1 = yes, recommended; 0 = this PC only: "
if "!OL_NET!"=="1" set "OLLAMA_HOST=0.0.0.0:11434"
start "Ollama Server" /min "!OLLAMA_EXE!" serve
set "OLLAMA_HOST="
for /l %%I in (1,1,20) do (
    "!OLLAMA_EXE!" list >nul 2>&1
    if not errorlevel 1 (
        echo [OK] Ollama is running.
        exit /b 0
    )
    timeout /t 2 /nobreak >nul
)
echo [ERROR] Ollama didn't start. Open the Ollama app and try again.
exit /b 1

:: ------------------------------------------------------------
:: Odysseus first-time install: download the code + ready-made image, then start it.
:: Sets FIRST_PW if setup printed the admin password.
:: ------------------------------------------------------------
:INSTALL_ODYSSEUS
echo.
echo Odysseus - the chat UI - isn't downloaded yet. Setting it up now...
if not exist "%ODY_PARENT%" mkdir "%ODY_PARENT%"
"!GIT_EXE!" clone -c core.longpaths=true https://github.com/odysseus-dev/odysseus.git "%ODY_DIR%"
if not exist "%ODY_DIR%\docker-compose.yml" (
    echo [ERROR] Could not download Odysseus.
    exit /b 1
)
call :ODY_ENV

echo.
echo Downloading the ready-made Odysseus image - much faster than building it...
pushd "%ODY_DIR%"
docker compose pull
if errorlevel 1 echo [INFO] Could not download the image. Docker will build it on this PC instead - that can take 10+ minutes.
echo.
echo Starting Odysseus for the first time - it creates the database and the admin user itself...
docker compose up -d
set "RC=!errorlevel!"
popd
if not "!RC!"=="0" (
    echo [ERROR] Odysseus did not start. Check Docker Desktop for details.
    exit /b 1
)
call :WAIT_ODY_PW
echo [OK] Odysseus installed.
exit /b 0

:WAIT_ODY_PW
:: Odysseus prints the first admin password in its log once it's up. Wait up to about a minute.
echo Waiting for Odysseus to finish starting...
set "ODY_PW="
for /l %%W in (1,1,10) do if not defined ODY_PW (
    call :FIND_ODY_PASSWORD
    if not defined ODY_PW ping -n 6 127.0.0.1 >nul
)
set "FIRST_PW=!ODY_PW!"
set "ODY_PW="
exit /b 0

:FIND_ODY
:: Finds Odysseus wherever it was installed, so a second copy never gets made:
::  1. any copy Docker knows about, running or stopped - a running one first,
::     then copies outside 2._Software
::  2. else the last copy found - works even before Docker is started
::  3. else 2._Software\1._Odysseus\odysseus
set "ODY_FOUND="
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "if (Get-Command docker -ErrorAction SilentlyContinue) { docker ps -a --filter label=com.docker.compose.service=odysseus --format '{{.State}}|{{.Labels}}' 2>$null | ForEach-Object { $s, $l = $_ -split '\|', 2; if ($l -match 'com\.docker\.compose\.project\.working_dir=([^,]+)') { [pscustomobject]@{ Dir = $Matches[1]; NotRunning = [int]($s -ne 'running'); IsDefault = [int]($Matches[1] -ieq $env:ODY_DEFAULT) } } } | Where-Object { Test-Path -LiteralPath (Join-Path $_.Dir 'docker-compose.yml') } | Sort-Object NotRunning, IsDefault | Select-Object -First 1 -ExpandProperty Dir }"`) do set "ODY_FOUND=%%D"
if not defined ODY_FOUND if exist "%ODY_SAVED%" set /p "ODY_FOUND=" < "%ODY_SAVED%"
if defined ODY_FOUND if exist "!ODY_FOUND!\docker-compose.yml" set "ODY_DIR=!ODY_FOUND!"
if exist "!ODY_DIR!\docker-compose.yml" (
    if not exist "%ODY_PARENT%" mkdir "%ODY_PARENT%"
    > "%ODY_SAVED%" echo !ODY_DIR!
)
exit /b 0

:SHOW_FIRST_PW
set "ODY_PW=!FIRST_PW!"
if not defined ODY_PW call :FIND_ODY_PASSWORD
call :TRIM_PW
call :PASSWORD_MENU
exit /b 0

:: Make sure Odysseus has a .env that points at Ollama on this PC.
:ODY_ENV
pushd "%ODY_DIR%"
if not exist ".env" (
    if exist ".env.example" copy /y ".env.example" ".env" >nul
)
if exist ".env" (
    findstr /b /c:"OLLAMA_BASE_URL=" ".env" >nul 2>&1
    if errorlevel 1 (
        echo.>> ".env"
        echo OLLAMA_BASE_URL=http://host.docker.internal:11434/v1>> ".env"
        echo [OK] Pointed Odysseus at Ollama on this PC in .env
    )
)
popd
exit /b 0

:: ------------------------------------------------------------
:: Odysseus admin password
:: ------------------------------------------------------------
:FIND_ODY_PASSWORD
:: Odysseus prints "Temporary password: ..." once, when it creates the admin user.
if not exist "%ODY_DIR%\docker-compose.yml" exit /b 0
pushd "%ODY_DIR%"
for /f "tokens=1,* delims=:" %%A in ('docker compose logs --no-color odysseus 2^>nul ^| findstr /i /c:"Temporary password"') do set "ODY_PW=%%B"
popd
exit /b 0

:TRIM_PW
if not defined ODY_PW exit /b 0
for /f "tokens=* delims= " %%P in ("!ODY_PW!") do set "ODY_PW=%%P"
exit /b 0

:PASSWORD_MENU
echo.
if not defined ODY_PW (
    echo [INFO] No admin password found.
    echo Odysseus only prints it once, when it first creates the admin user.
    echo If you already changed it or chose your own, use that one.
    echo If you lost it, see "Going Back Into Odysseus" in 0._Docs_n_Output\6._Wiki_Docs.
    exit /b 0
)
echo ============================================================
echo   Odysseus admin login
echo   username: admin
echo   password: !ODY_PW!
echo ============================================================
echo Change it after your first login at %ODY_URL%
echo.
set "PW_EXPORT="
set /p "PW_EXPORT=Export it to 0._Docs_n_Output\5._Logs\Odysseus\odysseus_password.txt? 1 = yes, 0 = no: "
if "!PW_EXPORT!"=="1" call :EXPORT_PASSWORD
set "ODY_PW="
exit /b 0

:EXPORT_PASSWORD
set "PW_DIR=%LOG_DIR%\Odysseus"
if not exist "%PW_DIR%" mkdir "%PW_DIR%"
set "PW_FILE=%PW_DIR%\odysseus_password.txt"
(
echo NOTE: This file will destroy itself after being opened.
echo       Write the password down somewhere safe before you close it.
echo.
echo username: admin
echo password: !ODY_PW!
echo.
echo Log in at %ODY_URL% and change this password after your first login.
) > "!PW_FILE!"

:: Background watcher: deletes the file once a program that opened it - e.g. Notepad - closes.
:: If it's never opened, it deletes the file after 24 hours. A restart stops the watcher.
start "" /min powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command "$f=$env:PW_FILE; $n=Split-Path $f -Leaf; $end=(Get-Date).AddHours(24); while((Test-Path -LiteralPath $f) -and ((Get-Date) -lt $end)){ $p=@(Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and ($_.CommandLine -like ('*'+$n+'*')) }); if($p.Count -gt 0){ foreach($x in $p){ Wait-Process -Id $x.ProcessId -ErrorAction SilentlyContinue }; break }; Start-Sleep -Seconds 2 }; Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue"

echo [OK] Saved to "!PW_FILE!"
echo NOTE: This file will destroy itself after being opened - it's deleted when you close it.
set "PW_OPEN="
set /p "PW_OPEN=Open it now? 1 = yes, 0 = no: "
if "!PW_OPEN!"=="1" start "" notepad.exe "!PW_FILE!"
exit /b 0
