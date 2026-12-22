import json
import tempfile
import time
import unittest
from copy import deepcopy
from contextlib import closing
from pathlib import Path
from io import BytesIO
from unittest.mock import patch, Mock
from types import SimpleNamespace
from pypdf import PdfReader
from calculations.transition import calculate, scenarios, example
from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services import transition_service as service
from services.transition_report import report_pdf
from services.billing_service import _save_subscription, billing_config, PRO_LOOKUP_KEY, create_checkout, BillingError, process_webhook, professional_price
from tests.test_billing_service import ENV, signed_payload


class TransitionMathTests(unittest.TestCase):
    def test_net_sale_bridge_and_remaining_budget(self):
        result = calculate(example())
        self.assertEqual(result['net_sale'],175000)
        self.assertEqual(result['overlap_days'],28)
        self.assertEqual(result['remaining_monthly'],1400)
        self.assertEqual(result['bridge_interest'],736.44)
        self.assertEqual(result['ending_cash'],58239.74)

    def test_deposit_is_counted_once_before_bridge_advance(self):
        raw=example();raw['cash']['value']=1000
        result=calculate(raw)
        self.assertLess(result['minimum_cash'],-3000)
        self.assertEqual(result['events'][1]['amount'],-5000)

    def test_no_bridge_exposes_gap_before_sale(self):
        raw=example(); raw['bridge']['value']=0; raw['bridge_fees']['value']=0
        result=calculate(raw)
        self.assertGreater(result['gap'],103000)
        self.assertGreater(result['ending_cash'],0)

    def test_same_day_purchase_precedes_sale(self):
        raw=example(); raw['sale_date']['value']=raw['purchase_date']['value']
        raw['bridge']['value']=0; raw['bridge_fees']['value']=0
        result=calculate(raw)
        self.assertEqual(result['gap'],113000)
        self.assertEqual(result['overlap_days'],0)

    def test_sale_first_does_not_charge_overlap(self):
        raw=example(); raw['sale_date']['value']='2027-01-20'
        raw['bridge']['value']=0; raw['bridge_fees']['value']=0
        result=calculate(raw)
        self.assertEqual(result['gap'],0)
        self.assertEqual(result['overlap_cost'],0)
        self.assertEqual(result['ending_cash'],62000)

    def test_missing_is_not_zero_and_confirmation_requires_source(self):
        raw=example(); raw['sale_fees']['status']='missing'
        self.assertTrue(calculate(raw)['incomplete'])
        self.assertIsNone(calculate(raw)['gap'])
        raw=example(); raw['sale_price'].update(status='confirmed',source='')
        with self.assertRaises(ValueError): calculate(raw)

    def test_reject_bad_numbers_and_dates(self):
        for value in ('NaN','Infinity',-1,None):
            raw=example();raw['cash']['value']=value
            with self.assertRaises(ValueError):calculate(raw)
        raw=example();raw['sale_date']['value']='2026-01-01'
        with self.assertRaises(ValueError):calculate(raw)

    def test_stress_scenarios_increase_cost_and_keep_input_unchanged(self):
        raw=example();before=deepcopy(raw);rows=scenarios(raw)
        self.assertEqual(raw,before)
        self.assertEqual(len(rows),6)
        self.assertLess(rows[3][1]['ending_cash'],rows[1][1]['ending_cash'])
        self.assertGreater(rows[3][1]['gap'],0)
        self.assertEqual(rows[4][1]['net_sale'],130000)

    def test_report_has_sources_scenarios_and_no_private_owner(self):
        pdf=report_pdf('Repère <privé>',example())
        text=' '.join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)
        self.assertIn('Repère <privé>',text)
        self.assertIn('90 jours',text)
        self.assertIn('Source',text)
        self.assertIn('contactcenlio@gmail.com',text)
        self.assertNotIn('loic',text.lower())


class TransitionAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=Path(self.temp.name)/'pro.db'
        initialize_database(self.db)
        for i in (1,2):create_user(f'Compte{i}',f'{i}@example.test','test-password-123',self.db)
        self.now=int(time.time())
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("INSERT INTO billing_accounts(user_id,customer_id,mode,status,access_until,period_start,purchased_offer) VALUES(1,'cus_pro','test','active',?,?,'professional')",(self.now+10000,self.now-1000))
        self.env=patch.dict('os.environ',{'IMMORADAR_BILLING_MODE':'test'});self.env.start()

    def tearDown(self):
        self.env.stop();self.temp.cleanup()

    def test_quota_updates_deletion_and_ownership(self):
        ids=[service.save(1,self.db,str(i),example()) for i in range(5)]
        self.assertEqual(service.allowance(1,self.db),0)
        service.save(1,self.db,'Updated',example(),ids[0],expected_version=1)
        with self.assertRaises(ValueError):service.save(1,self.db,'Stale',example(),ids[0],expected_version=1)
        with self.assertRaises(PermissionError):service.save(1,self.db,'Six',example())
        self.assertEqual(service.dossiers(2,self.db),[])
        self.assertFalse(service.delete(2,self.db,ids[0]))
        self.assertTrue(service.delete(1,self.db,ids[0]))
        with self.assertRaises(PermissionError):service.save(1,self.db,'Still six',example())

    def test_legacy_and_expired_plans_cannot_create_but_can_read(self):
        service.save(1,self.db,'Preserved',example())
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("UPDATE billing_accounts SET access_until=? WHERE user_id=1",(self.now-1,))
        self.assertEqual(len(service.dossiers(1,self.db)),1)
        with self.assertRaises(PermissionError):service.save(1,self.db,'Denied',example())
        with self.assertRaises(PermissionError):service.save(2,self.db,'Free',example())

    def test_billing_period_renews_five_slots(self):
        service.save(1,self.db,'Previous period',example())
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute('UPDATE transition_dossiers SET created_at=?',(self.now-100,))
            db.execute('UPDATE billing_accounts SET period_start=?',(self.now-50,))
        self.assertEqual(service.allowance(1,self.db),5)

    def test_verified_subscription_maps_only_exact_pro_offer(self):
        price={'id':'price_pro','lookup_key':PRO_LOOKUP_KEY,'unit_amount':19900,'currency':'cad','recurring':{'interval':'month','interval_count':1}}
        subscription={'id':'sub_pro','customer':'cus_pro','livemode':False,'status':'active','metadata':{'immoradar_user_id':'1','cenlio_offer':'professional'},'latest_invoice':{'status':'paid','livemode':False,'customer':'cus_pro'},'items':{'data':[{'price':price,'quantity':1,'current_period_start':self.now-20,'current_period_end':self.now+2000}]}}
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            _save_subscription(db,subscription,billing_config(ENV))
        self.assertEqual(service.allowance(1,self.db),5)
        subscription['latest_invoice']['status']='open'
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            _save_subscription(db,subscription,billing_config(ENV))
        with self.assertRaises(PermissionError):service.allowance(1,self.db)
        subscription['latest_invoice']['status']='paid'
        price['unit_amount']=1499
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            _save_subscription(db,subscription,billing_config(ENV))
        with self.assertRaises(PermissionError):service.allowance(1,self.db)

    def test_verified_annual_subscription_maps_only_exact_pro_offer(self):
        price={'id':'price_pro','lookup_key':PRO_LOOKUP_KEY,'unit_amount':199900,'currency':'cad','recurring':{'interval':'year','interval_count':1}}
        subscription={'id':'sub_pro','customer':'cus_pro','livemode':False,'status':'active','metadata':{'immoradar_user_id':'1','cenlio_offer':'professional','cenlio_interval':'year'},'latest_invoice':{'status':'paid','livemode':False,'customer':'cus_pro'},'items':{'data':[{'price':price,'quantity':1,'current_period_start':self.now-20,'current_period_end':self.now+2000}]}}
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("INSERT OR IGNORE INTO annual_professional_prices VALUES('price_pro','test',?)",(self.now,))
            _save_subscription(db,subscription,billing_config(ENV))
        self.assertEqual(service.allowance(1,self.db),5)
        from services.dossier_ai_service import access_state
        self.assertEqual(access_state(1,self.db),'paid')
        subscription['latest_invoice']['status']='open'
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("INSERT OR IGNORE INTO annual_professional_prices VALUES('price_pro','test',?)",(self.now,))
            _save_subscription(db,subscription,billing_config(ENV))
        with self.assertRaises(PermissionError):service.allowance(1,self.db)
        subscription['latest_invoice']['status']='paid'
        price['unit_amount']=1499
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("INSERT OR IGNORE INTO annual_professional_prices VALUES('price_pro','test',?)",(self.now,))
            _save_subscription(db,subscription,billing_config(ENV))
        with self.assertRaises(PermissionError):service.allowance(1,self.db)

    def test_professional_checkout_uses_exact_price_and_no_affiliate(self):
        price={'id':'price_pro','lookup_key':PRO_LOOKUP_KEY,'unit_amount':19900,'currency':'cad','recurring':{'interval':'month','interval_count':1},'active':True,'livemode':False,'type':'recurring'}
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("INSERT INTO professional_prices VALUES('price_pro','test',?)",(self.now,))
        sessions=SimpleNamespace(create=Mock(return_value={'id':'cs_pro','url':'https://checkout.stripe.com/pro','line_items':{'data':[{'quantity':1,'price':price}]}}))
        client=SimpleNamespace(v1=SimpleNamespace(prices=SimpleNamespace(list=Mock(return_value={'data':[price]}),retrieve=Mock(return_value=price)),customers=SimpleNamespace(create=Mock(return_value={'id':'cus_2'})),subscriptions=SimpleNamespace(list=Mock(return_value={'data':[],'has_more':False})),checkout=SimpleNamespace(sessions=sessions)))
        url=create_checkout(2,self.db,ENV,client,offer='professional')
        payload=sessions.create.call_args.args[0]
        self.assertIn('checkout.stripe.com',url)
        self.assertEqual(payload['line_items'][0]['price_data']['unit_amount'],19900)
        self.assertEqual(payload['line_items'][0]['price_data']['recurring'],{'interval':'month'})
        self.assertEqual(payload['metadata'],{'cenlio_offer':'professional'})
        self.assertNotIn('payment_method_types',payload)
        self.assertIn('pros=1',payload['success_url'])
        price['unit_amount']=100
        with self.assertRaises(BillingError):create_checkout(2,self.db,ENV,client,offer='professional')

    def test_annual_checkout_uses_exact_price_and_no_affiliate(self):
        price={'id':'price_pro','lookup_key':PRO_LOOKUP_KEY,'unit_amount':199900,'currency':'cad','recurring':{'interval':'year','interval_count':1},'active':True,'livemode':False,'type':'recurring'}
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("INSERT INTO annual_professional_prices VALUES('price_pro','test',?)",(self.now,))
        sessions=SimpleNamespace(create=Mock(return_value={'id':'cs_pro','url':'https://checkout.stripe.com/pro','line_items':{'data':[{'quantity':1,'price':price}]}}))
        client=SimpleNamespace(v1=SimpleNamespace(prices=SimpleNamespace(list=Mock(return_value={'data':[price]}),retrieve=Mock(return_value=price)),customers=SimpleNamespace(create=Mock(return_value={'id':'cus_2'})),subscriptions=SimpleNamespace(list=Mock(return_value={'data':[],'has_more':False})),checkout=SimpleNamespace(sessions=sessions)))
        url=create_checkout(2,self.db,ENV,client,offer='professional_annual')
        payload=sessions.create.call_args.args[0]
        self.assertIn('checkout.stripe.com',url)
        self.assertEqual(payload['line_items'][0]['price_data']['unit_amount'],199900)
        self.assertEqual(payload['line_items'][0]['price_data']['recurring'],{'interval':'year'})
        self.assertEqual(payload['metadata'],{'cenlio_offer':'professional','cenlio_interval':'year'})
        self.assertNotIn('payment_method_types',payload)
        self.assertIn('pros=1',payload['success_url'])
        price['unit_amount']=100
        with self.assertRaises(BillingError):create_checkout(2,self.db,ENV,client,offer='professional_annual')

    def test_catalog_preflight_expires_unpaid_session_and_cleans_customer(self):
        price={'id':'price_inline','unit_amount':19900,'currency':'cad','recurring':{'interval':'month','interval_count':1},'active':False,'livemode':False}
        customer=SimpleNamespace(create=Mock(return_value={'id':'cus_probe'}),delete=Mock(return_value={}))
        sessions=SimpleNamespace(create=Mock(return_value={'id':'cs_probe','line_items':{'data':[{'price':price,'quantity':1}]}}),expire=Mock(return_value={}))
        client=SimpleNamespace(v1=SimpleNamespace(customers=customer,checkout=SimpleNamespace(sessions=sessions),prices=SimpleNamespace(retrieve=Mock(return_value=price))))
        result=professional_price(billing_config(ENV),client,self.db)
        self.assertEqual(result['id'],'price_inline')
        sessions.expire.assert_called_once_with('cs_probe')
        customer.delete.assert_called_once_with('cus_probe')
        professional_price(billing_config(ENV),client,self.db)
        sessions.create.assert_called_once()

    def test_webhooks_verify_pro_subscription_and_revoke_expired_rights(self):
        price={'id':'price_pro','lookup_key':PRO_LOOKUP_KEY,'unit_amount':19900,'currency':'cad','recurring':{'interval':'month','interval_count':1}}
        subscription={'id':'sub_pro','customer':'cus_pro','livemode':False,'status':'active','metadata':{'immoradar_user_id':'1','cenlio_offer':'professional'},'latest_invoice':{'status':'paid','livemode':False,'customer':'cus_pro'},'items':{'data':[{'price':price,'quantity':1,'current_period_start':self.now-20,'current_period_end':self.now+2000}]}}
        client=SimpleNamespace(v1=SimpleNamespace(subscriptions=SimpleNamespace(retrieve=Mock(return_value=subscription))))
        payload,signature=signed_payload('invoice.paid',{'id':'in_pro','subscription':'sub_pro'},event_id='evt_pro_paid')
        self.assertEqual(process_webhook(payload,signature,self.db,ENV,client),'processed')
        self.assertEqual(service.allowance(1,self.db),5)
        self.assertEqual(process_webhook(payload,signature,self.db,ENV,client),'duplicate')
        subscription['status']='canceled'
        payload,signature=signed_payload('customer.subscription.deleted',subscription,event_id='evt_pro_cancel')
        process_webhook(payload,signature,self.db,ENV,client)
        with self.assertRaises(PermissionError):service.allowance(1,self.db)

    def test_public_preview_and_private_workspace_render(self):
        from streamlit.testing.v1 import AppTest
        script = f"from pathlib import Path\nimport components.transition as page\npage.DATABASE_PATH=Path({str(self.db)!r})\npage.is_authenticated=lambda:False\npage.show_transition()"
        app=AppTest.from_string(script).run(timeout=30)
        self.assertEqual(list(app.exception),[])
        self.assertTrue(any('199' in value.value for value in app.subheader))
        script = f"from pathlib import Path\nimport components.transition as page\npage.DATABASE_PATH=Path({str(self.db)!r})\npage.is_authenticated=lambda:True\npage.current_user=lambda:{{'id':1}}\npage.show_transition()"
        app=AppTest.from_string(script).run(timeout=30)
        self.assertEqual(list(app.exception),[])
        self.assertTrue(any('Repère du dossier' == value.label for value in app.text_input))
        identifier=service.save(1,self.db,'Dossier test interface',example())
        app.run(timeout=30)
        app.selectbox(key='transition_selected_1').set_value(identifier).run(timeout=30)
        self.assertEqual(list(app.exception),[])
        next(value for value in app.text_input if value.label=='Repère du dossier').set_value('Dossier mis à jour')
        next(value for value in app.checkbox if value.label.startswith('Je suis autorisé à traiter ces renseignements')).set_value(True)
        next(value for value in app.button if value.label=='Enregistrer et préparer le rapport').click().run(timeout=30)
        self.assertEqual(list(app.exception),[])
        saved=service.dossiers(1,self.db)[0]
        self.assertEqual(saved['label'],'Dossier mis à jour')
        self.assertEqual(saved['version'],2)


if __name__=='__main__':unittest.main()
