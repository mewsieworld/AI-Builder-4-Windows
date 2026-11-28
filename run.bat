@echo off
cd /d "%~dp0"
title AI Corpus Example Helper

echo ==============================
echo    AI Corpus Example Helper
echo ==============================
echo.
echo.
echo Please use me for reverse-engineering purposes!
echo I want you to discover me!!!

:MENU
echo.
echo Start launch:
echo 0. Install Dependencies
echo 1. Build Corpus
echo 2. Build Manifest
echo 3. Generate Embeddings
echo 4. Prepare Training Data
echo 5. Train (Be careful on default settings!)
echo 6. Exit
echo Type which option you would like to do!
set /p "CHOICE=Enter 0, 1, 2, 3, 4, 5, or 6: "

if "%CHOICE%"=="0" goto INSTALL_DEPS
if "%CHOICE%"=="1" goto CORPUS
if "%CHOICE%"=="2" goto MANIFEST
if "%CHOICE%"=="3" goto EMBEDDINGS
if "%CHOICE%"=="4" goto PRETRAIN
if "%CHOICE%"=="5" goto RUN_TRAIN_PRE
if "%CHOICE%"=="6" goto DONE

:INSTALL_DEPS
if not exist "requirements.txt" (
    echo.
    echo No requirements.txt found.
    echo The included scripts currently do not need external dependencies.
    pause
    goto MENU
)
%PYTHON_CMD% ensurepip --upgrade >nul 2>&1
%PYTHON_CMD% pip install --upgrade pip
%PYTHON_CMD% pip install -r requirements.txt
CALL run.bat
goto MENU

:CORPUS
echo Developing your generic Corpus...
echo Note: This does NOT affect PDF files
echo For PDF Files, you must have OCR and Pytesseract
cd 1._Corpus_builder
python corpus_builder.py
cd ..
echo Done. Check it out in 1._Corpus_builder
echo 1. Continue 2. Menu 3. Quit
set /p "CCHOICE=Enter 1, 2, or 3: "
if "%CCHOICE%"=="1" goto MANIFEST
if "%CCHOICE%"=="2" goto MENU
if "%CCHOICE%"=="3" goto DONE

:MANIFEST
echo Developing your generic manifest...
echo NOTE: You will want to audit this in the future
echo Every time you delete or add data, you need to edit your sources_manifest.csv
echo Think of it like doing your taxes. Everyone's gotta audit that eventually every year.
cd 2._Sources-n-manifest
python generate_manifest.py
cd ..
echo Manifest generated!
echo Make sure to audit!
echo 0. Back 1. Continue 2. Menu 3. Quit
set /p "MCHOICE=Enter 0, 1, 2, or 3: "
if "%MCHOICE%"=="0" goto CORPUS
if "%MCHOICE%"=="1" goto EMBEDDING
if "%MCHOICE%"=="2" goto MENU
if "%MCHOICE%"=="3" goto DONE

:EMBEDDING
echo This should read from your corpus to create embeddings for you.
echo Should be fine without configuration.
cd 3._Embedding_generator
python generate_embeddings.py
cd ..
echo Embeddings created!
echo 0. Back 1. Continue 2. Menu 3. Quit
set /p "ECHOICE=Enter 0, 1, 2, or 3: "
if "%ECHOICE%"=="0" goto MANIFEST
if "%ECHOICE%"=="1" goto PRETRAIN
if "%ECHOICE%"=="2" goto MENU
if "%ECHOICE%"=="3" goto DONE

:PRETRAIN
echo You can technically change the validation ratio and seed here
echo If you wanted to, that is.
echo Otherwise, feel free to let it run.
echo Pretraining your data...
cd 4._Fine-tuning_prep
python prepare_training_data.py
cd ..
echo Data pre-trained!
echo 0. Back 1. Continue 2. Menu 3. Quit
set /p "PCHOICE=Enter 0, 1, 2, or 3: "
if "%PCHOICE%"=="0" goto EMBEDDINGS
if "%PCHOICE%"=="1" goto RUN_TRAIN_PRE
if "%PCHOICE%"=="2" goto MENU
if "%PCHOICE%"=="3" goto DONE

:RUN_TRAIN_PRE
echo This will check if you have any of the default config or not.
echo If you do, that may be a problem with your machine. Check the default config and the documentation on parameters to see if it works for your hardware.
cd 5._Training_script
set "FILE=training_config.json"
set "FOUND=0"

findstr /C:"Qwen/Qwen2.5-0.5B" "%FILE%" >nul && set "FOUND=1"
findstr /C:"\"epochs\": 1" "%FILE%" >nul && set "FOUND=1"
findstr /C:"\"batch_size\": 1" "%FILE%" >nul && set "FOUND=1"
findstr /C:"\"learning_rate\": 0.0002" "%FILE%" >nul && set "FOUND=1"

if "%FOUND%"=="1" (
    echo [WARNING] Default configuration text detected!
    echo Continue? 1 = Yes, 2 = Back to menu
    set /p "DCHOICE=Enter 1 or 2: "
    if "%DCHOICE%"=="1" goto RUN_TRAIN_TRAIN
    if "%DCHOICE%"=="2" goto MENU
) else (
    echo No specified defaults detected. Test passed.
    goto RUN_TRAIN_TRAIN
)

:RUN_TRAIN_TRAIN
echo Running your train!!!!! Choo choo!!!!
python train_model.py
echo Training complete! You are now a Black Belt at AI Karate!!!!
cd ..
goto MENU

:DONE
echo Thanks for playing!
endlocal
exit /b 0