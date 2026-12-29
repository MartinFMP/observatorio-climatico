import unittest
from Chatbot.rain_queries import daily_rain_context

class DailyQueryTests(unittest.TestCase):
    def data(self):
        return {'generated_on':'2026-12-29','metadata':{'spatial_weights':{'PIURA':.7,'TUMBES':.3}},'rain_daily_observations':{'source':'SENAMHI','unit':'mm','stations':{'a':{'name':'A','department':'PIURA','region':'1'},'b':{'name':'B','department':'PIURA','region':'1'},'c':{'name':'C','department':'TUMBES','region':'1'}},'rows':[['a','2026-12-27',0,None],['b','2026-12-27',23.6,None],['a','2026-12-26',None,'trace'],['c','2026-12-26',5,None]]}}
    def query(self,text,names=None):
        return daily_rain_context(self.data(),text,{},names or [],[])
    def test_latest_scoped_day_and_zero(self):
        result=self.query('cuanto llovio en piura el ultimo dia',['PIURA'])
        self.assertEqual(result['end'],'2026-12-27')
        row=result['days'][0]['departments']['PIURA']
        self.assertEqual(row['mean_mm'],11.8)
        self.assertEqual(row['numeric_station_count'],2)
        self.assertEqual(row['minimum']['value_mm'],0)
    def test_exact_missing_not_nearest(self):
        row=self.query('lluvia 28/12/2026',['PIURA'])['days'][0]['departments']['PIURA']
        self.assertIsNone(row['mean_mm'])
    def test_trace_not_zero(self):
        row=self.query('lluvia 26 de diciembre de 2026',['PIURA'])['days'][0]['departments']['PIURA']
        self.assertIsNone(row['mean_mm'])
        self.assertEqual(row['trace_station_count'],1)
    def test_yesterday_uses_publication_day(self):
        self.assertEqual(self.query('cuanto llovio ayer',['PIURA'])['end'],'2026-12-28')
    def test_station_specific_latest(self):
        result=self.query('llovio estacion C ultimo dia')
        self.assertEqual(result['end'],'2026-12-26')
        self.assertEqual(result['selected_station_ids'],['c'])
    def test_window_and_incomplete_region(self):
        result=self.query('lluvia ultimos 2 dias',['PIURA'])
        self.assertEqual(len(result['days']),2)
        self.assertIsNone(result['days'][-1]['regions']['1']['mean_mm'])

class IntegrationTests(unittest.TestCase):
    def test_exact_question_enters_rain_and_contains_daily_answer(self):
        from test_chat_context import fixture
        from Chatbot.context import build_context
        data=fixture()
        data['rain_daily_observations']=DailyQueryTests().data()['rain_daily_observations']
        result=build_context(data,'cuanto llovio en piura el ultimo dia?',{'indicator':'atsm'})
        daily=result['rain']['daily_observations']
        self.assertEqual(daily['days'][0]['departments']['PIURA']['mean_mm'],11.8)
    def test_station_question_and_followup(self):
        from test_chat_context import fixture
        from Chatbot.context import build_context
        data=fixture()
        data['rain_daily_observations']=DailyQueryTests().data()['rain_daily_observations']
        self.assertIn('rain',build_context(data,'estacion C ultimo dia',{}))
        result=build_context(data,'y el dia 26?',{},history=[{'role':'user','content':'lluvia Piura ultimo dia'}])
        self.assertEqual(result['rain']['daily_observations']['end'],'2026-12-26')
    def test_complete_station_accumulations_do_not_impute_missing(self):
        result=DailyQueryTests().query('lluvia ultimos 2 dias',['PIURA'])
        self.assertIsNone(result['interval_departments']['PIURA']['mean_complete_station_accumulated_mm'])
        self.assertEqual(result['interval_departments']['PIURA']['maximum_observation']['value_mm'],23.6)
        self.assertEqual(result['interval_departments']['PIURA']['maximum_observation']['date'],'2026-12-27')

class TemporalTests(unittest.TestCase):
    def test_period_variants(self):
        query=DailyQueryTests().query
        for text,first,last in [('lluvia 2026-12-27','2026-12-27','2026-12-27'),('lluvia del 26 al 27 de diciembre de 2026','2026-12-26','2026-12-27'),('lluvia diciembre','2026-12-01','2026-12-27'),('lluvia anteayer','2026-12-27','2026-12-27'),('lluvia este mes','2026-12-01','2026-12-28')]:
            result=query(text,['PIURA'])
            self.assertEqual((result['start'],result['end']),(first,last))
        year=query('lluvia ano 2026',['PIURA'])
        self.assertEqual(len(year['department_series']['PIURA']['rows']),361)
        for text in ('ultimos 0 dias','ultimos 400 dias','del 27 al 26 de diciembre'):
            with self.assertRaises(ValueError): query(text,['PIURA'])
    def test_missing_snapshot_and_no_reports(self):
        self.assertIsNone(daily_rain_context({},'x',{},[],[]))
        data=DailyQueryTests().data()
        data['rain_daily_observations']['rows']=[]
        self.assertFalse(daily_rain_context(data,'x',{},[],[])['available'])

class ConversationAndCoverageTests(unittest.TestCase):
    def test_named_station_obeys_explicit_department(self):
        data=DailyQueryTests().data()
        data['rain_daily_observations']['stations']['c']['name']='A'
        result=daily_rain_context(data,'lluvia estacion A en Piura ultimo dia',{},['PIURA'],['1'])
        self.assertEqual(result['selected_station_ids'],['a'])
    def test_repeated_followup_retains_original_geography(self):
        from test_chat_context import fixture
        from Chatbot.context import build_context
        data=fixture(); data['rain_daily_observations']=DailyQueryTests().data()['rain_daily_observations']
        history=[{'role':'user','content':'lluvia Piura ultimo dia'},{'role':'assistant','content':'dato'},
                 {'role':'user','content':'y el dia 26?'},{'role':'assistant','content':'dato'}]
        result=build_context(data,'y el 27?',{},history=history)['rain']['daily_observations']
        self.assertEqual(result['end'],'2026-12-27')
        self.assertEqual(set(result['days'][0]['departments']),{'PIURA'})
    def test_accumulation_extrema_label_partial_coverage(self):
        result=DailyQueryTests().query('lluvia ultimos 2 dias',['PIURA'])
        summary=result['interval_departments']['PIURA']
        self.assertEqual(summary['maximum_observed_accumulation']['station_id'],'b')
        self.assertFalse(summary['maximum_observed_accumulation']['complete'])
        self.assertEqual(summary['maximum_observed_accumulation']['numeric_days'],1)
    def test_broad_context_preserves_summary_with_explicit_reduction(self):
        from Chatbot.context import fit_context
        context={'overview':{},'rain':{'daily_observations':{'days':[],
                 'department_series':{'all':{'rows':['x'*45000]}},'interval_departments':{'PIURA':{'complete_station_count':1}}}}}
        result=fit_context(context)
        self.assertTrue(result['rain']['daily_observations']['summary_only'])
        self.assertEqual(result['rain']['daily_observations']['interval_departments']['PIURA']['complete_station_count'],1)

class PublicationCalendarTests(unittest.TestCase):
    def test_current_month_uses_publication_calendar(self):
        data=DailyQueryTests().data(); data['generated_on']='2027-01-03'
        result=daily_rain_context(data,'cuanto llovio este mes',{},['PIURA'],[])
        self.assertEqual(result['start'],'2027-01-01')
        self.assertEqual(result['end'],'2027-01-02')
        self.assertTrue(all(day['departments']['PIURA']['mean_mm'] is None for day in result['days']))
    def test_common_year_wording_uses_calendar_year(self):
        result=DailyQueryTests().query('cuanto llovio en 2026',['PIURA'])
        self.assertEqual(result['start'],'2026-01-01')
        self.assertEqual(result['time_selection'],'calendar_year')
    def test_single_day_avoids_duplicate_station_accumulations(self):
        result=DailyQueryTests().query('Piura ultimo dia',['PIURA'])
        self.assertIsNone(result['interval_departments']['PIURA']['station_accumulations'])
        self.assertEqual(len(result['days'][0]['departments']['PIURA']['stations']),2)
    def test_two_date_comparison_preserves_requested_days(self):
        result=DailyQueryTests().query('compara 1 de enero de 2026 y 27 de diciembre de 2026',['PIURA'])
        self.assertEqual(result['time_selection'],'explicit_date_comparison')
        self.assertEqual([day['date'] for day in result['days']],['2026-01-01','2026-12-27'])
        self.assertEqual(result['interval_departments'],{})
        short=DailyQueryTests().query('compara 1 enero y 27 diciembre',['PIURA'])
        self.assertEqual([day['date'] for day in short['days']],['2026-01-01','2026-12-27'])

class RelativePeriodTests(unittest.TestCase):
    def test_publication_relative_years_and_month(self):
        from Chatbot.rain_queries import requested_period
        from datetime import date
        publication=date(2027,1,12); latest=date(2026,12,27)
        cases=[('este ano','2027-01-01','2027-01-11'),('ano actual','2027-01-01','2027-01-11'),
               ('ano pasado','2026-01-01','2026-12-31'),('mes pasado','2026-12-01','2026-12-31'),
               ('semana pasada','2027-01-04','2027-01-10'),('ultima semana','2026-12-21','2026-12-27'),
               ('del 1 al 27','2026-12-01','2026-12-27')]
        for text,start,end in cases:
            with self.subTest(text=text):
                first,last,anchor=requested_period(text,latest,publication)
                self.assertEqual((first.isoformat(),last.isoformat()),(start,end))
    def test_current_year_includes_explicit_missing_days(self):
        data=DailyQueryTests().data(); data['generated_on']='2027-01-03'
        result=daily_rain_context(data,'cuanto llovio este ano',{},['PIURA'],[])
        self.assertEqual(result['start'],'2027-01-01')
        self.assertEqual(result['end'],'2027-01-02')
        self.assertTrue(all(day['departments']['PIURA']['mean_mm'] is None for day in result['days']))
