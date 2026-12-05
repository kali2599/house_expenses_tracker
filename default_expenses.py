"""Recurring fixed expenses, with stable identities and inclusive month ranges."""
from datetime import datetime
from utils import parse_amount


def normalize_defaults(raw, notes=None):
    if isinstance(raw, dict) and raw.get('version') == 2 and isinstance(raw.get('expenses'), list):
        return raw.get('expenses', [])
    return [dict(id='legacy:' + category, category=category, amount=parse_amount(amount),
                 note=(notes or {}).get(category, 'Default'), start=None, end=None)
            for category, amount in (raw or {}).items() if parse_amount(amount)]


def validate_month(value):
    try:
        parsed = datetime.strptime(value, '%Y-%m')
        if parsed.strftime('%Y-%m') != value or not 1 <= parsed.year <= 9999:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError('Mese non valido. Usa il formato AAAA-MM.') from None
    return value


def sync_schedules(sm, rules, history, current, month_to_iso, is_active):
    """Apply new entries once; reconcile future entries without altering manual data."""
    with sm.conn:
        sm.conn.execute('BEGIN IMMEDIATE')
        # Bind pre-upgrade rows without changing their amounts or notes.
        legacy = sm.cursor.execute(
            'SELECT id, categoria, data FROM registro_spese WHERE is_default=1 AND default_expense_id IS NULL'
        ).fetchall()
        for entry_id, category, date in legacy:
            rule_id = 'legacy:' + category
            sm.cursor.execute('UPDATE registro_spese SET default_expense_id=? WHERE id=?', (rule_id, entry_id))
            month = date[3:] + '-' + date[:2]
            sm.cursor.execute('INSERT OR IGNORE INTO applied_defaults VALUES (?,?)', (rule_id, month))
        for month in sm.get_all_months():
            iso = month_to_iso(month)
            if iso < current:
                continue
            desired = {r['id']: r for r in rules
                       if (r['start'] <= iso if r['start'] else iso > current)
                       and (not r['end'] or iso <= r['end'])
                       and is_active(history.get(r['category']), month)}
            rows = sm.cursor.execute(
                'SELECT id,categoria,nota,importo,is_default,affects_balance,default_expense_id '
                'FROM registro_spese WHERE data=?', (iso[5:] + '-' + iso[:4],)).fetchall()
            existing = {r[6]: r for r in rows if r[6]}
            manual_categories = {r[1] for r in rows if not r[4] and r[5]}
            for rule_id in set(existing) | set(desired):
                row, rule = existing.get(rule_id), desired.get(rule_id)
                if row:
                    sm.cursor.execute('INSERT OR IGNORE INTO applied_defaults VALUES (?,?)', (rule_id, iso))
                    # Current month is charged once. Explicit edits/deletions remain overrides.
                    if iso == current or not row[4] or not row[5]:
                        continue
                    category, old = row[1], row[3]
                    if rule is None:
                        sm.cursor.execute('DELETE FROM registro_spese WHERE id=?', (row[0],))
                        sm.cursor.execute('DELETE FROM applied_defaults WHERE default_id=? AND month=?', (rule_id, iso))
                        change = -old
                    else:
                        if old == rule['amount'] and row[2] == (rule['note'] or 'Default'):
                            continue
                        change = parse_amount(rule['amount']) - old
                        sm.cursor.execute('UPDATE registro_spese SET nota=?,importo=? WHERE id=?',
                                          (rule['note'] or 'Default', rule['amount'], row[0]))
                    balance = sm.get_value_by_attrANDmonth(month, category)
                    sm.update_value_by_attrANDmonth(month, category, round(balance + change, 2))
                elif rule:
                    if sm.cursor.execute('SELECT 1 FROM applied_defaults WHERE default_id=? AND month=?', (rule_id, iso)).fetchone():
                        continue
                    # Preserve the legacy per-category override behavior on upgraded accounts.
                    if rule_id.startswith('legacy:') and rule['category'] in manual_categories:
                        continue
                    category = rule['category']
                    sm.insert_expense_in_registry(category, rule['note'] or 'Default', rule['amount'],
                                                  iso[5:] + '-' + iso[:4], is_default=1)
                    sm.cursor.execute('UPDATE registro_spese SET default_expense_id=? WHERE id=last_insert_rowid()', (rule_id,))
                    sm.cursor.execute('INSERT INTO applied_defaults VALUES (?,?)', (rule_id, iso))
                    balance = sm.get_value_by_attrANDmonth(month, category)
                    sm.update_value_by_attrANDmonth(month, category, round(balance + rule['amount'], 2))
