#!/usr/bin/env python3
"""Bay Area free days agent.

Every Friday: emails the list of attractions that are free over the next 7 days.
Every other day: emails a heads-up if something is free tomorrow (24 hours ahead).

Standard library only. Attractions live in data/*.json.
"""
import argparse
import calendar
import datetime as dt
import glob
import html
import json
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage

try:
    from zoneinfo import ZoneInfo
    PACIFIC = ZoneInfo("America/Los_Angeles")
except Exception:  # pragma: no cover
    PACIFIC = None

HERE = os.path.dirname(os.path.abspath(__file__))
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
REGION_ORDER = ["San Francisco", "East Bay", "South Bay / Peninsula", "North Bay", "Bay Area-wide"]


# ---------- data ----------

def load_attractions(data_dir=None):
    data_dir = data_dir or os.path.join(HERE, "data")
    attractions = []
    for path in sorted(glob.glob(os.path.join(data_dir, "*.json"))):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for a in doc["attractions"]:
            a.setdefault("region", doc.get("region", ""))
            attractions.append(a)
    return attractions


def validate(attractions):
    """Return a list of problems found in the data files."""
    problems = []
    for a in attractions:
        name = a.get("name", "<no name>")
        for key in ("name", "city", "url", "rules"):
            if not a.get(key):
                problems.append("%s: missing %s" % (name, key))
        for r in a.get("rules", []):
            t = r.get("type")
            if t not in ("always", "monthly_weekday", "weekly", "dates"):
                problems.append("%s: unknown rule type %r" % (name, t))
            if t in ("monthly_weekday", "weekly") and r.get("weekday") not in WEEKDAYS:
                problems.append("%s: bad weekday %r" % (name, r.get("weekday")))
            if t == "monthly_weekday" and r.get("nth") not in (1, 2, 3, 4, 5, -1):
                problems.append("%s: bad nth %r" % (name, r.get("nth")))
            if t == "dates":
                for d in r.get("dates", []):
                    try:
                        dt.date.fromisoformat(d)
                    except ValueError:
                        problems.append("%s: bad date %r" % (name, d))
            for d in r.get("except_dates", []):
                try:
                    dt.date.fromisoformat(d)
                except ValueError:
                    problems.append("%s: bad except date %r" % (name, d))
    return problems


# ---------- rules ----------

def nth_weekday(year, month, weekday, nth):
    """Date of the nth (1-5, or -1 for last) given weekday in a month, or None."""
    days = [d for d in calendar.Calendar().itermonthdates(year, month)
            if d.month == month and d.weekday() == weekday]
    if nth == -1:
        return days[-1]
    return days[nth - 1] if nth <= len(days) else None


def rule_matches(rule, day):
    if day.isoformat() in rule.get("except_dates", []):
        return False
    months = rule.get("months")
    if months and day.month not in months:
        return False
    t = rule["type"]
    if t == "always":
        return True
    if t == "weekly":
        return day.weekday() == WEEKDAYS.index(rule["weekday"])
    if t == "monthly_weekday":
        return day == nth_weekday(day.year, day.month, WEEKDAYS.index(rule["weekday"]), rule["nth"])
    if t == "dates":
        return day.isoformat() in rule.get("dates", [])
    return False


def free_on(attractions, day, include_always=False):
    """List of (attraction, rule) that are free on the given day."""
    hits = []
    for a in attractions:
        for r in a["rules"]:
            if r["type"] == "always" and not include_always:
                continue
            if rule_matches(r, day):
                hits.append((a, r))
    hits.sort(key=lambda h: (_region_rank(h[0]), h[0]["name"]))
    return hits


def always_free(attractions):
    out = [(a, r) for a in attractions for r in a["rules"] if r["type"] == "always"]
    out.sort(key=lambda h: (_region_rank(h[0]), h[0]["name"]))
    return out


def _region_rank(a):
    region = a.get("region", "")
    return REGION_ORDER.index(region) if region in REGION_ORDER else len(REGION_ORDER)


# ---------- rendering ----------

def fmt_day(day):
    return "%s, %s %d" % (day.strftime("%A"), day.strftime("%B"), day.day)


def _who(rule):
    who = rule.get("who") or "everyone"
    return "" if who.lower() == "everyone" else who


def _details(a, r):
    """Short text fragments describing the conditions of a free entry."""
    parts = []
    if r.get("hours"):
        parts.append(r["hours"])
    if _who(r):
        parts.append("for " + _who(r))
    if r.get("reservation"):
        parts.append(r["reservation"])
    if r.get("notes"):
        parts.append(r["notes"])
    if a.get("kids_note"):
        parts.append("Kids: " + a["kids_note"])
    if a.get("confidence", "").startswith(("partial", "unver")):
        parts.append("not fully confirmed, check the site")
    return parts


def text_entry(a, r):
    line = "- %s (%s)" % (a["name"], a["city"])
    details = _details(a, r)
    if details:
        line += "\n    " + "; ".join(details)
    return line + "\n    " + a["url"]


def html_entry(a, r):
    details = _details(a, r)
    who = _who(r)
    badge = ""
    if who:
        badge = (' <span style="background:#fff3cd;color:#664d03;border-radius:10px;'
                 'padding:1px 8px;font-size:12px;white-space:nowrap">%s</span>' % html.escape(who))
        details = [d for d in details if d != "for " + who]
    out = ('<li style="margin:0 0 10px"><a href="%s" style="color:#0b57d0;font-weight:600;'
           'text-decoration:none">%s</a> <span style="color:#666">· %s</span>%s'
           % (html.escape(a["url"], quote=True), html.escape(a["name"]), html.escape(a["city"]), badge))
    if details:
        out += '<div style="color:#444;font-size:14px">%s</div>' % html.escape("; ".join(details))
    return out + "</li>"


def _grouped(hits):
    groups = []
    for a, r in hits:
        region = a.get("region") or "Other"
        if not groups or groups[-1][0] != region:
            groups.append((region, []))
        groups[-1][1].append((a, r))
    return groups


def _html_list(hits):
    out = []
    for region, items in _grouped(hits):
        out.append('<div style="font-size:12px;letter-spacing:.06em;text-transform:uppercase;'
                   'color:#888;margin:12px 0 4px">%s</div>' % html.escape(region))
        out.append('<ul style="margin:0;padding-left:20px">%s</ul>'
                   % "".join(html_entry(a, r) for a, r in items))
    return "".join(out)


def _text_list(hits):
    out = []
    for region, items in _grouped(hits):
        out.append("[%s]" % region)
        out.extend(text_entry(a, r) for a, r in items)
    return "\n".join(out)


FOOTER_TEXT = ("Free days change and some sell out. Tap through to confirm, and book a "
               "ticket if a reservation is needed, before you load up the car.")


def _wrap_html(title, body):
    return ('<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;'
            'max-width:640px;margin:0 auto;color:#222;line-height:1.45">'
            '<h1 style="font-size:22px;margin:0 0 4px">%s</h1>%s'
            '<p style="color:#777;font-size:13px;border-top:1px solid #eee;padding-top:12px;'
            'margin-top:24px">%s</p></div>' % (html.escape(title), body, html.escape(FOOTER_TEXT)))


def build_digest(attractions, today):
    """Friday list: today through the next 6 days, plus the always-free list."""
    days = [today + dt.timedelta(days=i) for i in range(7)]
    title = "Free with the kids: %s to %s" % (
        "%s %d" % (days[0].strftime("%b"), days[0].day), "%s %d" % (days[-1].strftime("%b"), days[-1].day))
    text, body, total = [title, ""], [], 0
    for i, day in enumerate(days):
        hits = free_on(attractions, day)
        if not hits:
            continue
        total += len(hits)
        label = fmt_day(day) + (" (today)" if i == 0 else " (tomorrow)" if i == 1 else "")
        text += [label.upper(), _text_list(hits), ""]
        body.append('<h2 style="font-size:17px;margin:22px 0 0;padding:6px 10px;background:%s;'
                    'border-radius:6px">%s</h2>%s'
                    % ("#e6f4ea" if i <= 1 else "#f3f4f6", html.escape(label), _html_list(hits)))
    if not total:
        text += ["No special free days this week. The always-free spots below are still open.", ""]
        body.append("<p>No special free days this week. The always-free spots below are still open.</p>")
    always = always_free(attractions)
    if always:
        text += ["ALWAYS FREE", _text_list(always), ""]
        body.append('<h2 style="font-size:17px;margin:26px 0 0;padding:6px 10px;background:#f3f4f6;'
                    'border-radius:6px">Always free</h2>%s' % _html_list(always))
    text.append(FOOTER_TEXT)
    intro = '<p style="color:#555;margin:0 0 8px">%d free-admission option%s over the next 7 days.</p>' % (
        total, "" if total == 1 else "s")
    return title, "\n".join(text), _wrap_html(title, intro + "".join(body))


def build_reminder(attractions, today):
    """24-hour heads-up for tomorrow. Returns None when nothing is free tomorrow."""
    tomorrow = today + dt.timedelta(days=1)
    hits = [(a, r) for a, r in free_on(attractions, tomorrow) if r.get("remind", True)]
    if not hits:
        return None
    names = [a["name"] for a, _ in hits]
    short = names[0] if len(names) == 1 else "%s + %d more" % (names[0], len(names) - 1)
    title = "Free tomorrow: %s" % short
    heading = "Free tomorrow, %s" % fmt_day(tomorrow)
    text = "\n".join([heading, "", _text_list(hits), "", FOOTER_TEXT])
    return title, text, _wrap_html(heading, _html_list(hits))


# ---------- delivery ----------

def send_email(subject, text, html_body):
    user = os.environ.get("GMAIL_USER", "").strip()
    password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
    to = os.environ.get("TO_EMAIL", "").strip() or user
    if not user or not password:
        sys.exit("GMAIL_USER and GMAIL_APP_PASSWORD must be set to send email "
                 "(use --dry-run to preview without sending).")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "Bay Area Free Days <%s>" % user
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html_body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)


def pacific_today():
    now = dt.datetime.now(PACIFIC) if PACIFIC else dt.datetime.utcnow() - dt.timedelta(hours=8)
    return now.date()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--mode", choices=["auto", "digest", "reminder", "validate"], default="auto",
                   help="auto = Friday list on Fridays, 24-hour reminder on other days")
    p.add_argument("--date", help="pretend today is YYYY-MM-DD (Pacific)")
    p.add_argument("--dry-run", action="store_true", help="print instead of sending")
    p.add_argument("--html-out", help="with --dry-run, also write the HTML email to this file")
    args = p.parse_args(argv)

    attractions = load_attractions()
    problems = validate(attractions)
    if problems:
        sys.exit("Data problems:\n  " + "\n  ".join(problems))
    if args.mode == "validate":
        print("%d attractions OK" % len(attractions))
        return

    today = dt.date.fromisoformat(args.date) if args.date else pacific_today()
    mode = args.mode
    if mode == "auto":
        mode = "digest" if today.weekday() == 4 else "reminder"

    message = build_digest(attractions, today) if mode == "digest" else build_reminder(attractions, today)
    if message is None:
        print("%s: nothing free tomorrow, no email sent." % today)
        return
    subject, text, html_body = message
    if args.dry_run:
        print("Subject: %s\n\n%s" % (subject, text))
        if args.html_out:
            with open(args.html_out, "w", encoding="utf-8") as f:
                f.write(html_body)
        return
    send_email(subject, text, html_body)
    print("%s: sent %s email (%s)" % (today, mode, subject))


if __name__ == "__main__":
    main()
