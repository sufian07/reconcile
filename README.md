# Reconcile

[![CI](https://github.com/sufian07/reconcile/actions/workflows/ci.yml/badge.svg)](https://github.com/sufian07/reconcile/actions/workflows/ci.yml)

Compares two records of the same money, such as your orders and your payment provider's export, and explains every difference.

**Try it:** [reconcile-gh7r.onrender.com/example](https://reconcile-gh7r.onrender.com/example) (free plan: the first visit after a quiet spell takes about a minute). It is a demo, so do not upload real customer data.

[![A split stick with notches for each payment, ours above and theirs below. Red marks where the two halves disagree.](docs/example.jpg)](https://reconcile-gh7r.onrender.com/example)

A total that is off by 108.50 tells you nothing about why. Reconcile says which rows cause it, and what kind of problem each one is:

```console
$ uv run reconcile examples/ours.csv examples/theirs.csv
```

```text
2 matched, 1 probable, 1 timing, 1 amount, 1 duplicate, 2 missing

USD: ours 432.25, theirs 323.75, difference 108.50
  15.00 from rows only one side has
  75.50 from duplicates
  18.00 from amounts that differ

Only on one side
  order-105 (pay_D4): 30.00 USD is only in ours, 2026-03-02 13:05
  txn_6 (pay_G7): 15.00 USD is only in theirs, 2026-03-02 18:30

Duplicates
  order-104 (pay_C3): 75.50 USD is an extra copy in ours, 2026-03-02 11:40

Different amounts
  order-102 and txn_2 (pay_B2): 120.00 USD in ours, 102.00 USD in theirs

Too far apart in time
  order-107 and txn_5 (pay_F6): 64.00 USD, 2026-03-02 16:45 in ours, 2026-03-05 08:00 in theirs

Probably the same, but without a shared key
  order-106 and txn_4: 18.25 USD, 2026-03-02 15:20 in ours, 2026-03-02 15:20 in theirs
```

## Use it

You need [uv](https://docs.astral.sh/uv/). Reconcile itself has no dependencies beyond Python 3.12; only the upload page needs a few packages.

```sh
git clone https://github.com/sufian07/reconcile && cd reconcile
uv run reconcile examples/ours.csv examples/theirs.csv
```

Both files need the columns `id`, `amount`, `currency` and `at`, in any order. A `key` column holds the name both sides know a payment by, such as a payment ID. Other columns are ignored.

| Option | Meaning |
|---|---|
| `--window 6h` | How far apart two times may be and still agree (default `1d`) |
| `--limit 50` | How many findings to list of each kind (default 20) |
| `--json` | The whole report as JSON, for another program |

It exits with 0 if the files agree, 1 if they differ and 2 if a file cannot be used, so a scheduled job can act on the result.

## Upload page

```sh
uv run --extra web uvicorn --factory reconcile.web.app:create_app
```

Then open <http://localhost:8000>. Choose two files and get the same report as a page. `/example` shows one without uploading anything.

The report draws the payments as a split tally stick. Debts were once recorded that way: notches cut across a stick, wider for larger sums, then the stick split so that each side kept half. To settle, they held the halves together. Here a notch on one half only is a missing row, one that is too wide is a wrong amount, and each red notch links to its row below. The page works without JavaScript.

![Two findings: a payment that is 18.00 larger in ours, and one recorded 2 days 15 hours apart.](docs/findings.jpg)

Programs can send the files to `/api/report` and get JSON:

```sh
curl -F ours=@examples/ours.csv -F theirs=@examples/theirs.csv -F window=6h localhost:8000/api/report
```

Uploaded files are compared and then discarded. Together they may be up to 5 MB, and one comparison runs at a time, so that it fits a server with 512 MB of memory. The command has no such limit.

## Deployment

`render.yaml` deploys the Docker image as a free web service on Render, after CI passes on `main`. CI first runs that image with 512 MB of memory and sends it three of the largest uploads at once, then one with a tenth of a processor.

## What it finds

| Kind | Meaning |
|---|---|
| `missing` | Only one side has it |
| `duplicate` | An extra copy of a key that is already accounted for |
| `amount` | Same key, different amount |
| `currency` | Same key, different currency |
| `timing` | Same key and amount, but further apart than the window |
| `probable` | No shared key, but the same amount and currency within the window |
| `matched` | Everything agrees |

## On real data

I compared [Ledgerline](https://github.com/sufian07/ledgerline), my credits API, with my Stripe test account on 22 December 2026. Ledgerline's export comes from `GET /v1/exports/payments.csv`. `script/stripe_export.py` lists Stripe's paid checkouts in the same columns; it accepts only test keys.

```sh
STRIPE_SECRET_KEY=sk_test_... uv run python script/stripe_export.py stripe.csv
uv run reconcile ledgerline.csv stripe.csv
```

```text
3 missing

USD: ours 4.00, theirs 55.00, difference -51.00
  -51.00 from rows only one side has

Only on one side
  pi_3Up7K4… (cs_test_a0fZ…): 25.00 USD is only in theirs, 2026-12-21 14:12
  pi_3Up7M7… (cs_test_a0Ns…): 30.00 USD is only in theirs, 2026-12-21 14:14
  c6dff1ee… (cs_newdb_check): 4.00 USD is only in ours, 2026-12-21 14:32
```

All three are real, and each has a cause:

- **The two Stripe payments** were made while Ledgerline still used its first database, which credited at least the 25.00 one. When the free database was replaced, the new one started empty, but the money stayed at Stripe.
- **The 4.00** is a signed test event I sent to the new database to check it worked. Ledgerline credited it, but no customer paid it.

Totals alone would say Ledgerline is short by 51.00. The report says which payments, and that one row on our side should not exist at all.

## Decisions

- **A guess is never reported as a fact.** Rows with a shared key are compared first. Only what is left is paired by amount and time, and that is called probable. A report with probable matches does not count as agreement.
- **A duplicate is never explained away.** An extra copy could often be paired with some unrelated row of the same amount. That would hide a double charge, so duplicates stay out of the guessing.
- **Every cent is accounted for.** Each row ends up in exactly one finding, so the parts always add up to the whole difference, in each currency.
- **Pairing finds as many matches as possible.** Always taking the two closest rows can leave others stranded. Walking both sides in time order does not.
- **Amounts are whole cents, never floats.** An amount like `12.345` USD or `1.234,56` is refused with its line number, not rounded or guessed. So is anything over 15 digits.

## How it is tested

The rules in the previous section are written as properties, which [Hypothesis](https://hypothesis.readthedocs.io/) tries to break with random data on every run. For example: no row is lost or counted twice, the parts add up to the difference, the order of the rows never matters, and swapping the two files gives the mirrored report. The number of probable matches is checked against a second, slower algorithm.

CI also builds the package, generates a million payments with 1,000 planted faults, and requires exactly those faults to be found.

## Speed

Comparing two files of a million payments each took 19 seconds on a laptop (Intel Core i5-1335U, Windows, Python 3.12), including reading both files and writing the report. `script/generate.py` makes the files, so you can measure it yourself.

## Limits

- Both files are read into memory.
- One payment that the other side split into several rows is not recognised as such. It shows up as a different amount and duplicates, or as missing rows.
- Times without a zone are taken as UTC.

## License

[MIT](LICENSE). The headings use [Grenze](https://github.com/Omnibus-Type/Grenze), under the [SIL Open Font License](src/reconcile/web/grenze-OFL.txt).
