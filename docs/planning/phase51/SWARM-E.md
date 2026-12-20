# SWARM-E — features/documents/automation/media

Branch `swarm-e-features` from `7e9753a6`, worktree
`~/workspace/sangam-swarm-e`. No push/ZIP, counts 729/4/0
unchanged. Owner retest pending — nothing claimed
fixed/perfect for Abhishek until he rebuilds and retests.

Customer journeys probed first (documents/sheet/Analyze,
automation triggers, image edits, document export/upload).
Held: sheet formula family, export round-trips
(docx/xlsx/pptx/pdf/html/md/txt/csv), image local ops,
dictation cleanup, Hindi money/dates in Python.

## Defects fixed

1. **Visible sheet never learned Indian cells** (the big
   one): the Python engine counts ₹500 / 1,00,000 /
   500 रुपये / 1 lakh / 18% / (500) / 15/08/2026, but the
   JS grid the customer sees SUMmed ₹ money to a silent 0
   and #VALUE!'d "=A1+1" and YEAR over Indian dates.
   `spreadsheet_core.js` now mirrors `_indian_number` /
   `_indian_date` digit forms (currency, grouping, %,
   lakh/crore/hazaar, /-, Dr/Cr, k-with-currency, accounting
   parens, Devanagari digits, fraction words, paise,
   percent words; day-first + month-name dates) in
   aggNumber/toNumber/asDate/YEAR/DATEVALUE/VALUE/criteria
   and date arithmetic. Python `_binary_values` accepts
   Indian date text in +/− ("=A2-A1" = days between,
   "=A1+7"), impossible dates still refuse. Honest
   remainder: word amounts ("paanch lakh") stay
   Python-only.
2. **Analyze missing markers**: one NA/N/A/#N/A/null/-
   cell typed a whole numeric CSV column text (no
   statistics). Markers read as missing only when every
   other value is numeric; text columns containing "NA"
   untouched; assumption stated. Percent columns stay
   text by the recorded design.
3. **HTML upload**: an uploaded .html page reached chat as
   raw markup with script/style text. It now reads as the
   page reads (title/headings/paragraphs/list/table lines,
   script/style/head dropped, entities unescaped). XML
   stays raw data.
4. **Automation plain triggers** refused at base, now
   schedule: "every day/week/hour" (exact synonyms of
   daily/weekly/hourly), "every minute", "weekly on Friday
   at 6pm", time-first "9am every day" / "at 9am daily",
   "nightly at 11pm", "every afternoon at 3", multi-weekday
   "every Monday and Friday at 9" / "every Mon, Wed, Fri
   at 9am", "first day of every month at 9" / "on 1st of
   every month at 9" / "monthly on the 15th at 9",
   Hindi-script "प्रत्येक दिन सुबह 9 बजे", "har din…",
   time-first "subah 7 baje roz", "har hafte somvaar ko
   9 baje". No-time forms ("every sunday") still refuse —
   no invented time.
5. **Image edit plain words** sent to a provider at base,
   now local: "rotate left/right", "turn it upside down",
   "photo ko ulta karo" / "फोटो उल्टा करो", "flip/mirror
   it", "black & white" / "kala safed karo", "make it
   square", "blur/sharpen it", "increase brightness by
   20%" / "decrease contrast", "brightness badhao" /
   "photo bright karo" / "चमक बढ़ाओ", "more colourful",
   "passport size photo", "warm it up" / "cool it down".
   Ambiguous "make it smaller/compress/remove background"
   deliberately unchanged. `adjust_local` float percent
   (20.0/12.5) crashed on the %d label; fixed.

## Tests

`tests/test_swarm_e_features.py` (7 tests, JS parity via
node). Isolated runner: swarm-e + document + p10_sheet +
data_analysis = 170 passed. Media regression direct:
p8_media1 + batch11 = 29 passed. Automation/feature
regression direct: 69 passed, 5 failures that reproduce
identically on the untouched main repo —
pre-existing/environment, not this branch. A second
isolated run (automation/media files) reached 46 passed /
0 failures before the runner's 540 s timeout under shared
swarm CPU load. First-load unchanged 454,413 B gz
(spreadsheet core is lazy-loaded).
