@echo off
setlocal
cd /d "%~dp0"
title AI Corpus Example Helper

echo ==============================
echo    AI Corpus Example Helper
echo ==============================
echo.
echo Please use me for reverse-engineering purposes!
echo I want you to discover me!!!

:MENU
echo.
echo Start launch:
echo 0. Install Dependencies
echo 1. Build Manifest
echo 2. Build Corpus
echo 3. Generate Embeddings
echo 4. Prepare Training Data
echo 5. Train (Be careful on default settings!)
echo 6. Clear Generated Data / Reset
echo 7. Exit
echo Type which option you would like to do!
set /p "CHOICE=Enter 0, 1, 2, 3, 4, 5, 6, or 7: "

if "%CHOICE%"=="0" goto INSTALL_DEPS
if "%CHOICE%"=="1" goto MANIFEST
if "%CHOICE%"=="2" goto CORPUS
if "%CHOICE%"=="3" goto EMBEDDINGS
if "%CHOICE%"=="4" goto PRETRAIN
if "%CHOICE%"=="5" goto RUN_TRAIN_PRE
if "%CHOICE%"=="6" goto CLEAR_DATA
if "%CHOICE%"=="7" goto DONE
echo Invalid choice. Please enter a number from 0 to 7.
goto MENU

:INSTALL_DEPS
if not exist "requirements.txt" (
    echo.
    echo No requirements.txt found.
    echo The included scripts may not need external dependencies.
    pause
    goto MENU
)
python -m ensurepip --upgrade >nul 2>&1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
pause
goto MENU

:MANIFEST
echo Developing your generic manifest...
echo NOTE: You will want to audit this in the future.
echo Every time you delete or add data, review sources_manifest.csv.
cd /d "2._Sources-n-manifest"
python generate_manifest.py
if errorlevel 1 (
    echo Manifest generation failed.
    cd /d "%~dp0"
    pause
    goto MENU
)
cd /d "%~dp0"
echo Manifest generated!
echo Make sure to audit!
echo 0. Back 1. Continue 2. Menu 3. Quit
set /p "MCHOICE=Enter 0, 1, 2, or 3: "
if "%MCHOICE%"=="0" goto MENU
if "%MCHOICE%"=="1" goto CORPUS
if "%MCHOICE%"=="2" goto MENU
if "%MCHOICE%"=="3" goto DONE
goto MENU

:CORPUS
echo Developing your generic Corpus...
echo Note: PDF extraction may require OCR and Tesseract.
cd /d "1._Corpus_builder"
python corpus_builder.py
if errorlevel 1 (
    echo Corpus build failed.
    cd /d "%~dp0"
    pause
    goto MENU
)
cd /d "%~dp0"
echo Done. Check 1._Corpus_builder\output
echo 0. Back 1. Continue 2. Menu 3. Quit
set /p "CCHOICE=Enter 0, 1, 2, or 3: "
if "%CCHOICE%"=="0" goto MANIFEST
if "%CCHOICE%"=="1" goto EMBEDDINGS
if "%CCHOICE%"=="2" goto MENU
if "%CCHOICE%"=="3" goto DONE
goto MENU

:EMBEDDINGS
echo This reads your corpus to create embeddings.
echo Should be fine without configuration.
cd /d "3._Embedding_generator"
python generate_embeddings.py
if errorlevel 1 (
    echo Embedding generation failed.
    cd /d "%~dp0"
    pause
    goto MENU
)
cd /d "%~dp0"
echo Embeddings created!
echo 0. Back 1. Continue 2. Menu 3. Quit
set /p "ECHOICE=Enter 0, 1, 2, or 3: "
if "%ECHOICE%"=="0" goto CORPUS
if "%ECHOICE%"=="1" goto PRETRAIN
if "%ECHOICE%"=="2" goto MENU
if "%ECHOICE%"=="3" goto DONE
goto MENU

:PRETRAIN
echo You can change validation ratio and seed in the configuration if desired.
echo Preparing training data...
cd /d "4._Fine-tuning_prep"
python prepare_training_data.py
if errorlevel 1 (
    echo Training data preparation failed.
    cd /d "%~dp0"
    pause
    goto MENU
)
cd /d "%~dp0"
echo Training data prepared!
echo 0. Back 1. Continue 2. Menu 3. Quit
set /p "PCHOICE=Enter 0, 1, 2, or 3: "
if "%PCHOICE%"=="0" goto EMBEDDINGS
if "%PCHOICE%"=="1" goto RUN_TRAIN_PRE
if "%PCHOICE%"=="2" goto MENU
if "%PCHOICE%"=="3" goto DONE
goto MENU

:RUN_TRAIN_PRE
echo Checking training configuration defaults...
cd /d "5._Training_script"
set "FILE=training_config.json"
set "FOUND=0"
if not exist "%FILE%" (
    echo [WARNING] training_config.json not found.
    echo Please create or restore the configuration before training.
    cd /d "%~dp0"
    pause
    goto MENU
)
findstr /C:"Qwen/Qwen2.5-0.5B" "%FILE%" >nul && set "FOUND=1"
findstr /C:"\"epochs\": 1" "%FILE%" >nul && set "FOUND=1"
findstr /C:"\"batch_size\": 1" "%FILE%" >nul && set "FOUND=1"
findstr /C:"\"learning_rate\": 0.0002" "%FILE%" >nul && set "FOUND=1"

if "%FOUND%"=="1" (
    echo [WARNING] Default configuration text detected!
    echo Continue? 1 = Yes, 2 = Back to menu
    set /p "DCHOICE=Enter 1 or 2: "
    if "%DCHOICE%"=="1" goto RUN_TRAIN_TRAIN
    if "%DCHOICE%"=="2" (
        cd /d "%~dp0"
        goto MENU
    )
    cd /d "%~dp0"
    goto MENU
) else (
    echo No specified defaults detected. Test passed.
    goto RUN_TRAIN_TRAIN
)

:RUN_TRAIN_TRAIN
python train_model.py
if errorlevel 1 (
    echo Training failed. Review output above.
) else (
    echo Training complete! You are now a Black Belt at AI Karate!!!!
)
cd /d "%~dp0"
pause
goto MENU

:CLEAR_DATA
cd 7._Reset_Generated_Data
echo This clears generated outputs only; original docs and settings are protected.
echo Don't worry, we'll clean up this mess in a jiffy!
echo Cleaning...
python clear_data.py
echo Done! Back to the menu we go!
cd ..
goto MENU

:DONE
echo Thanks for playing!
endlocal
exit /b 0
