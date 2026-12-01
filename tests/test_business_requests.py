import json
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from datetime import date, timedelta
from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services.business_service import submit_request, requests_for, withdraw_request, review_request
from services.privacy_service import export_user_data, delete_account


class BusinessRequestsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name)/'business.db'
        initialize_database(self.db)
        for name in ('first','second','admin'):
            create_user(name,name+'@example.test','test-password-123',self.db)
        with closing(SQLiteRepository(self.db)._connect()) as db, db:
            db.execute("UPDATE users SET role='admin' WHERE id=3")

    def tearDown(self):
        self.temp.cleanup()

    def submit(self, actor=1, need='Compare mortgage offers', consent=True):
        return submit_request(actor,self.db,'team','Example Co','Quebec',3,need,consent)

    def test_consent_validation_and_deduplication(self):
        with self.assertRaises(ValueError): self.submit(consent=False)
        with self.assertRaises(ValueError): self.submit(need='')
        with self.assertRaises(PermissionError): self.submit(actor=999)
        first=self.submit()
        self.assertEqual(first,self.submit())
        for i in range(2): self.submit(need=str(i))
        with self.assertRaises(ValueError): self.submit(need='fourth')

    def test_customer_isolation_and_admin_role_checked_in_database(self):
        key=self.submit()
        self.assertEqual(requests_for(2,self.db),[])
        with self.assertRaises(PermissionError): requests_for(1,self.db,admin=True)
        with self.assertRaises(ValueError): withdraw_request(2,self.db,key)
        self.assertEqual(requests_for(3,self.db,admin=True)[0]['contact_email'],'first@example.test')
        self.assertNotIn('contact_email',requests_for(1,self.db)[0])

    def test_quote_visible_only_to_owner_without_payment_or_entitlement(self):
        key=self.submit()
        until=(date.today()+timedelta(days=7)).isoformat()
        with self.assertRaises(PermissionError): review_request(1,self.db,key,'quoted',50000,'once','Custom setup',until)
        review_request(3,self.db,key,'quoted',50000,'once','Custom setup',until)
        self.assertEqual(requests_for(1,self.db)[0]['quote_cents'],50000)
        self.assertEqual(requests_for(2,self.db),[])
        with closing(SQLiteRepository(self.db)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM billing_accounts').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT plan FROM users WHERE id=1').fetchone()[0],'free')

    def test_invalid_and_expired_quotes_rejected_and_withdrawal_is_final(self):
        key=self.submit()
        for amount,until in [(0,date.today().isoformat()),(500,'2000-01-01'),(500,None)]:
            with self.assertRaises(ValueError): review_request(3,self.db,key,'quoted',amount,'once','Offer',until)
        withdraw_request(1,self.db,key)
        with self.assertRaises(ValueError): review_request(3,self.db,key,'reviewing')

    def test_export_and_account_deletion_include_business_request(self):
        self.submit()
        self.assertEqual(len(json.loads(export_user_data(1,self.db))['business_requests']),1)
        self.assertEqual(json.loads(export_user_data(2,self.db))['business_requests'],[])
        self.assertTrue(delete_account(1,self.db))
        self.assertEqual(requests_for(3,self.db,admin=True),[])

    def test_customer_form_and_admin_quote_form_render_and_submit(self):
        from streamlit.testing.v1 import AppTest
        source = '''
from unittest.mock import patch
from components.professionals import show_professionals
with patch('components.professionals.DATABASE_PATH', DB), patch('components.professionals.is_authenticated', return_value=True), patch('components.professionals.current_user', return_value={'id':1}):
    show_professionals()
'''.replace('DB', repr(str(self.db)))
        app=AppTest.from_string(source).run(timeout=20)
        self.assertFalse(app.exception)
        app.text_input[0].set_value('Example Co')
        app.text_input[1].set_value('Quebec')
        app.text_area[0].set_value('A team of three needs comparisons')
        app.checkbox[0].check()
        next(b for b in app.button if b.label=='Transmettre ma demande de devis').click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.success)
        self.assertEqual(len(requests_for(1,self.db)),1)
        source='''
from unittest.mock import patch
from components.professionals import show_business_admin
with patch('components.professionals.DATABASE_PATH', DB):
    show_business_admin(3)
'''.replace('DB',repr(str(self.db)))
        admin=AppTest.from_string(source).run(timeout=20)
        self.assertFalse(admin.exception)
        admin.selectbox[0].set_value('quoted')
        admin.number_input[0].set_value(500.)
        admin.text_area[0].set_value('One custom setup, terms to finalize before service')
        admin.checkbox[0].check()
        admin.button[0].click().run()
        self.assertFalse(admin.exception)
        self.assertEqual(requests_for(1,self.db)[0]['quote_cents'],50000)
