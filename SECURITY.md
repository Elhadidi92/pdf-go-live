# Trust and privacy

PDF Go Live is a set of local Python scripts and one HTML template. This is exactly what it does with your documents.

**It runs on your machine.** extract.py and build.py read the PDF and write files to a folder you choose. They make no network calls.

**The output is a self-contained file.** No server, no account, no tracking, no analytics. The offline file makes no outside requests at all; check.py confirms this on every build ("outside requests": [] in its report). The live Claude artifact version loads two web fonts from Google Fonts.

**Claude reads the document while building it.** The data terms of the Claude environment you run the skill in apply. Follow your organisation's rules before you use it on confidential material.

**Live answers are optional.** In an offline file a reader can paste their own Claude API key. The key stays in the page's memory, is sent only to api.anthropic.com, and is gone when the page closes. Set "liveKey": false in the model to remove the option.

**You can check it yourself.** The whole kit is about 2,500 lines of plain Python and HTML in skill/pdf-go-live/kit.

## Reporting a problem

Open an issue, or for anything sensitive use GitHub's private vulnerability reporting on this repository.
