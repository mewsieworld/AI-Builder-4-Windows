# AI-Corpus-Builder-4-Windows
I've made this as simple as running a bat file and typing 1 over and over again for the most part, as best as I could. Probably so simple enough that a caveman can do it. Requires Python.

## This is an accompanied repository to my main guide-set on how to build, train, and run AI on Windows.

# Your Responsibility

All you really need to do is fix up the pre-existing `6._Documents` folder's contents to your liking, configure the training AI in `5._Training_script` (parameters and a detailed description available on my [guides site](https://mewsie.world/guides) -- free sign up, no email or payment needed). That, and "doing your taxes" with your `2._Sources-n-manifest` is about the most maintenance you should need for your first training project.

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

# License and Usage

This work is created by Mewsie with the assistance of AI-assisted tools in order to help others learn, make, modify, interpret, analyze, adapt, and overcome. Mewsie strongly believes person-lead AI usage is the future and that every human being has the right to an interpreter, an assistant, and a "sounding board" "friend" at times, to which, it can be inhumane to off-load such responsibilities to a human being when faced with economic hardship. AI uses the hardware and tools we have already when we run it locally without deferring that responsibility onto another human being. Let us own our work in the best way we can and help ourselves make a better and brighter future.

This is for education, interpretation, and equity purposes only. Please use AI if you are disadvantaged in some way (which we all are), but not at the risk of abusing others. Even a seemingly small action can have dire consequences that we cannot take back. Take it from me. It is my hope that we can help take back some of the environment loss and e-waste loss from forcing ourselves to constantly "reinvent the wheel" by taking the "horse and cart" and turning it into a "space ship" instead. 

May we all have a bigger, brighter future outside of the Kali Yuga in 2032.

If you're going to use AI for evil, at least do it right and run it locally, but I still ask that you do not commit crimes using the data in this repository, or I will pray for Moses to send a swarm of locusts upon each of your descendants' fields, bounties, and sanctuaries for every infringement you are not "investigated" for, only to discontinue when they donate an offering of equal value to the "damages" you caused that were not "paid" in your lifetime. This disclaimer applies to anyone that uses this data after the end of the Kali Yuga on November 25th, 2031 and does not see any sort of investigation prior to said date for their AI usage. **You have been warned.**
