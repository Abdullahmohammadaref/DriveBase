# Transaction suggestions: plan

27 Nov 2026. Status: plan only, nothing built. Technical details: `TECHNICAL.md` in this folder.

## What changes for the manager

**Today:** he imports the bank file. Every new row lands as "review required" with category, subcategory, VAT and car empty. He fills 3–4 dropdowns per row, then goes to the next one.

**Should be:** every new row lands with a suggestion in a thin bar above the dropdowns:

> Suggestion: Fahrzeugverkauf › Privat · 0% · Car #57 VW Golf. Why: buyer name and amount match. [Accept] [✕]

One click on Accept fills the fields, confirms the row and jumps to the next review row. If the suggestion is wrong, he ignores it and fills the fields by hand, like today.

## Rules it follows

- **Nothing is confirmed without his click.** The guess is stored apart from the real fields, so the cash book, reports and tax adviser exports never count a guess.
  Why this matters: today, saving any change confirms a row as soon as category, subcategory and VAT are filled, and the reports already include rows that are still under review. If the guess went into the real fields, a wrong guess would end up in the tax adviser's export.
- **Every suggestion says why** ("buyer name and amount match", "last 12 rows from Telekom were Phone").
- **No guess is better than a wrong guess.** It only suggests when its past record says it is almost always right.
- **Each dealer's guesses come only from that dealer's own history.** No data leaves the server, and no outside AI service is used.
- **No retraining job.** Every import reads the latest confirmed rows, so what he confirms today helps the next import.

## How it guesses (three steps, in this order)

1. **Match the row to a car.**
   Example: +€9,500 from "MUELLER HANS" on 12 March. Car #57 was sold to "Hans Müller" on 10 March for €9,500. Suggestion: car sale, car #57, VAT taken from that car's sale.
   Other clues: the invoice number, VIN or plate in the bank text, or a repair amount that matches a repair already entered on a car.
2. **Same sender as before.**
   Example: −€49.99 from "Telekom Deutschland". The last 12 Telekom rows were all "Phone" with 19%, so it suggests the same.
3. **Learn from the text.** Only if steps 1 and 2 leave too many rows without a guess. This is the only real machine-learning step, and we decide on it after measuring.

## Step zero: measure on real data before building any screen

- The local database is test data, so we need a copy of the real data. A command can open that copy read-only.
- The command replays the past. It goes through his confirmed rows in date order. For each one, it guesses using only older rows, then checks the guess against what he actually picked.
- Example output: "Of 3,200 confirmed rows, 61% got a guess. 97% of those guesses were fully right. Car sales: 88% matched the right car."
- **Go / no-go:** build the screen only if at least ~95% of guesses are fully right. Few guesses that are right beat many guesses that are wrong.

## Phases

| Phase | What | Size |
| :--- | :--- | :--- |
| 0 | Replay command and report on real data. Go / no-go. | small |
| 1 | Suggestions made at import time, plus the bar with Accept on the edit page | medium |
| 2 | Suggested category in grey in the list, plus a small "accepted vs changed" count | small |
| 3 | Text model, only if phase 0 shows a big gap | medium |

## How we know it works after launch

- **Accepted unchanged:** the share of suggestions he accepts without changing anything. Goal: above 90%.
- **Covered:** the share of imported rows that get a suggestion at all.
- If "accepted unchanged" drops, raise the bar for when it suggests.

## Decisions for you

1. **How do we get real data for step zero?** Recommendation: copy the server database to your laptop, outside the project folder, and delete it afterwards. The other option is running the command on the server, but that needs a deploy first.
2. **Should Accept also jump to the next review row?** Recommendation: yes, it matches how he works through the list today.
3. **"Accept all sure guesses" in one click?** Recommendation: not in the first version. Add it only if he asks for it after using the normal flow.

## Found while planning (problems that exist today, separate from this plan)

- **Only the first line of the bank text is kept.** Bank files usually have more lines, and invoice numbers and VINs are often on line 2 or 3.
  Should be: keep all lines in an extra field. The duplicate check must stay unchanged, or re-importing a file would create doubles.
- **The sender's IBAN is not kept** (if the bank file has it). It is the most reliable "same sender" clue.
- **Category is stored in two places.** The edit form saves the category as a name. The accounting report reads an older linked category first. If a row ever had the linked category, changing it in the form does not change what the accounting report shows.
  Example: a row linked to "Office" is changed to "Phone" in the form, but the tax adviser export still says "Office".
  We need to count how many real rows have this before deciding on a fix.
