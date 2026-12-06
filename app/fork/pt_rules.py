"""Portuguese legal deadlines as May reminders (fork).

For a vehicle whose country of registration is Portugal, keeps one open May
reminder per kind, each moved on to the next deadline once completed:

* inspection (IPO), from the date of first registration:
  M1 (light passenger car): 4 years, then every 2 years until 8, then yearly;
  N1 (light goods): 2 years, then yearly.
  (IMT; the inspection may be done up to 3 months before the deadline.)
* IUC: until 2026, by the last day of the month of first registration;
  2027 (transition, DL 161/2026 art. 6): October, or July and October above
  500 €; from 2028 (art. 17): April, with further instalments in July and/or
  October above 100 € / 500 € of total IUC per taxpayer.
* insurance: yearly on the renewal date.

Notifications: upstream sends one, ``notify_days_before`` (30) days ahead.
The fork adds the day before, and for inspection the opening of the
three-month window, through the same notification channels.
"""

import calendar
import hashlib
import logging
from datetime import date, timedelta

from flask import has_request_context

from app import db
from app.fork.i18n import ft
from app.fork.models import ensure_tables, pt_deadline, vehicle_country
from app.models import Reminder, User, Vehicle

log = logging.getLogger(__name__)

NOTIFY_DAYS = 30
KINDS = ('inspection', 'iuc', 'insurance')
REMINDER_TYPES = {'inspection': 'mot', 'iuc': 'tax', 'insurance': 'insurance'}
CATEGORIES = ('M1', 'N1')


# --------------------------------------------------------------------------
# Date rules
# --------------------------------------------------------------------------

def _anniversary(first, years):
    """first + years, with 29 February falling back to 28 February."""
    y = first.year + years
    day = min(first.day, calendar.monthrange(y, first.month)[1])
    return date(y, first.month, day)


def months_before(d, months):
    """Same day ``months`` earlier (clamped to the month's last day)."""
    m = d.month - months
    y = d.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def inspection_deadlines(first, category, until_year):
    """All inspection deadlines up to ``until_year``."""
    if category == 'M1':
        ages = [4, 6] + list(range(8, until_year - first.year + 2))
    elif category == 'N1':
        ages = list(range(2, until_year - first.year + 2))
    else:
        return []
    return [_anniversary(first, a) for a in ages if first.year + a <= until_year]


def iuc_deadline(first, year):
    """IUC deadline in ``year`` (not for the year of first registration)."""
    if year <= first.year:
        return None
    if year <= 2026:
        last = calendar.monthrange(year, first.month)[1]
        return date(year, first.month, last)
    if year == 2027:
        return date(2027, 10, 31)
    return date(year, 4, 30)


def iuc_note(year, lang):
    if year <= 2026:
        return ft('IUC is due by the last day of the month of first registration.', _lang=lang)
    if year == 2027:
        return ft('2027 (transition): one payment in October; above 500 € of total IUC, '
                  'two payments in July and October (or all in July).', _lang=lang)
    return ft('From 2028: by the end of April; above 100 € of total IUC also October, '
              'above 500 € also July (or all in April).', _lang=lang)


def next_deadline(kind, info, after):
    """First deadline strictly after ``after`` (a date)."""
    first, renewal = info.get('first_registration'), info.get('insurance_renewal')
    if kind == 'inspection' and first:
        for d in inspection_deadlines(first, info.get('category') or 'M1', after.year + 3):
            if d > after:
                return d
    elif kind == 'iuc' and first:
        for year in range(after.year, after.year + 3):
            d = iuc_deadline(first, year)
            if d and d > after:
                return d
    elif kind == 'insurance' and renewal:
        for years in range(after.year - renewal.year, after.year - renewal.year + 3):
            if years < 0:
                continue
            d = _anniversary(renewal, years)
            if d > after:
                return d
    return None


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

def country_info(vehicle_id):
    ensure_tables()
    row = db.session.execute(vehicle_country.select().where(
        vehicle_country.c.vehicle_id == vehicle_id)).first()
    return row._asdict() if row else {}


def save_country_info(vehicle_id, **values):
    ensure_tables()
    db.session.execute(vehicle_country.delete().where(vehicle_country.c.vehicle_id == vehicle_id))
    if any(v not in (None, '') for v in values.values()):
        db.session.execute(vehicle_country.insert().values(vehicle_id=vehicle_id, **values))


def _fingerprint(kind, info):
    parts = [kind, info.get('country') or '', str(info.get('first_registration') or ''),
             info.get('category') or '', str(info.get('insurance_renewal') or '')]
    return hashlib.sha1('|'.join(parts).encode()).hexdigest()[:16]


def _texts(kind, due, lang):
    if kind == 'inspection':
        window = months_before(due, 3)
        return (ft('Periodic inspection (IPO)', _lang=lang),
                ft('Deadline %(due)s. It can be done from %(start)s (up to 3 months before).',
                   _lang=lang, due=due.isoformat(), start=window.isoformat()))
    if kind == 'iuc':
        return (ft('IUC (vehicle tax) %(year)s', _lang=lang, year=due.year), iuc_note(due.year, lang))
    return (ft('Insurance renewal', _lang=lang),
            ft('Yearly renewal of the vehicle insurance.', _lang=lang))


# --------------------------------------------------------------------------
# Sync
# --------------------------------------------------------------------------

def sync_vehicle(vehicle, today=None):
    """Create or update the managed reminders of one vehicle. Commits."""
    today = today or date.today()
    info = country_info(vehicle.id)
    rows = db.session.execute(pt_deadline.select().where(
        pt_deadline.c.vehicle_id == vehicle.id)).all()
    owner = db.session.get(User, vehicle.owner_id)
    lang = getattr(owner, 'language', None) or 'en'
    changed = False

    for kind in KINDS:
        kind_rows = [r for r in rows if r.kind == kind]
        reminders = [(r, db.session.get(Reminder, r.reminder_id)) for r in kind_rows]
        open_ = [(r, m) for r, m in reminders if m is not None and not m.is_completed]
        done = [m for _, m in reminders if m is not None and m.is_completed]
        # Rows whose reminder was deleted by hand are forgotten.
        for r, m in reminders:
            if m is None:
                db.session.execute(pt_deadline.delete().where(pt_deadline.c.reminder_id == r.reminder_id))
                changed = True

        needs = 'insurance_renewal' if kind == 'insurance' else 'first_registration'
        applicable = info.get('country') == 'PT' and bool(info.get(needs)) and (
            kind != 'inspection' or (info.get('category') or 'M1') in CATEGORIES)
        fp = _fingerprint(kind, info)

        if not applicable:
            for r, m in open_:  # rule no longer applies: drop our open reminder
                db.session.delete(m)
                changed = True
            continue

        last_done = max((m.due_date for m in done), default=None)
        if open_:
            r, m = open_[0]
            if r.inputs == fp:
                continue
            target = next_deadline(kind, info, last_done or (today - timedelta(days=1)))
            title, desc = _texts(kind, target, lang)
            m.due_date, m.title, m.description = target, title, desc
            m.notification_sent = False
            db.session.execute(pt_deadline.update().where(
                pt_deadline.c.reminder_id == r.reminder_id).values(inputs=fp, stages_sent=''))
            changed = True
            continue

        target = next_deadline(kind, info, last_done or (today - timedelta(days=1)))
        if target is None:
            continue
        title, desc = _texts(kind, target, lang)
        m = Reminder(vehicle_id=vehicle.id, user_id=vehicle.owner_id, title=title,
                     description=desc, reminder_type=REMINDER_TYPES[kind], due_date=target,
                     recurrence='none', notify_days_before=NOTIFY_DAYS)
        db.session.add(m)
        db.session.flush()
        db.session.execute(pt_deadline.insert().values(
            reminder_id=m.id, vehicle_id=vehicle.id, kind=kind, inputs=fp, stages_sent=''))
        changed = True

    if changed:
        db.session.commit()
    return changed


def sync_all(today=None):
    ensure_tables()
    ids = [r.vehicle_id for r in db.session.execute(vehicle_country.select()).all()]
    ids += [r.vehicle_id for r in db.session.execute(pt_deadline.select()).all()]
    for vid in set(ids):
        v = db.session.get(Vehicle, vid)
        if v is not None:
            sync_vehicle(v, today)


# --------------------------------------------------------------------------
# Extra notifications
# --------------------------------------------------------------------------

def _stages(kind, due):
    """(name, date from which to send) of the fork's extra notifications."""
    stages = [('eve', due - timedelta(days=1))]
    if kind == 'inspection':
        stages.insert(0, ('window', months_before(due, 3)))
    return stages


def send_extra_notifications(today=None):
    """Window-opening and day-before notices for managed reminders."""
    from app.services.notifications import NotificationService

    today = today or date.today()
    ensure_tables()
    sent = 0
    for row in db.session.execute(pt_deadline.select()).all():
        reminder = db.session.get(Reminder, row.reminder_id)
        if reminder is None or reminder.is_completed:
            continue
        user = db.session.get(User, reminder.user_id)
        if not user or not user.email_reminders or user.notification_method == 'none':
            continue
        done = set(filter(None, (row.stages_sent or '').split(',')))
        lang = getattr(user, 'language', None) or 'en'
        for stage, start in _stages(row.kind, reminder.due_date):
            if stage in done or today < start:
                continue
            if stage == 'window' and today > reminder.due_date - timedelta(days=NOTIFY_DAYS):
                done.add(stage)  # the 30-day notice already covers it
                continue
            vehicle = reminder.vehicle.name if reminder.vehicle else ''
            if stage == 'eve':
                title = ft('Tomorrow: %(title)s', _lang=lang, title=reminder.title)
            else:
                title = ft('You can now do the %(title)s', _lang=lang, title=reminder.title)
            message = f'{vehicle}\n{reminder.title}\n{reminder.due_date.isoformat()}\n{reminder.description or ""}'
            try:
                ok, error = NotificationService.send_notification(user, title, message, reminder=reminder)
            except Exception as e:  # never break the scheduler loop
                ok, error = False, str(e)
            if ok:
                done.add(stage)
                sent += 1
            else:
                log.warning('Fork notification for reminder %s failed: %s', reminder.id, error)
        db.session.execute(pt_deadline.update().where(
            pt_deadline.c.reminder_id == row.reminder_id).values(stages_sent=','.join(sorted(done))))
    db.session.commit()
    return sent


def init_app(app):
    """Run the fork's daily work after upstream's reminder processing.

    The scheduler imports ``process_due_reminders`` from the module on each
    run, so replacing the module attribute is enough.
    """
    from app.services import reminder_processor

    upstream = reminder_processor.process_due_reminders
    if getattr(upstream, '_fork_wrapped', False):
        return

    def process_due_reminders(*args, **kwargs):
        try:
            sync_all()
        except Exception:
            log.exception('Fork deadline sync failed')
            db.session.rollback()
        stats = upstream(*args, **kwargs)
        try:
            send_extra_notifications()
        except Exception:
            log.exception('Fork extra notifications failed')
            db.session.rollback()
        return stats

    process_due_reminders._fork_wrapped = True
    reminder_processor.process_due_reminders = process_due_reminders
