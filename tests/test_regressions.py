"""Run with: python3 -m unittest discover -s tests -v.

Every test uses disposable databases; importing main.py is deliberately avoided.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime
from unittest.mock import patch

from flask import Flask, template_rendered
from werkzeug.security import check_password_hash, generate_password_hash

import init_app
import routes
from config.settings import MONTHS_INDEX, DEFAULT_VARIABILI, DEFAULT_FISSE
from db.sql_manager import SQLManager, generate_user_db_sql
from utils import get_color_for_attribute, parse_amount

ROOT = Path(__file__).resolve().parents[1]
CURRENT = '2026_NOVEMBRE'
FUTURE = '2027_GENNAIO'


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 11, 1, 12)


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.original_cwd = os.getcwd()
        self.temp = tempfile.TemporaryDirectory(prefix='expense-tests-')
        os.chdir(self.temp.name)
        self.addCleanup(self.cleanup)
        self.clock = patch.object(routes, 'datetime', FrozenDatetime)
        self.clock.start()
        init_app.init_app()
        self.app = Flask(__name__, root_path=str(ROOT))
        self.app.config.update(TESTING=True, SECRET_KEY='disposable-test-key')
        self.app.jinja_env.globals.update(
            zip=zip, get_color_for_attribute=get_color_for_attribute,
            MONTHS_INDEX=MONTHS_INDEX, DEFAULT_VARIABILI=DEFAULT_VARIABILI,
            DEFAULT_FISSE=DEFAULT_FISSE)
        routes.register_routes(self.app)
        self.client = self.app.test_client()
        self.uid = self.create_user('alice')
        self.sign_in()

    def cleanup(self):
        self.clock.stop()
        os.chdir(self.original_cwd)
        self.temp.cleanup()

    def create_user(self, username, role='basic'):
        path = f'data/user_data/{username}.db'
        with sqlite3.connect('data/users.db') as db:
            uid = db.execute(
                "INSERT INTO users (username,password_hash,db_path,role,custom_variabili,custom_fisse,"
                "security_question,security_answer_hash) VALUES (?,?,?,?,?,?,?,?)",
                (username, generate_password_hash('Original123'), path, role,
                 json.dumps(['food', 'extra']), json.dumps(['rent', 'bills']),
                 'Animale?', generate_password_hash('gatto'))).lastrowid
        with sqlite3.connect(path) as db:
            db.executescript(generate_user_db_sql(['food', 'extra'], ['rent', 'bills']))
        sm = SQLManager(path)
        try:
            for name in MONTHS_INDEX.values():
                sm.add_month_entry(f'2026_{name}')
        finally:
            sm.close()
        return uid

    def sign_in(self, username='alice', client=None, password='Original123'):
        return (client or self.client).post('/login', data={'username': username, 'password': password})

    def central(self, sql, params=()):
        with sqlite3.connect('data/users.db') as db:
            return db.execute(sql, params).fetchall()

    def balances(self, month=CURRENT, username='alice'):
        sm = SQLManager(f'data/user_data/{username}.db')
        try:
            return dict(zip(sm.get_column_names(), sm.get_data_by_month(month)))
        finally:
            sm.close()

    def entries(self, month=CURRENT):
        sm = SQLManager('data/user_data/alice.db')
        try:
            return sm.get_expenses_for_month(month)
        finally:
            sm.close()

    def add(self, attr='food', amount='10.23', month=CURRENT, client=None, **extra):
        data = {'action': 'add_all', 'month': month,
                'attribute[]': [attr], 'value[]': [amount], 'nota[]': ['Test']}
        data.update(extra)
        return (client or self.client).post('/add-expense', data=data)

    def remove(self, attr='food'):
        return self.client.post('/profile', data={'action': 'remove_attribute', 'attribute_name': attr})

    def verify_answer(self, client, username='alice'):
        return client.post('/forgot-password', data={
            'action': 'answer', 'username': username, 'answer': 'GATTO'})

    def reset(self, client, username='alice', password='Changed123'):
        return client.post('/forgot-password', data={
            'action': 'reset', 'username': username,
            'new_password': password, 'confirm_password': password})

    def password_matches(self, username, password):
        hashed = self.central('SELECT password_hash FROM users WHERE username=?', (username,))[0][0]
        return check_password_hash(hashed, password)

    def test_reset_requires_answer_even_when_reset_page_is_requested(self):
        anonymous = self.app.test_client()
        anonymous.get('/forgot-password?step=reset&username=alice')
        self.assertEqual(self.reset(anonymous).status_code, 302)
        self.assertTrue(self.password_matches('alice', 'Original123'))
        anonymous.post('/forgot-password', data={'action': 'answer', 'username': 'alice', 'answer': 'wrong'})
        self.reset(anonymous)
        self.assertTrue(self.password_matches('alice', 'Original123'))

    def test_reset_token_is_bound_to_user_and_expires(self):
        self.create_user('bob')
        anonymous = self.app.test_client()
        self.verify_answer(anonymous)
        self.reset(anonymous, 'bob')
        self.assertTrue(self.password_matches('bob', 'Original123'))
        self.verify_answer(anonymous)
        self.central('UPDATE password_resets SET expires_at=?', (time.time() - 1,))
        self.reset(anonymous)
        self.assertTrue(self.password_matches('alice', 'Original123'))

    def test_reset_token_is_single_use_including_replayed_cookie(self):
        anonymous = self.app.test_client()
        self.verify_answer(anonymous)
        cookie = anonymous.get_cookie('session').value
        self.reset(anonymous)
        self.assertTrue(self.password_matches('alice', 'Changed123'))
        replay = self.app.test_client()
        replay.set_cookie('session', cookie)
        self.reset(replay, password='Replay123')
        self.assertTrue(self.password_matches('alice', 'Changed123'))
        self.assertEqual(self.central('SELECT * FROM password_resets'), [])

    def test_reset_token_invalid_after_password_changed_elsewhere(self):
        anonymous = self.app.test_client()
        self.verify_answer(anonymous)
        self.central('UPDATE users SET password_hash=? WHERE id=?',
                     (generate_password_hash('Other123'), self.uid))
        self.reset(anonymous)
        self.assertTrue(self.password_matches('alice', 'Other123'))

    def test_signup_preserves_hash_without_password_in_cookie(self):
        client = self.app.test_client()
        client.post('/signup', data={'username': 'newuser', 'password': 'Secret123'})
        with client.session_transaction() as session:
            self.assertNotIn('signup_password', session)
            self.assertNotIn('Secret123', str(dict(session)))
        old_hash = self.central("SELECT password_hash FROM users WHERE username='newuser'")[0][0]
        response = client.post('/signup/configure', data={'variabili': ['food'], 'fisse': ['rent']})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.central("SELECT password_hash FROM users WHERE username='newuser'")[0][0], old_hash)
        self.assertTrue(self.password_matches('newuser', 'Secret123'))
        self.assertEqual(client.get('/add-expense').status_code, 200)

    def test_old_signup_password_is_removed_from_session(self):
        with self.client.session_transaction() as session:
            session['signup_password'] = 'oldsecret'
        self.client.get('/profile')
        with self.client.session_transaction() as session:
            self.assertNotIn('signup_password', session)

    def test_new_month_defaults_compute_totals_and_sync_cents(self):
        self.client.post('/profile', data={'action': 'set_default_fisse', 'default_rent': '123.45', 'default_bills': '0.67'})
        self.assertEqual(self.client.get('/add-expense?month='+FUTURE).status_code, 200)
        row = self.balances(FUTURE)
        self.assertEqual((row['uscite_fisse'], row['uscite_totali'], row['delta']), (124.12, 124.12, -124.12))
        self.assertEqual(sorted(e[4] for e in self.entries(FUTURE)), [0.67, 123.45])
        self.client.post('/profile', data={'action': 'set_default_fisse', 'default_rent': '125.55'})
        self.assertEqual(self.balances(FUTURE)['uscite_totali'], 125.55)
        self.assertEqual(len(self.entries(FUTURE)), 1)
        self.client.post('/profile', data={'action': 'set_default_fisse'})
        self.assertEqual(self.balances(FUTURE)['uscite_totali'], 0)
        self.assertEqual(self.entries(FUTURE), [])

    def test_system_unknown_and_inactive_categories_cannot_be_written(self):
        for action in ('add', 'add_all'):
            for attr in ('mese', 'uscite_variabili', 'uscite_fisse', 'uscite_totali', 'delta', 'missing'):
                with self.subTest(action=action, attr=attr):
                    self.add(attr, action=action, attribute=attr, value='999')
                    self.assertEqual(self.entries(), [])
                    self.assertEqual(self.balances()['delta'], 0)
        self.client.post('/profile', data={'action': 'add_attribute', 'attribute_name': 'cinema', 'attribute_type': 'variabile'})
        self.add('cinema', month='2026_GENNAIO')
        self.remove()
        self.add('food')
        self.assertEqual(self.entries(), [])
        self.assertEqual(self.balances()['food'], 0)

    def test_invalid_batch_is_rejected_without_partial_writes(self):
        for value in ('abc', 'NaN', 'Infinity', '-Infinity'):
            self.add(**{'attribute[]': ['food', 'extra'], 'value[]': ['1.23', value], 'nota[]': ['a', 'b']})
            self.assertEqual(self.entries(), [])
            self.assertEqual(self.balances()['uscite_totali'], 0)
        self.add(**{'attribute[]': ['food', 'extra'], 'value[]': ['1.23'], 'nota[]': ['a', 'b']})
        self.assertEqual(self.entries(), [])
        for month in ('2026_MISSING', 'bad_NOVEMBRE', '13'):
            self.assertEqual(self.add(month=month).status_code, 302)
            self.assertEqual(self.entries(), [])

    def test_month_number_is_derived_from_month_key(self):
        self.add(month_num='1')
        self.assertEqual(self.entries()[0][5], '11-2026')

    def test_removal_preserves_past_and_excludes_current_transactions(self):
        self.add(month='2026_OTTOBRE')
        self.add()
        current_id = self.entries()[0][0]
        self.remove()
        self.assertEqual(self.balances('2026_OTTOBRE')['food'], 10.23)
        self.assertEqual(self.balances()['food'], 0)
        self.assertEqual(self.entries()[0][7], 0)
        self.client.post('/edit-expense', data={'expense_id': current_id, 'nota': 'Changed', 'importo': '12.34'})
        self.assertEqual(self.balances()['uscite_totali'], 0)
        self.client.post('/delete-expense', data={'expense_id': current_id})
        self.assertEqual(self.balances()['uscite_totali'], 0)
        self.assertEqual(self.entries(), [])
        past_id = self.entries('2026_OTTOBRE')[0][0]
        self.client.post('/edit-expense', data={'expense_id': past_id, 'nota': 'Past', 'importo': '15.67'})
        self.assertEqual(self.balances('2026_OTTOBRE')['food'], 15.67)

    def test_reintegration_keeps_old_entries_excluded_and_uses_new_defaults(self):
        self.add('rent', '10.23')
        old_id = self.entries()[0][0]
        self.remove('rent')
        self.client.post('/profile', data={'action': 'reintegrate_attribute', 'attribute_name': 'rent'})
        self.add('rent', '4.56')
        self.client.post('/delete-expense', data={'expense_id': old_id})
        self.assertEqual(self.balances()['rent'], 4.56)
        self.assertEqual(self.balances()['uscite_totali'], 4.56)

    def test_comparison_keeps_month_positions_and_null_gaps(self):
        self.client.post('/profile', data={'action': 'add_attribute', 'attribute_name': 'cinema', 'attribute_type': 'variabile'})
        self.add('cinema', '3.45')
        self.add('food', '2.34', month='2026_OTTOBRE')
        self.remove('food')
        contexts = []
        def capture(sender, template, context, **extra):
            contexts.append(context)
        template_rendered.connect(capture, self.app)
        try:
            response = self.client.post('/data-analysis/comparison', data={
                'selected_months': ['2026_OTTOBRE', CURRENT, '2026_DICEMBRE']})
        finally:
            template_rendered.disconnect(capture, self.app)
        self.assertEqual(response.status_code, 200)
        rows = {r[0]: r[1:] for r in contexts[-1]['rows']}
        self.assertEqual(rows['cinema'][0], [None, 3.45, 0])
        self.assertEqual(rows['cinema'][1], 1.73)
        self.assertEqual(rows['food'][0], [2.34, None, None])
        self.assertEqual(rows['food'][1], 2.34)
        self.assertIn('food', contexts[-1]['user_variabili'])
        self.assertIn('null, 3.45, 0.0', response.get_data(as_text=True))
        self.assertIn('—', response.get_data(as_text=True))
        self.assertEqual(self.client.get('/data-analysis/tracking').status_code, 200)

    def test_roles_blocks_and_deletions_apply_to_existing_sessions(self):
        self.central("UPDATE users SET role='super_admin' WHERE id=?", (self.uid,))
        self.assertEqual(self.client.get('/admin/users').status_code, 200)
        self.central("UPDATE users SET role='basic' WHERE id=?", (self.uid,))
        self.assertEqual(self.client.get('/admin/users').status_code, 302)
        self.central('UPDATE users SET blocked=1 WHERE id=?', (self.uid,))
        self.assertEqual(self.add().status_code, 302)
        self.assertEqual(self.entries(), [])
        with self.client.session_transaction() as session:
            self.assertNotIn('user_id', session)
        self.central('UPDATE users SET blocked=0 WHERE id=?', (self.uid,))
        self.sign_in()
        self.central('DELETE FROM users WHERE id=?', (self.uid,))
        self.assertEqual(self.client.get('/profile').status_code, 302)
        with self.client.session_transaction() as session:
            self.assertNotIn('user_id', session)

    def test_blocked_groups_and_members_revoke_cross_user_access(self):
        bob = self.create_user('bob')
        self.central("UPDATE users SET role='admin' WHERE id=?", (self.uid,))
        self.central("INSERT INTO groups (name,created_by,blocked) VALUES ('home',?,0)", (self.uid,))
        self.central("INSERT INTO group_members (group_id,user_id,invited_by,status) VALUES (1,?,?,'accepted')", (bob,self.uid))
        self.assertEqual(self.client.get('/add-expense?target_user=bob').status_code, 200)
        self.central("UPDATE group_members SET status='blocked'")
        self.assertEqual(self.client.get('/add-expense?target_user=bob').status_code, 302)
        self.central("UPDATE group_members SET status='accepted'")
        self.central('UPDATE groups SET blocked=1')
        self.assertEqual(self.client.get('/add-expense?target_user=bob').status_code, 302)
        self.assertEqual(self.add(target_user='bob').status_code, 302)
        self.assertEqual(self.balances(username='bob')['uscite_totali'], 0)
        with self.app.test_request_context('/'):
            from flask import session
            session.update(user_id=self.uid, username='alice', role='admin')
            self.assertEqual(routes.get_visible_users(), ['alice'])
        self.central("UPDATE users SET role='super_admin' WHERE id=?", (self.uid,))
        self.assertEqual(self.client.post('/admin/groups/1', data={
            'action': 'invite', 'username': 'bob'}).status_code, 302)

    def test_cents_survive_insert_edit_delete_and_repeated_updates(self):
        self.add(amount='1.23')
        first_id = self.entries()[0][0]
        self.add('extra', '2.34')
        self.add('rent', '3.45')
        self.add('entrate', '10.01')
        row = self.balances()
        self.assertEqual((row['uscite_variabili'],row['uscite_fisse'],row['uscite_totali'],row['delta']), (3.57,3.45,7.02,2.99))
        self.client.post('/edit-expense', data={'expense_id': first_id, 'nota': 'Edited', 'importo': '1.28'})
        self.assertEqual(self.balances()['uscite_totali'], 7.07)
        self.client.post('/delete-expense', data={'expense_id': first_id})
        self.assertEqual(self.balances()['uscite_totali'], 5.79)
        self.add(**{'attribute[]':['food']*20, 'value[]':['0.01']*20, 'nota[]':['cent']*20})
        self.assertEqual(self.balances()['food'], 0.20)
        self.assertEqual(self.balances()['uscite_totali'], 5.99)
        self.assertEqual(parse_amount('1.005'), 1.01)
        self.assertIn('step="0.01"', self.client.get('/add-expense').get_data(as_text=True))

    def test_editing_future_default_preserves_manual_override(self):
        self.client.post('/profile', data={'action':'set_default_fisse', 'default_rent':'100.12'})
        self.client.get('/add-expense?month='+FUTURE)
        eid = self.entries(FUTURE)[0][0]
        self.client.post('/edit-expense', data={'expense_id':eid, 'nota':'Override', 'importo':'120.34'})
        self.client.get('/add-expense?month='+FUTURE)
        self.assertEqual(self.balances(FUTURE)['rent'], 120.34)
        self.assertEqual((self.entries(FUTURE)[0][4], self.entries(FUTURE)[0][6]), (120.34, 0))

    def test_legacy_trigger_migration_repairs_totals_and_preserves_appended_types(self):
        path = Path('data/user_data/legacy.db')
        with sqlite3.connect(path) as db:
            db.executescript((ROOT / 'db/init.sql').read_text())
            db.execute('ALTER TABLE spese_mensili ADD COLUMN cinema REAL DEFAULT 0')
            db.execute('DROP TRIGGER update_uscite_variabili')
            columns = DEFAULT_VARIABILI + ['cinema']
            delta = ' + '.join(f'(NEW."{c}" - OLD."{c}")' for c in columns)
            db.execute(f'CREATE TRIGGER update_uscite_variabili AFTER UPDATE OF {", ".join(columns)} ON spese_mensili BEGIN UPDATE spese_mensili SET uscite_variabili=ROUND(uscite_variabili+{delta},1) WHERE mese=OLD.mese; END')
            cols = [r[1] for r in db.execute('PRAGMA table_info(spese_mensili)')]
            values = [CURRENT] + [0]*(len(cols)-1)
            for name,value in [('entrate',200.01),('spesa',1.23),('mutuo',123.45),('cinema',2.34)]:
                values[cols.index(name)] = value
            db.execute(f'INSERT INTO spese_mensili VALUES ({",".join("?" for _ in cols)})', values)
            db.execute("INSERT INTO registro_spese(categoria,nota,importo,data) VALUES ('mutuo','Default',123.45,'11-2026')")
        for _ in range(2):
            sm = SQLManager(str(path))
            try:
                row = dict(zip(sm.get_column_names(), sm.get_data_by_month(CURRENT)))
                self.assertEqual((row['uscite_variabili'],row['uscite_fisse'],row['uscite_totali'],row['delta']), (3.57,123.45,127.02,72.99))
                self.assertEqual(sm.get_expenses_for_month(CURRENT)[0][6:], (1,1))
            finally:
                sm.close()

    def test_legacy_removed_transactions_are_backfilled_without_touching_past(self):
        self.add(month='2026_OTTOBRE')
        self.add()
        self.remove()
        # Simulate the old schema, in which no exclusion flag was persisted.
        with sqlite3.connect('data/user_data/alice.db') as db:
            db.execute('ALTER TABLE registro_spese DROP COLUMN affects_balance')
        self.client.get('/profile')
        self.assertEqual(self.entries()[0][7], 0)
        self.assertEqual(self.entries('2026_OTTOBRE')[0][7], 1)
        self.client.post('/delete-expense', data={'expense_id':self.entries()[0][0]})
        self.assertEqual(self.balances()['uscite_totali'], 0)

    def dashboard_context(self, month=CURRENT, action=None, target='alice', limit='5'):
        contexts = []
        def capture(sender, template, context, **extra):
            contexts.append(context)
        template_rendered.connect(capture, self.app)
        try:
            if action:
                response = self.client.post('/add-expense', data={
                    'action': action, 'month': month, 'target_user': target, 'recent_limit': limit})
            else:
                response = self.client.get('/add-expense', query_string={'month': month, 'target_user': target, 'recent_limit': limit})
        finally:
            template_rendered.disconnect(capture, self.app)
        self.assertEqual(response.status_code, 200)
        return contexts[-1], response.get_data(as_text=True)

    def test_dashboard_recent_five_excludes_income_removed_and_other_months(self):
        for i in range(12):
            self.add('food', str(i + 1))
        self.add('entrate', '100')
        self.add('extra', '3')
        self.remove('extra')
        self.add('food', '999', month='2026_OTTOBRE')
        context, html = self.dashboard_context()
        self.assertEqual([e['amount'] for e in context['recent_expenses']], list(range(12, 7, -1)))
        self.assertEqual(context['overview']['count'], 12)
        self.assertEqual(context['overview']['total'], 78)
        self.assertEqual(context['overview']['balance'], 22)
        self.assertEqual(context['overview']['previous_total'], 999)
        self.assertEqual(context['overview']['largest'], ('food', 78))
        self.assertEqual(len(context['category_history']['entrate']), 1)
        self.assertNotIn('extra', context['category_history'])
        self.assertIn('start_date=2026-11', html)

    def test_dashboard_empty_and_post_month_selection(self):
        context, html = self.dashboard_context('2026_GENNAIO', action='select_month')
        self.assertEqual(context['recent_expenses'], [])
        self.assertEqual(context['overview']['count'], 0)
        self.assertIsNone(context['overview']['largest'])
        self.assertIsNone(context['overview']['previous_total'])
        self.assertIn('Il mese comincia da qui', html)
        self.assertIn('Stai registrando in Gennaio 2026', html)

    def test_dashboard_defaults_notes_are_safe_and_accounts_are_isolated(self):
        self.client.post('/profile', data={'action':'set_default_fisse', 'default_rent':'123.45'})
        self.add('food', '2.34', month='2026_DICEMBRE', **{'nota[]':['<script>alert("x")</script>']})
        context, html = self.dashboard_context('2026_DICEMBRE')
        self.assertEqual(context['overview']['defaults'], 1)
        self.assertEqual(context['overview']['count'], 2)
        self.assertEqual(len(context['category_history']['rent']), 1)
        self.assertTrue(context['category_history']['rent'][0]['is_default'])
        self.assertNotIn('<script>alert("x")</script>', html)
        self.create_user('bob')
        self.central("UPDATE users SET role='super_admin' WHERE id=?", (self.uid,))
        context, html = self.dashboard_context('2026_DICEMBRE', target='bob')
        self.assertEqual(context['recent_expenses'], [])
        self.assertEqual(context['overview']['total'], 0)
        self.assertNotIn('alert', html)
        self.assertIn('name="target_user" value="bob"', html)

    def test_failed_migration_rolls_back_schema_changes(self):
        path = Path('data/user_data/broken.db')
        with sqlite3.connect(path) as db:
            db.executescript((ROOT / 'db/init.sql').read_text())
            db.execute('DROP TRIGGER update_uscite_fisse')
        with self.assertRaises(ValueError):
            SQLManager(str(path))
        with sqlite3.connect(path) as db:
            columns = [r[1] for r in db.execute('PRAGMA table_info(registro_spese)')]
            self.assertNotIn('affects_balance', columns)
            self.assertNotIn('is_default', columns)
            self.assertIsNotNone(db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='update_uscite_variabili'"
            ).fetchone())

    def test_storage_api_rejects_computed_column_writes(self):
        sm = SQLManager('data/user_data/alice.db')
        try:
            for attr in ('mese', 'uscite_variabili', 'uscite_fisse', 'uscite_totali', 'delta'):
                with self.subTest(attr=attr):
                    with self.assertRaises(ValueError):
                        sm.update_value_by_attrANDmonth(CURRENT, attr, 999)
                    with self.assertRaises(ValueError):
                        sm.insert_expense_in_registry(attr, 'Test', 999, '11-2026')
        finally:
            sm.close()

    def save_schedules(self, rules):
        data = {'action': 'set_default_fisse', 'schedule_form': '1'}
        for field in ('id', 'category', 'amount', 'note', 'start', 'end'):
            name = 'default_id' if field == 'id' else field
            data[name + '[]'] = [str(rule.get(field) or '') for rule in rules]
        return self.client.post('/profile', data=data)

    def schedules(self):
        return json.loads(self.central('SELECT custom_default_fisse FROM users WHERE id=?', (self.uid,))[0][0])['expenses']

    def test_multiple_schedules_current_month_and_repeated_save(self):
        self.add('rent', '7.50')
        self.save_schedules([dict(category='rent', amount=10.12, note='First', start='2026-11'),
                             dict(category='rent', amount=20.23, note='Second', start='2026-11')])
        self.assertEqual(self.balances()['rent'], 37.85)
        rules = self.schedules()
        for _ in range(2):
            self.save_schedules(rules)
            self.client.get('/add-expense')
        self.assertEqual(self.balances()['rent'], 37.85)
        self.assertEqual(len(self.entries()), 3)
        self.save_schedules(rules + [dict(category='rent', amount=1.01, note='Third', start='2026-11')])
        self.assertEqual(self.balances()['rent'], 38.86)
        self.assertEqual(len(self.entries()), 4)
        self.client.get('/add-expense?month=' + FUTURE)
        self.assertEqual(self.balances(FUTURE)['rent'], 31.36)

    def test_schedule_inclusive_end_and_future_start_across_year(self):
        self.save_schedules([dict(category='rent', amount=12.34, start='2026-12', end='2027-01'),
                             dict(category='rent', amount=5.67, start='2027-01')])
        self.assertEqual(self.balances()['rent'], 0)
        for month, expected in [('2026_DICEMBRE', 12.34), ('2027_GENNAIO',18.01), ('2027_FEBBRAIO',5.67)]:
            self.client.get('/add-expense?month=' + month)
            self.assertEqual(self.balances(month)['rent'], expected)
        html = self.client.get('/profile').get_data(as_text=True)
        self.assertIn('value="2026-12"', html)
        self.assertIn('value="2027-01"', html)
        self.assertIn('Senza scadenza', html)
        self.assertEqual(self.balances('2026_OTTOBRE')['rent'], 0)

    def test_legacy_defaults_and_new_same_category_are_not_duplicated(self):
        self.client.post('/profile', data={'action':'set_default_fisse', 'default_rent':'10.12', 'note_rent':'Legacy'})
        # A previously applied current-month legacy default has no schedule ID.
        sm = SQLManager('data/user_data/alice.db')
        sm.insert_expense_in_registry('rent', 'Legacy', 10.12, '11-2026', is_default=1)
        sm.update_value_by_attrANDmonth(CURRENT, 'rent', 10.12)
        sm.commit()
        sm.close()
        self.client.get('/add-expense?month=' + FUTURE)
        rules = [dict(id='legacy:rent', category='rent', amount=10.12, note='Legacy'),
                 dict(category='rent', amount=2.34, note='Added', start='2026-11')]
        self.save_schedules(rules)
        self.assertEqual(self.balances()['rent'], 12.46)
        self.assertEqual(self.balances(FUTURE)['rent'], 12.46)
        self.save_schedules(self.schedules())
        self.assertEqual(len(self.entries()), 2)
        self.assertEqual(len(self.entries(FUTURE)), 2)

    def test_schedule_changes_preserve_manual_balances_and_deleted_overrides(self):
        self.save_schedules([dict(category='rent',amount=10,start='2026-11'),
                             dict(category='rent',amount=20,start='2026-11')])
        rules = self.schedules()
        self.client.get('/add-expense?month=' + FUTURE)
        # A manual entry in the same category must coexist with managed defaults.
        self.add('rent', '3.45', month=FUTURE)
        entries = self.entries(FUTURE)
        first = next(e for e in entries if e[4] == 10)
        second = next(e for e in entries if e[4] == 20)
        self.client.post('/edit-expense', data={'expense_id':first[0], 'nota':'Override', 'importo':'12'})
        self.client.post('/delete-expense', data={'expense_id':second[0]})
        rules[0]['amount'], rules[1]['amount'] = 100, 200
        self.save_schedules(rules)
        self.client.get('/add-expense?month=' + FUTURE)
        self.assertEqual(self.balances(FUTURE)['rent'], 15.45)
        self.assertEqual(len(self.entries(FUTURE)), 2)
        # Updates apply to managed future rows; current-month charges stay as applied.
        self.client.get('/add-expense?month=2027_FEBBRAIO')
        self.assertEqual(self.balances('2027_FEBBRAIO')['rent'], 300)
        rules[0]['amount'] = 101.23
        self.save_schedules(rules)
        self.assertEqual(self.balances('2027_FEBBRAIO')['rent'], 301.23)
        self.assertEqual(self.balances()['rent'], 30)
        self.save_schedules([])
        self.assertEqual(self.balances('2027_FEBBRAIO')['rent'], 0)
        self.assertEqual(self.balances(FUTURE)['rent'], 15.45)

    def test_schedule_validation_is_atomic_and_ids_are_scoped_to_user(self):
        self.save_schedules([dict(category='rent', amount=10, start='2026-11')])
        original = self.schedules()
        for bad in [dict(category='food',amount=10,start='2026-11'),
                    dict(category='rent',amount=-1,start='2026-11'),
                    dict(category='rent',amount='NaN',start='2026-11'),
                    dict(category='rent',amount=10,start='2026-10'),
                    dict(category='rent',amount=10,start='2026-13'),
                    dict(category='rent',amount=10,start='2027-01',end='2026-12'),
                    dict(id='another-users-id',category='rent',amount=10,start='2026-11')]:
            self.save_schedules(original + [bad])
            self.assertEqual(self.schedules(), original)
            self.assertEqual(self.balances()['rent'], 10)
        self.save_schedules(original + original)
        self.assertEqual(self.schedules(), original)
        self.create_user('bob')
        self.assertEqual(self.balances(username='bob')['rent'], 0)

    def test_category_removal_clears_all_its_schedules(self):
        self.save_schedules([dict(category='rent',amount=10,start='2026-11'),
                             dict(category='rent',amount=20,start='2026-11'),
                             dict(category='bills',amount=3,start='2026-11')])
        self.remove('rent')
        self.assertEqual([r['category'] for r in self.schedules()], ['bills'])
        self.client.get('/add-expense?month=' + FUTURE)
        self.assertEqual(self.balances(FUTURE)['rent'], 0)
        self.assertEqual(self.balances(FUTURE)['bills'], 3)


    def test_calendar_rollover_does_not_repeat_preapplied_schedules(self):
        self.save_schedules([dict(category='rent',amount=10,start='2026-11',end='2026-12')])
        self.assertEqual(self.balances('2026_DICEMBRE')['rent'], 10)
        rules = self.schedules()
        with patch.object(routes, 'current_month_key', return_value='2026_DICEMBRE'):
            self.client.get('/add-expense?month=2026_DICEMBRE')
            self.save_schedules(rules)
            self.assertEqual(self.balances('2026_DICEMBRE')['rent'], 10)
            self.assertEqual(len(self.entries('2026_DICEMBRE')), 1)
            self.client.get('/add-expense?month=2027_GENNAIO')
            self.assertEqual(self.balances('2027_GENNAIO')['rent'], 0)
        # An expired legacy schedule can still be saved unchanged alongside new ones.
        self.central('UPDATE users SET custom_default_fisse=? WHERE id=?',
                     (json.dumps(dict(version=2, expenses=[dict(id='legacy:rent',category='rent',amount=10,note='',start=None,end='2026-11')])), self.uid))
        with patch.object(routes, 'current_month_key', return_value='2026_DICEMBRE'):
            rules = self.schedules()
            self.save_schedules(rules + [dict(category='bills',amount=5,start='2026-12')])
            self.assertEqual(len(self.schedules()), 2)
            self.assertEqual(self.balances('2026_DICEMBRE')['bills'], 5)


    def test_dashboard_yearly_balance_uses_selected_year_and_account(self):
        self.add('entrate', '1000')
        self.add('food', '10.12')
        self.add('food', '20.23', month='2026_OTTOBRE')
        self.add('food', '999', month='2027_GENNAIO')
        self.save_schedules([dict(category='rent',amount=5.45,start='2026-12')])
        context, _ = self.dashboard_context()
        self.assertEqual(context['annual']['entrate'], 1000)
        self.assertEqual(context['annual']['uscite_totali'], 35.8)
        self.assertEqual(context['annual']['delta'], 964.2)
        context, _ = self.dashboard_context('2027_GENNAIO')
        self.assertEqual(context['annual']['year'], 2027)
        self.assertEqual(context['annual']['uscite_totali'], 1004.45)
        self.create_user('bob')
        self.central("UPDATE users SET role='super_admin' WHERE id=?", (self.uid,))
        context, _ = self.dashboard_context(target='bob')
        self.assertEqual(context['annual']['delta'], 0)
        self.assertEqual(context['annual']['uscite_totali'], 0)

    def test_recent_expense_limits_preserve_month_and_safely_validate_input(self):
        for amount in range(1,13):
            self.add('food', str(amount))
        for limit, count in [('5',5),('10',10),('20',12),('50',12),('all',12),('bad',5),('-1',5)]:
            context, html = self.dashboard_context(limit=limit)
            self.assertEqual(len(context['recent_expenses']), count)
            self.assertEqual(context['recent_expenses'][0]['amount'], 12)
            self.assertIn('name="target_user" value="alice"', html)
            self.assertIn('name="month" value="2026_NOVEMBRE"', html)
        context, html = self.dashboard_context(action='select_month', limit='all')
        self.assertEqual(len(context['recent_expenses']), 12)
        response = self.add('food','13',recent_limit='10')
        self.assertIn('recent_limit=10', response.location)

    def test_combined_analysis_navigation_and_legacy_links(self):
        self.add('food','12.34')
        for path in ['/data-analysis','/data-analysis/comparison','/data-analysis/tracking']:
            html=self.client.get(path).get_data(as_text=True)
            self.assertIn('<h2>Data Analysis</h2>', html)
            self.assertIn('<summary>Confronto</summary>', html)
            self.assertIn('<summary>Tracciamento</summary>', html)
            self.assertIn('chart-tracking',html)
            self.assertIn('id="tracking-select-all-attributes"',html)
            self.assertIn('id="tracking-select-all-months"',html)
            self.assertIn('compare-table',html)
            self.assertIn('href="/history"',html)
            self.assertEqual(html.count('src="https://cdn.jsdelivr.net/npm/chart.js'),1)
            self.assertEqual(self.client.post(path,data={'selected_months':[CURRENT]}).status_code,200)
        html=self.client.get('/add-expense').get_data(as_text=True)
        nav=html.split('<div id="nav">')[1].split('<div id="content">')[0]
        for label in ['Dashboard','Data Analysis','History']:
            self.assertIn('>'+label+'</a>',nav)
        self.assertNotIn('>Analisi',nav)
        for path in ['/history','/data-analysis/history']:
            html=self.client.post(path,data={'selected_months':[CURRENT], 'start_date':'2026-11','end_date':'2026-11'}).get_data(as_text=True)
            self.assertIn('<h2>History</h2>',html)
            self.assertNotIn('id="select-all-months"',html)
            self.assertIn('id="select-all-attributes"',html)


if __name__ == '__main__':
    unittest.main()
