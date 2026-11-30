# AI-Corpus-Builder-4-Windows
I've made this as simple as running a bat file and typing 1 over and over again for the most part, as best as I could. Probably so simple enough that a caveman can do it. Requires Python.

## This is an accompanied repository to my main [guide-set](https://github.com/mewsieworld/AI-Corpus-Builder-4-Windows/wiki) on how to build, train, and run AI on Windows.

# Your Responsibility

All you really need to do is fix up the pre-existing `6._Documents` folder's contents to your liking, configure the training AI in `5._Training_script` (parameters and a detailed description available on [the GitHub wiki](https://github.com/mewsieworld/AI-Corpus-Builder-4-Windows/wiki)). That, and "doing your taxes" with your `2._Sources-n-manifest` is about the most maintenance you should need for your first training project.

# How to Use
In order to train your AI, you need a corpus. This need to be an incredibly organized series of folders.

I have made a script for you for your existing folders and an example workspace folder project. What's left for YOU is the bureaucratic part of it. Yeah, sorry, we're doing a little bit of paperwork, but I promise, it's worth it. In "Sources", there is a file named "`source_manifest.csv`". It's your job to fill this out with your data. Treat it like you're doing your taxes and try to do it right, will you?

The main draw from the corpus script is that it "ingests" certain types of data. Assuming you do `pip install requirements.txt` (or run `0` in `run.bat`) in this, you can get the following support:

| File/Src    | Extraction method                     | Addtnl Notes                                                                |
| ----------- | ------------------------------------- | --------------------------------------------------------------------------- |
| .txt        | Read text directly                    | Made for it                                                                 |
| .md         | Read and/or normalize markdown        | Made for it                                                                 |
| .html       | Extract main article text             | You really want ads all over your corpus? Keep it with the extract.         |
| .docx       | Extract paragraphs/tables             | Can be annoying if the file is corrupted (embedded) in any way              |
| .json       | Parse appropriate fields              | Made for it                                                                 |
| .jsonl      | Process line by line                  | Made for it                                                                 |
| .csv        | Extract relevant columns              | Made for it                                                                 |
| Src Code    | Preserve code structure; parse/filter | A little harder to keep preserved; expect "ouroborosing"                    |
| Audio/video | Transcription where authorized        | Make sure you have the right to transcribe the audio; can be a little wonky |
| You can optionally get PDF support if you install OCR and `pytesseract`, but I am omitting that for this tutorial for now. | You get semi-PDF Support | As a treat |

# THE RUN SCRIPT

It's genuinely as easy as just typing "1" over and over again. You could probably fit this on a wristwatch if you wanted to, or another type of device with limited buttons. It launches each individual part of the process for you step-by-step so you may pause, go back, or start over at any point.

# 1. Sources n Manifest

This is essentially an auditable sheet that describes your dataset. **This is very important**. If you would like to make this easier on yourself, your AI, and any "Auditor", please make sure to add a "tags" column and fill it out with "tags" related to the source file (e.g. "what does the content consist of" "what type of documentation is it other than in filetype e.g. guide, lecture, etc." "where did you get it from" "who is majorly involved in this particular piece of data" etc.) **You will save yourself a lot of ire if you have a citation skill and label the data as it comes by with tags related to what you use it for**.

**PLEASE REMEMBER**: This is a LOT like doing your taxes. This means that an auditor that has near no idea about your dataset and what you could be doing with it has to review it for any discrepencies. Please be as detailed as possible while using key words. **Do not just label them with one tag and try to use multiple**. It makes it easier on you, your AI, and any potential auditor that comes across your dataset. **Think of it like this**: If you were to *be* somebody someday due to what you put in the AI, *don't you want the paper trail to prove you were worthy of it to someone who has no idea what you're talking about*?

# 2. The Builder

This is what extracts the content from your `6._Documents` folder directly. I describe above what it will take from each filetype. I believe there are additional ways to take from websites using `urls.txt` in the `6._Documents/Default_Docs` folder. **Make sure you adjust the default package materials in the folder before running the script to fully customize your AI**.

# 3. Embedding Generator

This is what makes your text "searchable" for the AI by "translating it into numbers that the machine can read and convert". It's really that simple.

# 4. Fine-Tuning Prep

This is where you create examples for your data to be trained off of. You really can just go crazy with the stuff in `6._Documents` with the `Default_Docs` folder if you really want to make it easy (e.g. `instructions.txt`, `questions_answers.txt`, etc.)

# 5. Training Script

This is what actually sends your AI out to learn from the script. This is determined by the `training_config.json`. **Please remember to change the parameters from default**.

## You can choose a local AI
```
{
    "base_model": "D:/AI_Models/Phi-3-mini-4k-instruct"
}
```
## Or directly download and train from a HuggingFace repo like so in the training config:

```
{
    "base_model": "microsoft/Phi-3-mini-4k-instruct"
}
```

[More information on Parameters may be found on the Wiki Repository.](https://github.com/mewsieworld/AI-Corpus-Builder-4-Windows/wiki/GGUF-%E2%80%90-Parameters-and-Discussion#7-training-parameters-if-creating-a-model-from-scratch)

# 6. Documents

This is where you put your stuff! I included a sample package for testing and template purposes. Be sure to look into it to revise it and make it into your own! Remember, AI is only as good as YOU configure it to be!

# 7. Reset

This will reset generated data using a special script. This is in case you screw up your repository and need to start over training. Please be careful with it.

It will clear:
- `2._Corpus_Builder/output`
- `3._Embedding_generator/output`
- `4._Fine-tuning_prep/output`
- `5._Training_script/output`

It only clears the contents of these folders and not the folders themselves. So, *if you are trying to do something sneaky, it will not work*.

Your Documents, `sources_manifest.csv`, `training_config.json`, and model cache all stay the same. No other scripts are affected, either. It also doesn't "clear" your prerequisites for installation, so you can just try again when you clear it.

# 8. Wiki Docs

In case you need an offline copy :)

# License and Usage

This work is created by Mewsie with the assistance of AI-assisted tools in order to help others learn, make, modify, interpret, analyze, adapt, and overcome. Mewsie strongly believes person-lead AI usage is the future and that every human being has the right to an interpreter, an assistant, and a "sounding board" "friend" at times, to which, it can be inhumane to off-load such responsibilities to a human being when faced with economic hardship. AI uses the hardware and tools we have already when we run it locally without deferring that responsibility onto another human being. Let us own our work in the best way we can and help ourselves make a better and brighter future.

This is for education, interpretation, and equity purposes only. Please use AI if you are disadvantaged in some way (which we all are), but not at the risk of abusing others. Even a seemingly small action can have dire consequences that we cannot take back. Take it from me. It is my hope that we can help take back some of the environment loss and e-waste loss from forcing ourselves to constantly "reinvent the wheel" by taking the "horse and cart" and turning it into a "space ship" instead. 

May we all have a bigger, brighter future outside of the Kali Yuga in 2032.

If you're going to use AI for evil, at least do it right and run it locally, but I still ask that you do not commit crimes using the data in this repository, or I will pray for Moses to send a swarm of locusts upon each of your descendants' fields, bounties, and sanctuaries for every infringement you are not "investigated" for, only to discontinue when they donate an offering of equal value to the "damages" you caused that were not "paid" in your lifetime. This disclaimer applies to anyone that uses this data after the end of the Kali Yuga on November 25th, 2031 and does not see any sort of investigation prior to said date for their AI usage. **You have been warned.**
