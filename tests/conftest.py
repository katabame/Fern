import os

# Messages are asserted in Japanese; fix the language before fern.i18n is imported.
os.environ["FERN_LANG"] = "ja"
