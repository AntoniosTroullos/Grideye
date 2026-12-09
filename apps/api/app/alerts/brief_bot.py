"""Alert bot for security analysts (``bot-v1``).

What it does:
* Posts the daily threat brief once a day (from 06:00 UTC) to every analyst who subscribed, in the language they
  chose (English by default, or Dutch or French). On a calm day with nothing new it posts a one-line "calm" note, never a long list.
* Posts an alert as soon as a new item needs attention (severity 3, or 2 when confirmed or reported), once per item.
* Answers follow-ups in the same conversation: "2" or "details 2" (what happened, what it means, what to do, sources),
  "case 2" (opens a case from item 2), "relevant 2" / "noise 2" (feedback that trains the news filter), "brief"
  (today's brief again), "help". Keywords work in English, Dutch and French.

Who it talks to: only employees who subscribed themselves. It never messages anyone else, and it never sends
outside GridEye unless NOTIFICATION_MODE=live and a channel is configured; otherwise the Teams post is simulated and
logged as SANDBOX. Every message is an in-app notification, so the conversation is auditable.
"""

from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import Employee, EventFeedback, Notification, NotificationDelivery, UserPreference
from ..core.settings import get_settings
from ..risk import cases, threat_brief

VERSION = "bot-v1"
SUB = "bot:threat-brief"
LANG_PREFIX = "bot-lang:"
LANGS = ("en", "nl", "fr")
DAILY_HOUR_UTC = 6
KINDS = ("bot_brief", "bot_alert", "bot_reply", "bot_user")

L = {
    "en": {"confirmed": "CONFIRMED", "reported": "REPORTED", "unconfirmed": "UNCONFIRMED", "brief": "Daily threat brief", "alert": "Alert",
           "calm_day": "Calm: nothing new that matters for Elia since the last brief.", "reply_hint": "Reply with a number for details, 'case N' to open a case, 'help' for more.",
           "help": "Commands: N or 'details N' (details of item N), 'case N' (open a case), 'relevant N' / 'noise N' (teach the filter), 'brief' (today's brief).",
           "unknown": "I did not understand. Reply 'help' for the commands.", "no_item": "There is no item {n} in the last brief.",
           "case_opened": "Case opened: {title}. See /cases.", "feedback": "Thanks: item {n} marked as {label}. The news filter learns from this.",
           "what": "What happened", "means": "What it means for Elia", "do": "What to do or watch", "sources": "Sources", "km": "km from Elia HQ", "quiet": "Nothing to report"},
    "nl": {"confirmed": "BEVESTIGD", "reported": "GEMELD", "unconfirmed": "NIET BEVESTIGD", "brief": "Dagelijkse dreigingsbriefing", "alert": "Alert",
           "calm_day": "Rustig: niets nieuws dat ertoe doet voor Elia sinds de vorige briefing.",
           "reply_hint": "Antwoord met een nummer voor details, 'dossier N' om een dossier te openen, 'hulp' voor meer.",
           "help": "Commando's: N of 'details N', 'dossier N' (dossier openen), 'relevant N' / 'ruis N' (filter trainen), 'briefing' (briefing van vandaag).",
           "unknown": "Dat begreep ik niet. Antwoord 'hulp' voor de commando's.", "no_item": "Er is geen item {n} in de laatste briefing.",
           "case_opened": "Dossier geopend: {title}. Zie /cases.", "feedback": "Bedankt: item {n} gemarkeerd als {label}. De nieuwsfilter leert hiervan.",
           "what": "Wat gebeurde er", "means": "Wat betekent het voor Elia", "do": "Wat te doen of op te volgen", "sources": "Bronnen", "km": "km van Elia HQ", "quiet": "Niets te melden"},
    "fr": {"confirmed": "CONFIRMÉ", "reported": "RAPPORTÉ", "unconfirmed": "NON CONFIRMÉ", "brief": "Briefing quotidien des menaces", "alert": "Alerte",
           "calm_day": "Calme : rien de nouveau d'important pour Elia depuis le dernier briefing.",
           "reply_hint": "Répondez par un numéro pour les détails, 'dossier N' pour ouvrir un dossier, 'aide' pour plus.",
           "help": "Commandes : N ou 'details N', 'dossier N' (ouvrir un dossier), 'pertinent N' / 'bruit N' (entraîner le filtre), 'briefing' (briefing du jour).",
           "unknown": "Je n'ai pas compris. Répondez 'aide' pour les commandes.", "no_item": "Il n'y a pas d'élément {n} dans le dernier briefing.",
           "case_opened": "Dossier ouvert : {title}. Voir /cases.", "feedback": "Merci : élément {n} marqué {label}. Le filtre apprend de ceci.",
           "what": "Ce qui s'est passé", "means": "Ce que cela signifie pour Elia", "do": "Que faire ou surveiller", "sources": "Sources", "km": "km du siège d'Elia", "quiet": "Rien à signaler"},
}

CMD = [
    ("help", re.compile(r"^(help|hulp|aide|\?)$", re.I)),
    ("brief", re.compile(r"^(brief|briefing|samenvatting|r[ée]sum[ée])$", re.I)),
    ("case", re.compile(r"^(case|dossier|zaak)\s+(\d+)$", re.I)),
    ("relevant", re.compile(r"^(relevant|pertinent|belangrijk|confirm|bevestig|confirme)\s+(\d+)$", re.I)),
    ("noise", re.compile(r"^(noise|ruis|bruit|irrelevant|false|vals|faux)\s+(\d+)$", re.I)),
    ("details", re.compile(r"^(?:(?:details?|detail|meer|plus|info)\s+)?(\d+)$", re.I)),
]


# ------------------------------------------------------------------ subscription


def _pref(db: Session, employee_id: int) -> UserPreference:
    pref = db.get(UserPreference, employee_id)
    if pref is None:
        pref = UserPreference(employee_id=employee_id, channels={}, topics=[], countries=[])
        db.add(pref)
        db.flush()
    return pref


def subscription(db: Session, employee_id: int) -> dict:
    pref = db.get(UserPreference, employee_id)
    topics = (pref.topics or []) if pref else []
    lang = next((t[len(LANG_PREFIX):] for t in topics if t.startswith(LANG_PREFIX)), "en")
    return {"subscribed": SUB in topics, "lang": lang}


def subscribe(db: Session, p: Principal, on: bool, lang: str = "en") -> dict:
    """An analyst subscribes (or unsubscribes) themselves. Nobody can subscribe someone else."""
    lang = lang if lang in LANGS else "en"
    pref = _pref(db, p.employee_id)
    topics = [t for t in (pref.topics or []) if t != SUB and not t.startswith(LANG_PREFIX)]
    if on:
        topics += [SUB, LANG_PREFIX + lang]
    pref.topics = topics
    db.commit()
    return subscription(db, p.employee_id)


def recipients(db: Session, org_id: int) -> list[tuple[Employee, str]]:
    out = []
    for emp, pref in db.execute(select(Employee, UserPreference).join(UserPreference, UserPreference.employee_id == Employee.id)
                                .where(Employee.org_id == org_id)):
        topics = pref.topics or []
        if SUB in topics:
            out.append((emp, next((t[len(LANG_PREFIX):] for t in topics if t.startswith(LANG_PREFIX)), "en")))
    return out


# ------------------------------------------------------------------ messages


def _items(brief: dict) -> list[dict]:
    return [i for s in brief["sections"] for i in s["items"]]


def format_brief(brief: dict, lang: str) -> tuple[str, list[int]]:
    t = L[lang]
    lines = [f"{t['brief']} · {brief['status']['label']}", brief["bottom_line"], ""]
    ids: list[int] = []
    for s in brief["sections"]:
        if s["quiet"]:
            continue
        lines.append(s["title"])
        for i in s["items"]:
            ids.append(i["event_id"])
            km = f", {i['km_from']['elia-hq']} {t['km']}" if i["km_from"] else ""
            src = i["sources"][0]["publisher"] if i["sources"] else "-"
            lines.append(f"[{len(ids)}] ({i['severity']}) {i['what_happened']['headline']} · {t[i['label']]} · {src}{km}")
        lines.append("")
    quiet = [s["title"] for s in brief["sections"] if s["quiet"]]
    if quiet:
        lines.append(t["quiet"] + ": " + ", ".join(quiet))
    lines.append(t["reply_hint"])
    return "\n".join(lines).strip(), ids


def format_item(i: dict, n: int, lang: str) -> str:
    t = L[lang]
    km = f" · {i['km_from']['elia-hq']} {t['km']}" if i["km_from"] else ""
    src = "; ".join(f"{s['publisher']} {s['url']}" for s in i["sources"]) or "-"
    return "\n".join([f"[{n}] ({i['severity']}) {t[i['label']]}{km}", f"{t['what']}: {i['what_happened']['headline']}",
                      f"{t['means']}: {i['what_it_means']}", f"{t['do']}: {i['what_to_do']}", f"{t['sources']}: {src}", i["evidence_note"]])


def _post(db: Session, emp: Employee, kind: str, title: str, body: str, ids: list[int], reason: str) -> Notification:
    n = Notification(org_id=emp.org_id, employee_id=emp.id, kind=kind, title=title[:400], body=body, link="/threat-brief?items=" + ",".join(map(str, ids)),
                     priority=None, routing_reason=f"{VERSION}: {reason}",
                     read_at=utcnow() if kind in ("bot_user", "bot_reply") else None)
    db.add(n)
    db.flush()
    db.add(NotificationDelivery(notification_id=n.id, channel="in_app", status="delivered", mode="live", detail="stored in the bot conversation"))
    if kind in ("bot_brief", "bot_alert"):
        s = get_settings()
        db.add(NotificationDelivery(notification_id=n.id, channel="teams", status="simulated" if s.notification_mode != "live" else "skipped",
                                    mode="sandbox" if s.notification_mode != "live" else "live",
                                    detail=f"SANDBOX: would post to the Microsoft Teams chat of {emp.name}; no external message sent"
                                    if s.notification_mode != "live" else "live Teams adapter not enabled in this build"))
    return n


def _sent_today(db: Session, emp_id: int) -> Notification | None:
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalars(select(Notification).where(Notification.employee_id == emp_id, Notification.kind == "bot_brief", Notification.created_at >= start)
                      .order_by(desc(Notification.id)).limit(1)).first()


def _alerted(db: Session, emp_id: int, event_id: int) -> bool:
    since = utcnow() - timedelta(days=7)
    for link in db.scalars(select(Notification.link).where(Notification.employee_id == emp_id, Notification.kind == "bot_alert", Notification.created_at >= since)):
        if str(event_id) in (link or "").split("=")[-1].split(","):
            return True
    return False


def run(db: Session, org_id: int, force_brief: bool = False, only_employee: int | None = None, now_hour: int | None = None) -> dict:
    """Daily brief (once a day from 06:00 UTC) and alerts for new attention items, to subscribers only."""
    now = utcnow()
    briefs: dict[str, dict] = {}
    stats = {"recipients": 0, "briefs": 0, "alerts": 0, "calm_notes": 0}
    for emp, lang in recipients(db, org_id):
        if only_employee is not None and emp.id != only_employee:
            continue
        stats["recipients"] += 1
        b = briefs.get(lang) or briefs.setdefault(lang, threat_brief.build(db, org_id, 24, lang))
        attention = [i for i in _items(b) if i["severity"] >= 3 or (i["severity"] >= 2 and i["label"] in ("confirmed", "reported"))]
        for n, i in enumerate(_items(b), 1):
            if i in attention and not _alerted(db, emp.id, i["event_id"]):
                _post(db, emp, "bot_alert", f"{L[lang]['alert']}: {i['what_happened']['headline']}", format_item(i, n, lang) + "\n\n" + L[lang]["reply_hint"],
                      [i["event_id"]], "new item needs attention (severity 3, or 2 confirmed/reported)")
                stats["alerts"] += 1
        if force_brief or ((now.hour if now_hour is None else now_hour) >= DAILY_HOUR_UTC and not _sent_today(db, emp.id)):
            text, ids = format_brief(b, lang)
            new = [i for i in _items(b) if i["new"]]
            if b["status"]["value"] == "calm" and not new and not force_brief:
                _post(db, emp, "bot_brief", L[lang]["brief"], L[lang]["calm_day"], ids, "daily brief, calm and nothing new: one line only")
                stats["calm_notes"] += 1
            else:
                _post(db, emp, "bot_brief", f"{L[lang]['brief']} · {b['status']['label']}", text, ids, "daily brief")
                stats["briefs"] += 1
    db.commit()
    return {"version": VERSION, **stats, "mode": get_settings().notification_mode}


def _last_ids(db: Session, emp_id: int) -> list[int]:
    n = db.scalars(select(Notification).where(Notification.employee_id == emp_id, Notification.kind.in_(("bot_brief", "bot_alert")))
                   .order_by(desc(Notification.id)).limit(1)).first()
    tail = (n.link or "").split("=")[-1] if n else ""
    return [int(x) for x in tail.split(",") if x.isdigit()]


def reply(db: Session, p: Principal, text: str) -> dict:
    """An analyst's follow-up. Numbers refer to the items of the bot's last brief or alert."""
    sub = subscription(db, p.employee_id)
    lang = sub["lang"]
    t = L[lang]
    emp = db.get(Employee, p.employee_id)
    _post(db, emp, "bot_user", text[:200], text[:2000], [], "analyst message")
    cmd, arg = None, None
    for name, rx in CMD:
        m = rx.match(text.strip())
        if m:
            cmd, arg = name, (int(m.groups()[-1]) if m.groups() and m.groups()[-1] and m.groups()[-1].isdigit() else None)
            break
    answer = t["unknown"]
    ids = _last_ids(db, p.employee_id)
    if cmd == "help":
        answer = t["help"]
    elif cmd == "brief":
        run(db, p.org_id, force_brief=True, only_employee=p.employee_id)
        return {"ok": True, "answer": None}
    elif arg is not None:
        if not 1 <= arg <= len(ids):
            answer = t["no_item"].format(n=arg)
        else:
            eid = ids[arg - 1]
            b = threat_brief.build(db, p.org_id, 24 * 7, lang)
            item = next((i for i in _items(b) if i["event_id"] == eid), None)
            if cmd == "details":
                answer = format_item(item, arg, lang) if item else t["no_item"].format(n=arg)
            elif cmd == "case":
                title = (item["what_happened"]["headline"] if item else f"Event {eid}")[:300]
                c = cases.create(db, p, title, item["section"] if item else "geopolitics", item["severity"] if item else 1,
                                 item["what_it_means"] if item else "", [], ["Second independent source", "Official statement"], eid)
                answer = t["case_opened"].format(title=c.title)
            elif cmd in ("relevant", "noise"):
                fb = db.scalar(select(EventFeedback).where(EventFeedback.event_id == eid, EventFeedback.employee_id == p.employee_id))
                if fb:
                    fb.label = cmd
                else:
                    db.add(EventFeedback(org_id=p.org_id, event_id=eid, employee_id=p.employee_id, label=cmd))
                answer = t["feedback"].format(n=arg, label=cmd)
    _post(db, emp, "bot_reply", answer[:200], answer, ids, f"reply to '{text[:60]}'")
    db.commit()
    return {"ok": True, "answer": answer}


def conversation(db: Session, employee_id: int, limit: int = 60) -> list[dict]:
    rows = db.scalars(select(Notification).where(Notification.employee_id == employee_id, Notification.kind.in_(KINDS))
                      .order_by(desc(Notification.id)).limit(limit)).all()
    out = []
    for n in reversed(rows):
        deliveries = db.scalars(select(NotificationDelivery).where(NotificationDelivery.notification_id == n.id)).all()
        out.append({"id": n.id, "kind": n.kind, "from": "analyst" if n.kind == "bot_user" else "bot", "title": n.title, "body": n.body,
                    "at": n.created_at.isoformat() if n.created_at else None, "reason": n.routing_reason,
                    "deliveries": [{"channel": d.channel, "status": d.status, "mode": d.mode, "detail": d.detail} for d in deliveries]})
    return out
