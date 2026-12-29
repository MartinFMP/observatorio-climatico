"""Ground the assistant in the HTML snapshot, with the chart's aggregation rules."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from Chatbot.context import Snapshot, build_context, merge_stations, rain_periods, rain_summary


def fixture():
    station = {'station_id': 'a', 'department': 'PIURA', 'rain': 2,
               'baseline': 3, 'day_count': 7, 'through': '2026-12-27'}
    return {'generated_at': '2026-12-28T09:09:04-05:00', 'generated_on': '2026-12-28',
            'months': ['Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'],
            'regions': [{'id': '1', 'name': 'Costa norte'}],
            'departments': [{'name': 'PIURA', 'region': '1'}],
            'metadata': {'station_comparison': {'baseline': 'PISCO 1981-2025'}},
            'rain_current': {'latest_date': '2026-12-27', 'departments': {}, 'regions': {}},
            'rain_weekly': {'periods': [{'start': '2026-12-21', 'end': '2026-12-27', 'kind': 'week'}],
                            'period_departments': {'PIURA': [{'station_values': [station]}]},
                            'period_regions': {'1': [{'station_values': [station]}]}},
            'caudales': {'source_url': 'https://www.senamhi.gob.pe/', 'stations': [
                {'id': 'piura', 'river': 'Piura', 'flow': 100, 'red_threshold': 200,
                 'percent': 50, 'observed_at': '2026-12-28', 'status': 'available'}],
                'geography': {'secret': 'NO_GEOMETRY'}},
            'coastal_imarpe': {'stations': [{'id': 'paita', 'name': 'Paita',
                'latest': {'date': '2026-12-23', 'anomaly': 2}, 'series': []}]},
            'subsurface': {'layers': {'0-50': {'latest_month': '2026-11',
                'rows': [{'month': '2026-11', 'value': 2}], 'depth': '0-50 m'}},
                'animation': {'frames': [{'image_data_url': 'data:image/png;base64,SECRET'}]}}}


class ContextTests(unittest.TestCase):
    @staticmethod
    def actual_data():
        return Snapshot(Path(__file__).resolve().parents[1] / 'index.html').load()

    @staticmethod
    def default_filters():
        return {'indicator': 'rain', 'oceanIndex': 'nino12', 'region': '1', 'department': 'all',
                'subsurfaceIndex': 'nino12', 'subsurfaceDepth': '0-50', 'caudalesMapRegion': 'norte',
                'riverDepartment': 'all', 'riverRiver': 'all', 'riverStation': 'all'}

    def test_extracts_only_literal_json_and_reloads_after_file_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'index.html'
            path.write_text('<script>window.DATA=' + json.dumps(fixture()) + ';evil()</script>', encoding='utf-8')
            source = Snapshot(path)
            self.assertEqual(source.load()['generated_on'], '2026-12-28')
            changed = {**fixture(), 'generated_on': '2026-12-29'}
            path.write_text('<script>window.DATA=' + json.dumps(changed) + ';', encoding='utf-8')
            self.assertEqual(source.load()['generated_on'], '2026-12-29')

    def test_negative_station_anomalies_net_before_zero_bound(self):
        cells = [{'department': 'PIURA', 'rain': 10, 'baseline': 1, 'day_count': 1},
                 {'department': 'PIURA', 'rain': 0, 'baseline': 12, 'day_count': 1}]
        result = rain_summary(cells, 'rain')
        self.assertEqual(result['signed_mean'], -1.5)
        self.assertEqual(result['displayed_value'], 0)
        self.assertEqual(result['minimum'], -12)
        self.assertEqual(result['maximum'], 9)
        self.assertEqual(rain_summary(cells, 'drought')['signed_mean'], 1.5)

    def test_regional_weights_average_departments_not_all_stations(self):
        a = {'department': 'PIURA', 'rain': 10, 'baseline': 0, 'day_count': 1, 'department_weight': .8}
        b = {'department': 'TUMBES', 'rain': 0, 'baseline': 10, 'day_count': 1, 'department_weight': .2}
        self.assertAlmostEqual(rain_summary([a, b, b], 'rain')['signed_mean'], 6)

    def test_weeks_merge_by_station_observed_days_before_netting(self):
        a = {'station_id': 'a', 'department': 'PIURA', 'rain': 10, 'baseline': 2, 'day_count': 2}
        b = {**a, 'rain': 0, 'day_count': 6}
        merged = merge_stations([{'station_values': [a]}, {'station_values': [b]}])
        self.assertEqual(merged[0]['rain'], 2.5)
        self.assertEqual(merged[0]['day_count'], 8)
        self.assertEqual(rain_summary(merged, 'rain')['displayed_value'], .5)

    def test_missing_and_non_numeric_stations_are_not_zero(self):
        self.assertIsNone(rain_summary([{'rain': None, 'baseline': 0, 'day_count': 1}], 'rain')['signed_mean'])

    def test_compact_context_does_not_include_images_geometry_or_local_paths(self):
        d = fixture()
        d['metadata']['local'] = r'C:\private\secret.json'
        context = build_context(d, 'Como esta Paita?', {'indicator': 'atsm', 'oceanIndex': 'paita'})
        serialized = json.dumps(context, ensure_ascii=False)
        self.assertNotIn('base64', serialized)
        self.assertNotIn('NO_GEOMETRY', serialized)
        self.assertNotIn('private', serialized)
        self.assertEqual(context['generated_at'], d['generated_at'])

    def test_context_reproduces_last_combined_rain_interval(self):
        context = build_context(fixture(), 'lluvias Piura', {'indicator': 'rain', 'department': 'PIURA', 'region': '1'})
        last = context['rain']['departments']['PIURA']['table_periods'][-1]
        self.assertEqual(last['start'], '2026-12-21')
        self.assertEqual(last['summary']['displayed_value'], 0)
        self.assertEqual(last['summary']['signed_mean'], -1)

    def test_subsurface_never_invents_open_month(self):
        context = build_context(fixture(), 'subsuperficial', {'indicator': 'subsurface', 'subsurfaceDepth': '0-50'})
        self.assertEqual(context['subsurface']['layers']['0-50']['latest_month'], '2026-11')
        self.assertEqual(len(context['subsurface']['layers']['0-50']['rows']), 1)

    def test_explicit_river_question_overrides_active_rain_view_and_includes_levels(self):
        data = fixture()
        level = {'value': 2.87, 'unit': 'm', 'red_threshold': 3.7, 'percent': 77.5676,
                 'observed_at': '2026-12-28T06:00:00-05:00'}
        data['caudales']['stations'] = [{'id': 'la-leche', 'flow': None,
            'level': level, 'status': 'level_available', 'measurement_label': 'Nivel'}]
        context = build_context(data, '¿Qué río está cerca de su capacidad?', {'indicator': 'rain'})
        self.assertNotIn('rain', context)
        self.assertEqual(context['overview']['caudales']['stations'][0]['level'], level)

    def test_periodo_is_not_misclassified_as_rio(self):
        context = build_context(fixture(), 'Explica el último período de lluvias', {'indicator': 'rain'})
        self.assertIn('rain', context)

    def test_current_html_common_questions_fit_bounded_context(self):
        root = Path(__file__).resolve().parents[1]
        data = Snapshot(root / 'index.html').load()
        filters = {'indicator': 'rain', 'region': '1', 'department': 'all'}
        for message in ['¿Qué río está más cerca de su capacidad?', '¿Cómo están las lluvias en la costa norte?']:
            with self.subTest(message=message):
                context = build_context(data, message, filters)
                self.assertLess(len(json.dumps(context, ensure_ascii=False)), 40000)

    def test_explicit_paita_overrides_hidden_ocean_filter_and_comparison_keeps_both(self):
        data = Snapshot(Path(__file__).resolve().parents[1] / 'index.html').load()
        filters = {'indicator': 'rain', 'oceanIndex': 'nino12', 'region': '1', 'department': 'all',
                   'subsurfaceIndex': 'nino12', 'subsurfaceDepth': '0-50', 'caudalesMapRegion': 'norte',
                   'riverDepartment': 'all', 'riverRiver': 'all', 'riverStation': 'all'}
        context = build_context(data, '¿Qué dato tiene Paita?', filters)
        self.assertEqual(set(context['ocean']), {'paita'})
        comparison = build_context(data, 'Compara Paita con Niño 1+2', filters)
        self.assertEqual(set(comparison['ocean']), {'paita', 'nino12'})
        self.assertLess(len(json.dumps(comparison, ensure_ascii=False)), 40000)
        current_comparison = build_context(data, 'Compara Paita con Niño 1+2 en ' + data['generated_on'][:4], filters)
        self.assertEqual(set(current_comparison['ocean']), {'paita', 'nino12'})
        self.assertNotIn('calendar', current_comparison['ocean']['paita'])

    def test_question_retrieves_cusco_even_when_page_is_costa_norte(self):
        data = self.actual_data()
        context = build_context(data, '¿Cómo están las lluvias en Cusco?', self.default_filters())
        self.assertEqual(set(context['rain']['departments']), {'CUSCO'})
        self.assertEqual(set(context['rain']['regions']), {'5'})

    def test_explicit_region_overrides_every_geographic_filter(self):
        context = build_context(self.actual_data(), 'Lluvias en la costa sur', self.default_filters())
        self.assertEqual(set(context['rain']['departments']), {'AREQUIPA', 'MOQUEGUA', 'TACNA'})
        self.assertEqual(set(context['rain']['regions']), {'3'})

    def test_multitopic_paita_and_piura_rain_have_both_authoritative_series(self):
        context = build_context(self.actual_data(), 'Compara ATSM de Paita con las lluvias de Piura', self.default_filters())
        self.assertIn('paita', context['ocean'])
        self.assertEqual(set(context['rain']['departments']), {'PIURA'})
        self.assertLess(len(json.dumps(context, ensure_ascii=False)), 40000)

    def test_multitopic_river_and_ocean_includes_water_level(self):
        context = build_context(self.actual_data(), 'La Leche y ATSM de Paita', self.default_filters())
        self.assertIn('paita', context['ocean'])
        station = next(s for s in context['overview']['caudales']['stations'] if s['id'] == 'la-leche')
        self.assertEqual(station['level']['unit'], 'm')
        self.assertEqual(station['level']['value'], 2.87)

    def test_rain_and_drought_can_be_requested_together(self):
        context = build_context(self.actual_data(), 'Lluvias y sequías en Cusco', self.default_filters())
        self.assertEqual(set(context['rain']['metrics']), {'rain', 'drought'})
        self.assertIn('drought_table_periods', context['rain']['departments']['CUSCO'])

    def test_depth_en_dash_and_explicit_subsurface_override_hidden_depth(self):
        context = build_context(self.actual_data(), 'Subsuperficial de 50–100 m', self.default_filters())
        self.assertEqual(set(context['subsurface']['layers']), {'50-100'})

    def test_broad_summary_covers_all_regions_and_sources_without_changing_filters(self):
        context = build_context(self.actual_data(), 'Dame un resumen de todo el observatorio', self.default_filters())
        self.assertEqual(len(context['overview']['rain_regions']), 6)
        self.assertIn('rain_source_url', context['overview'])
        self.assertIn('atsm_sources', context['overview'])
        self.assertNotIn('cambiar filtros', context['scope_note'])

    def test_followup_historical_question_retrieves_prior_user_subject(self):
        context = build_context(self.actual_data(), '¿Y en 1982/83?', self.default_filters(),
                                history=[{'role': 'user', 'content': '¿Cómo está Paita?'}])
        self.assertIn('paita', context['ocean'])
        self.assertIn('calendar', context['ocean']['paita'])

    def test_three_topics_fit_bounded_context(self):
        context = build_context(self.actual_data(), 'Resume Paita, las lluvias de Piura y la subsuperficial 50-100 m', self.default_filters())
        self.assertIn('paita', context['ocean'])
        self.assertIn('PIURA', context['rain']['departments'])
        self.assertIn('50-100', context['subsurface']['layers'])
        self.assertLess(len(json.dumps(context, ensure_ascii=False)), 40000)
        comparison = build_context(self.actual_data(), 'Compara ATSM Paita, lluvias Piura y subsuperficial de 50-100 m', self.default_filters())
        self.assertIn('paita', comparison['ocean'])
        self.assertIn('PIURA', comparison['rain']['departments'])
        self.assertIn('50-100', comparison['subsurface']['layers'])

    def test_department_names_are_words_not_substrings_of_clima_or_explica(self):
        context = build_context(self.actual_data(), 'Explica el clima de Cusco', self.default_filters())
        self.assertEqual(set(context['rain']['departments']), {'CUSCO'})
        self.assertNotIn('ICA', context['rain']['departments'])
        self.assertNotIn('LIMA', context['rain']['departments'])

    def test_named_coastal_station_is_available_without_selecting_atsm(self):
        context = build_context(self.actual_data(), '¿Cómo ha evolucionado Huanchaco?', self.default_filters())
        stations = context['coastal_imarpe']['stations']
        self.assertEqual({station['id'] for station in stations}, {'huanchaco'})
        self.assertTrue(stations[0]['series'])
        self.assertEqual(context['ocean'], {})

    @unittest.skipUnless(shutil.which('node'), 'Node required to compare canonical browser formulas')
    def test_all_current_rain_and_drought_periods_match_dashboard_javascript(self):
        root = Path(__file__).resolve().parents[1]
        weekly = Snapshot(root / 'index.html').load()['rain_weekly']
        script = r'''
const fs=require('fs');eval(fs.readFileSync('assets/rain_tables.js','utf8'));
const weekly=JSON.parse(fs.readFileSync(0,'utf8')),result=[];
for(const group of ['period_departments','period_regions']){
 for(const [key,values] of Object.entries(weekly[group])){
  for(const metric of ['precip_excess_mm','drought_mm']){
   const periods=rainClosedPeriods(weekly.periods.map((period,index)=>({period,index})),values,metric);
   for(const item of periods){
    const s=rainAnomalySummary(item.observation||values[item.index],metric);
    result.push([group,key,metric,item.period.start,item.period.end,s.signed_mean,s.mean,
                 s.signed_minimum?.signed_anomaly??null,s.signed_maximum?.signed_anomaly??null]);
   }
  }
 }
}
process.stdout.write(JSON.stringify(result));
'''
        result = subprocess.run(['node', '-e', script], input=json.dumps(weekly),
                                text=True, capture_output=True, cwd=root, check=True)
        expected = json.loads(result.stdout)
        actual = []
        for group in ['period_departments', 'period_regions']:
            for key, values in weekly[group].items():
                for indicator, metric in [('rain', 'precip_excess_mm'), ('drought', 'drought_mm')]:
                    for period in rain_periods(weekly, values, indicator):
                        summary = period['summary']
                        actual.append([group, key, metric, period['start'], period['end'],
                            summary['signed_mean'], summary['displayed_value'],
                            summary['minimum'], summary['maximum']])
        self.assertEqual(len(actual), len(expected))
        for left, right in zip(actual, expected):
            self.assertEqual(left[:5], right[:5])
            for observed, target in zip(left[5:], right[5:]):
                if target is None:
                    self.assertIsNone(observed)
                else:
                    self.assertAlmostEqual(observed, target, places=10)


if __name__ == '__main__':
    unittest.main()
