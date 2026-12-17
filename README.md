# Bay Area Free Days

A small agent that emails you when museums, zoos, aquariums, gardens and science centers
around the San Francisco Bay Area are free to visit.

- **Every Friday morning**: one email listing everything free over the next 7 days, plus the always-free spots.
- **Every other morning**: a heads-up email if something is free **tomorrow** (about 24 hours ahead). No email on days with nothing coming up.

It runs on GitHub Actions at 15:00 UTC (7am Pacific in winter, 8am in summer). There is no server to maintain.

## One-time setup

The agent sends mail through a Gmail account using an app password.

1. Turn on 2-Step Verification for the Gmail account, then create an app password at
   <https://myaccount.google.com/apppasswords> (name it "Free days").
2. In this repository open **Settings → Secrets and variables → Actions → New repository secret** and add:

   | Secret | Value |
   | --- | --- |
   | `GMAIL_USER` | the Gmail address that sends the email |
   | `GMAIL_APP_PASSWORD` | the 16-character app password |
   | `TO_EMAIL` | where to deliver (optional, defaults to `GMAIL_USER`; separate several with commas) |

3. Open **Actions → Free days → Run workflow**, choose `digest`, and check your inbox.

## Updating the list

Attractions live in [`data/`](data), one JSON file per region. Each attraction has one or more rules:

| `type` | Meaning | Extra fields |
| --- | --- | --- |
| `always` | Always free (shown in the Friday list only) | |
| `monthly_weekday` | e.g. first Sunday of the month | `nth` (1 to 5, or -1 for last), `weekday` (`mon`..`sun`) |
| `weekly` | Every week on a day | `weekday` |
| `dates` | Specific announced dates | `dates`: `["2027-03-14", ...]` |

Optional on any rule: `who` (e.g. "Bay Area residents"), `hours`, `reservation`, `notes`,
`months` (only applies in these months, e.g. `[6, 7, 8]`), `except_dates` (skip these dates),
and `remind: false` (keep it in the Friday list but skip the 24-hour email).

Free-day policies change. Every email links to the attraction's own page so you can confirm before you go,
and places that announce dates one by one (such as the zoo and aquarium free days) need their `dates` refreshed each year.

## Run it locally

```bash
python3 free_days.py --mode digest --dry-run --html-out preview.html
```

```bash
python3 free_days.py --mode reminder --date 2027-01-02 --dry-run
```

```bash
python3 -m unittest
```
