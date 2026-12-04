# AI-Builder-4-Windows
I've made this as simple as running a bat file and typing 1 over and over again for the most part, as best as I could. Probably so simple enough that a caveman can do it. Requires Windows 10+; the run script sets up Python for you.

Builds an AI locally for you from the ground-up as well as run it as a chat agent, all from a bat file, where you can easily just press "1" to speed through the entire thing. Yes, I'm going to emphasize that as much as I can.

This also now will setup just about everything you need and is listed on the wiki and guides for your first GGUF project, including running/launching Your AI (and/or Docker & Odysseus, all at once).

You don't *have* to use Odysseus, but it will be much more familiar to you if you do compared to a terminal if you are used to things like ChatGPT (or any other AI with a UI). You may find it to be easier to work with.

(I also included finding the admin password real quick in case you needed it because I lose mine sometimes post-setup)

## This is an accompanied repository to my main [guide-set](https://github.com/mewsieworld/AI-Corpus-Builder-4-Windows/wiki) on how to build, train, and run AI on Windows.

# Before You Start: Python

Everything in `1._Scripts` is Python. You don't have to install Python yourself: option `0` in the run script finds it or installs it for you (no admin needed), then builds a private environment at

`%LOCALAPPDATA%\AI-Corpus-Template-Helper\venv`

and installs `requirements.txt` into it. All the scripts run from that environment, so they won't mess with any other Python you have.

# Your Responsibility

All you really need to do is fix up the pre-existing `0._Docs_n_Output/0._Your_Documents` folder's contents to your liking, and configure the training AI in `0._Docs_n_Output/3._Fine-tuning-n-Training/training_config.json` (parameters and a detailed description available on [the GitHub wiki](https://github.com/mewsieworld/AI-Corpus-Builder-4-Windows/wiki)). That, and "doing your taxes" with your `0._Docs_n_Output/1._Sources-n-manifest` is about the most maintenance you should need for your first training project.

**Please make sure to treat your Manifest like an important catalogue of data for both you and your auditor's sake and be precise, specific, and try to keep your tags simple enough that a layman can understand what the data is relevant to**

# Folder Layout

```
0._Docs_n_Output            <- your stuff in, your AI out
   0._Your_Documents
   1._Sources-n-manifest     (sources_manifest.csv)
   2._Corpus                 (corpus + embeddings)
   3._Fine-tuning-n-Training (training_config.json, training data, trained model)
   4._GGUF
   5._Logs
   6._Wiki_Docs
1._Scripts                  <- Python only
   1._Sources-n-manifest
   2._Corpus_builder
   3._Embedding_generator
   4._Fine-Tuning-n-Training
   5._Reset_Generated_Data
   6._Build_GGUF_Odysseus
2._Software                 <- downloaded by the run script if you don't have it
   0._Docker
   1._Odysseus
   2._Llama.cpp
   3._Ollama
   4._Git
   5._CMake
   6._VS_Build_Tools
run.bat      <- the run script
changelog.md
requirements.txt
```

# How to Use
In order to train your AI, you need a corpus. This need to be an incredibly organized series of folders.

I have made a script for you for your existing folders and an example workspace folder project. What's left for YOU is the bureaucratic part of it. Yeah, sorry, we're doing a little bit of paperwork, but I promise, it's worth it. Option `1` in the run script creates a file named "`sources_manifest.csv`" in `0._Docs_n_Output/1._Sources-n-manifest`. It's your job to fill this out with your data. Treat it like you're doing your taxes and try to do it right, will you?

The main draw from the corpus script is that it "ingests" certain types of data. Assuming you run `0` in the run script, you can get the following support:

| File/Src    | Extraction method                     | Addtnl Notes                                                                |
| ----------- | ------------------------------------- | --------------------------------------------------------------------------- |
| .txt        | Read text directly                    | Made for it                                                                 |
| .md / .markdown | Read text directly                | Made for it. Markdown symbols are kept as-is                                |
| .html / .htm | Extract main article text            | You really want ads all over your corpus? Keep it with the extract. Menus, headers, footers and scripts get stripped |
| .docx       | Extract paragraphs + tables, then OCR + describe embedded images | Can be annoying if the file is corrupted (embedded) in any way. Pictures inside it get the same treatment as images below |
| .json       | Whole file, cleaned up and indented   | Made for it                                                                 |
| .jsonl      | Process line by line                  | Made for it. Each line is one record; a line that isn't valid JSON is kept as plain text instead of breaking the file |
| .csv        | Every row, columns separated by ` \| ` | Made for it                                                               |
| .pdf        | Digital text first; OCR for scanned/mixed pages; embedded images described | Scanned pages are rendered at 300 DPI and read with Tesseract. I included PDF Extract (OCR/etc) in the downloading dependencies function as a treat for you future people :) |
| Images: .png .jpg .jpeg .tif .tiff .bmp .webp .gif | OCR text + AI description + visual/EXIF analysis | Reads any text in the picture (OCR), writes a short description of what's in it (local AI vision model, downloads once), and notes size, colors, brightness and camera info. Multi-page .tif/.gif get every page read |
| Websites: `.url` files or `urls.txt` | Download the page, extract main article text | One link per line in `urls.txt` (also `websites.txt`, `url_list.txt`, `url-list.txt`, `websites_list.txt`; lines starting with `#` are skipped). Public HTML pages only, 20 MB max each. Make sure you're allowed to use what you grab |
| Source code: .py .ipynb .js .ts .jsx .tsx .java .c .cpp .h .cs .go .rs .rb .php .swift .kt .sh .ps1 .bat .sql .css .yaml .xml .toml and more | Read as-is, indentation kept, labelled with file name + language | Jupyter notebooks keep their text and code cells (not the outputs). Skips `node_modules`, `.git`, `__pycache__`, `venv`, `build`/`dist` folders and minified `.min.js`/`.min.css` files. Code files over 2 MB are skipped as they're almost always generated |
| Audio: .mp3 .wav .m4a .flac .ogg .opus .aac .wma .aiff | Speech-to-text with OpenAI Whisper, run on your PC | Writes a transcript with a timestamp about every 30 seconds. The model downloads once; it's set by `"whisper_model"` in `training_config.json` (see below). Slow on a CPU: roughly 20 minutes per hour of audio. Each file is only transcribed once, unless it changes |
| Video: .mp4 .mkv .mov .avi .webm .wmv .m4v .flv .mpg .3gp | Speech-to-text of the sound track | Same as audio. Only what's *said* gets in, not what's shown on screen. Videos without sound are skipped with a message |

Audio and video need no setup: the transcription model is picked for your PC automatically, or you can choose one yourself with `"whisper_model"` in `training_config.json` (see [Speech-to-text model](#speech-to-text-model-for-audio-and-video)). Don't want a file transcribed? Just leave it out of `0._Your_Documents`.

# THE RUN SCRIPT

It's genuinely as easy as just typing "1" over and over again. You could probably fit this on a wristwatch if you wanted to, or another type of device with limited buttons. It launches each individual part of the process for you step-by-step so you may pause, go back, or start over at any point. It includes an installation log now, so you can see where anything went wrong during `0. Installing Dependencies`.

**Just keep pressing 1.** Start with `1` at the menu and answer `1` to every question: it installs what's missing, runs each step, and offers the next one, all the way from building your manifest to chatting with your AI in Odysseus. `1` always means "yes / continue / the recommended choice", and `0` always takes you back to the menu.

| Option | What it does |
| --- | --- |
| 0 | Install Dependencies (Python, Tesseract OCR, Python packages, plus the tools for building your AI: Git, llama.cpp, CMake, VS Build Tools) |
| 1 | Build Manifest |
| 2 | Build Corpus |
| 3 | Generate Embeddings |
| 4 | Prepare Training Data |
| 5 | Train |
| 6 | Build GGUF from `0._Docs_n_Output` |
| 7 | Run Docker + Odysseus + Your AI (installs anything missing first) |
| 8 | Find / Show Odysseus Admin Password |
| 9 | Clear Generated Data / Reset |
| 10 | Exit |

Software gets installed in two places: option 0 sets up Python, Tesseract and the tools for building your AI (Git, llama.cpp, CMake, Visual Studio Build Tools), and option 7 sets up Docker, Ollama and Odysseus. Both check what you already have first and only install what's missing. Option 6 also installs anything it still needs on its own.

# 0. Docs n Output

Everything you put in and everything the scripts make lives here.

## 0.0. Your Documents

This is where you put your stuff! I included a sample package for testing and template purposes. Be sure to look into it to revise it and make it into your own! Remember, AI is only as good as YOU configure it to be!

## 0.1. Sources n Manifest

This is essentially an auditable sheet that describes your dataset. **This is very important**. If you would like to make this easier on yourself, your AI, and any "Auditor", please make sure to add a "tags" column and fill it out with "tags" related to the source file (e.g. "what does the content consist of" "what type of documentation is it other than in filetype e.g. guide, lecture, etc." "where did you get it from" "who is majorly involved in this particular piece of data" etc.) **You will save yourself a lot of ire if you have a citation skill and label the data as it comes by with tags related to what you use it for**.

**PLEASE REMEMBER**: This is a LOT like doing your taxes. This means that an auditor that has near no idea about your dataset and what you could be doing with it has to review it for any discrepencies. Please be as detailed as possible while using key words. **Do not just label them with one tag and try to use multiple**. It makes it easier on you, your AI, and any potential auditor that comes across your dataset. **Think of it like this**: If you were to *be* somebody someday due to what you put in the AI, *don't you want the paper trail to prove you were worthy of it to someone who has no idea what you're talking about*? Own the work you're "crafting" and show pride in the data you've collected and relied on! Citations are important, after all, for any endeavor.

## 0.2. Corpus

Output of the corpus builder (`corpus.jsonl`, `corpus_report.json`) and, in `embeddings`, the output of the embedding generator.

## 0.3. Fine-tuning n Training

`training_config.json` lives here, so you can change it without digging through the scripts. **Please remember to change the parameters from default**. The prepared `training_data` and your `trained_model` also end up here.

### You can choose a local AI
```
{
    "base_model": "D:/AI_Models/Phi-3-mini-4k-instruct"
}
```
### Or directly download and train from a HuggingFace repo like so in the training config:

```
{
    "base_model": "microsoft/Phi-3-mini-4k-instruct"
}
```

[More information on Parameters may be found on the Wiki Repository.](https://github.com/mewsieworld/AI-Corpus-Builder-4-Windows/wiki/GGUF-%E2%80%90-Parameters-and-Discussion#7-training-parameters-if-creating-a-model-from-scratch)

### Hugging Face token (optional)

```
{
    "hf_token": ""
}
```

You can change that or leave it blank. Blank is fine for public models like the default Qwen. Gated or private models (e.g. Llama) need a token: make a free "Read" token at [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) and paste it between the quotes. The run script reminds you when it's blank. It's also used when building your GGUF.

**Treat your token like a password**: don't share your `training_config.json` or commit it to GitHub with the token still in it.

### Speech-to-text model (for audio and video)

```
{
    "whisper_model": "auto"
}
```

This picks the model that turns your audio and video into text in the corpus step.

- `"auto"` (the default) picks for your PC: `whisper-small` with an NVIDIA graphics card, `whisper-base` on a CPU. A blank value, or a missing or broken config file, also falls back to `"auto"`.
- A short name chooses a model yourself: `"tiny"`, `"base"`, `"small"`, `"medium"` or `"large-v3-turbo"`.
- A full Hugging Face name such as `"distil-whisper/distil-large-v3"` works too, for any other Whisper model.

How the short names compare:

| Setting | Download | Accuracy | Speed on a CPU (per hour of audio) |
| --- | --- | --- | --- |
| `"tiny"` | ~150 MB | Rough | ~10 minutes |
| `"base"` | ~290 MB | OK | ~20 minutes |
| `"small"` | ~970 MB | Good | ~1 hour |
| `"medium"` | ~3 GB | Very good | several hours |
| `"large-v3-turbo"` | ~1.6 GB | Best for the speed, needs a GPU to be practical | very slow |

Changing the model only affects new or changed files; files that were already transcribed aren't redone.

## 0.4. GGUF

Your finished AI: the `.gguf` file(s), the `Modelfile` Ollama uses, and `build_info.json` (what it was built from).

## 0.5. Logs

Every step writes a log here, so you can see where anything went wrong. If you export your Odysseus admin password, it goes in `5._Logs/Odysseus/odysseus_password.txt`. **That file destroys itself after being opened** (it's deleted when you close it), so write the password down first.

## 0.6. Wiki Docs

In case you need an offline copy :)

# 1. Scripts

Python only. You shouldn't need to touch these unless you're tinkering.

## 1.1. Sources n Manifest

Scans `0._Your_Documents` and writes `sources_manifest.csv`. Your tags are kept when you run it again.

## 1.2. Corpus Builder

This is what extracts the content from your `0._Your_Documents` folder directly. I describe above what it will take from each filetype. I believe there are additional ways to take from websites using `urls.txt` in the `0._Your_Documents/Default_Docs` folder. **Make sure you adjust the default package materials in the folder before running the script to fully customize your AI**.

## 1.3. Embedding Generator

This is what makes your text "searchable" for the AI by "translating it into numbers that the machine can read and convert". It's really that simple.

You may want to look into an alternate transformer for this script. You can change it by RClicking the file and opening in Notepad and replacing this section in `1._Scripts/3._Embedding_generator/generate_embeddings.py` :

```
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
```

I included a generic one for your ease of use, but if you're tinkering, you may want to play with it.

## 1.4. Fine-Tuning n Training

Two scripts: `prepare_training_data.py` creates examples for your data to be trained off of (you really can just go crazy with the stuff in `0._Your_Documents/Default_Docs` if you really want to make it easy, e.g. `instructions.txt`, `questions_answers.txt`, etc.), and `train_model.py` actually sends your AI out to learn, using `0._Docs_n_Output/3._Fine-tuning-n-Training/training_config.json`.

## 1.5. Reset

This will reset generated data using a special script. This is in case you screw up your repository and need to start over training. Please be careful with it.

It will clear:
- `0._Docs_n_Output/2._Corpus`
- `0._Docs_n_Output/3._Fine-tuning-n-Training/training_data`
- `0._Docs_n_Output/3._Fine-tuning-n-Training/trained_model`
- `0._Docs_n_Output/4._GGUF`

It only clears the contents of these folders and not the folders themselves. So, *if you are trying to do something sneaky, it will not work*.

Your Documents, `sources_manifest.csv` (unless you type `DELETE MANIFEST`), `training_config.json`, logs, and model cache all stay the same. No other scripts are affected, either. It also doesn't "clear" your prerequisites for installation, so you can just try again when you clear it.

## 1.6. Build GGUF Odysseus

`build_gguf.py` turns what's in `0._Docs_n_Output` into a GGUF (it skips Wiki Docs and Logs):

1. Merges your trained adapter into the base model from `training_config.json`.
2. Converts it to an f16 GGUF with llama.cpp.
3. Quantizes it (Q4_K_M by default) if `llama-quantize.exe` is built.
4. Writes a `Modelfile` (your `instructions.txt` becomes the SYSTEM prompt) and registers the model with Ollama, so it shows up in option 7's AI picker.

# 2. Software

The run script downloads these only if you don't have them yet, following the [Wiki Docs](https://github.com/mewsieworld/AI-Corpus-Builder-4-Windows/wiki):

| Folder | What | Needed for |
| --- | --- | --- |
| 0._Docker | Docker Desktop installer | Running Odysseus |
| 1._Odysseus | The Odysseus chat UI (cloned from GitHub) | Chatting with your AI |
| 2._Llama.cpp | llama.cpp (cloned, `llama-quantize` built with CMake) | Building the GGUF |
| 3._Ollama | Ollama installer | Running your AI |
| 4._Git | Installed with winget | Downloading Odysseus and llama.cpp |
| 5._CMake | Installed with winget | Building `llama-quantize` |
| 6._VS_Build_Tools | Visual Studio Build Tools (C++) installer | Building `llama-quantize` |

## Odysseus

Option 7 does it all in one go. First it checks that Git, Docker, Ollama and Odysseus are installed, and installs whichever ones are missing. If everything's already there, it skips straight to running. Then it starts Docker and Ollama, lets you pick from the AI models Ollama has on your computer, starts Odysseus, loads your AI and opens `http://localhost:7011`.

The first time, it also downloads Odysseus, runs its setup (`python setup.py`, inside Docker), points it at Ollama on your PC, builds it with `docker compose up -d --build`, and shows you the admin password (username `admin`).

Odysseus only prints the admin password once, when it first creates the admin user, so save it (or export it) and change it after your first login.

### Troubleshooting Odysseus

[Most problems in Odysseus can be resolved on their website through their self-help UI](https://odysseusai.dev/fix-issues).

# License and Usage

This work is created by Mewsie with the assistance of AI-assisted tools in order to help others learn, make, modify, interpret, analyze, adapt, and overcome. Mewsie strongly believes person-lead AI usage is the future and that every human being has the right to an interpreter, an assistant, and a "sounding board" "friend" at times, to which, it can be inhumane to off-load such responsibilities to a human being when faced with economic hardship. AI uses the hardware and tools we have already when we run it locally without deferring that responsibility onto another human being. Let us own our work in the best way we can and help ourselves make a better and brighter future.

This is for education, interpretation, and equity purposes only. Please use AI if you are disadvantaged in some way (which we all are), but not at the risk of abusing others. Even a seemingly small action can have dire consequences that we cannot take back. Take it from me. It is my hope that we can help take back some of the environment loss and e-waste loss from forcing ourselves to constantly "reinvent the wheel" by taking the "horse and cart" and turning it into a "space ship" instead. 

May we all have a bigger, brighter future outside of the Kali Yuga in 2032.

If you're going to use AI for evil, at least do it right and run it locally, but I still ask that you do not commit crimes using the data in this repository, or I will pray for Moses to send a swarm of locusts upon each of your descendants' fields, bounties, and sanctuaries for every infringement you are not "investigated" for, only to discontinue when they donate an offering of equal value to the "damages" you caused that were not "paid" in your lifetime. This disclaimer applies to anyone that uses this data after the end of the Kali Yuga on November 25th, 2031 and does not see any sort of investigation prior to said date for their AI usage. **You have been warned.**
