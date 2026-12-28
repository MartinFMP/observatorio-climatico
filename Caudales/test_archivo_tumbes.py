"""Checks for coordinate-aware extraction of the El Tigre historical table."""
import unittest
from pathlib import Path
from Caudales.archivo_tumbes import extract_table, records_from_table, main, SOURCE_FILE

class HistoricalTableTests(unittest.TestCase):
    def words(self):
        headers=['AÑO','ENE.','FEB.','MAR','ABR','MAY','JUN','JUL','AGO','SET','OCT','NOV','DIC','MAX']
        result=[(10*i,10,10*i+4,14,v) for i,v in enumerate(headers)]
        for year,y in [(1995,20),(1997,30)]:
            result.append((0,y,4,y+4,str(year)))
            for month in range(1,13):
                if (year==1995 and month>10) or (year==1997 and month<9): continue
                result.append((10*month,y,10*month+4,y+4,str(month)+'.0'))
            result.append((130,y,134,y+4,'10.0' if year==1995 else '12.0'))
        return result

    def test_blank_months_keep_their_positions(self):
        table=extract_table(self.words(),expected_years=(1995,1997))
        self.assertEqual(table[1997]['months'][:8],[None]*8)
        self.assertEqual(table[1997]['months'][8:],['9.0','10.0','11.0','12.0'])
        self.assertEqual(table[1995]['months'][-2:],[None,None])

    def test_annual_max_mismatch_is_rejected(self):
        words=self.words()
        words[-1]=(*words[-1][:4],'9.0')
        with self.assertRaisesRegex(ValueError,'máximo anual'): extract_table(words,expected_years=(1995,1997))

    def test_duplicate_cell_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'duplicada'): extract_table([*self.words(),(90,30,94,34,'9.0')],expected_years=(1995,1997))

    def test_source_page_complete_and_missing_values_explicit(self):
        import pymupdf
        path=Path(__file__).parent/'fuentes/historicas/tumbes_prado_trujillano.pdf'
        with pymupdf.open(path) as document:
            table=extract_table(document[170].get_text('words'))
        rows=records_from_table(table)
        self.assertEqual(len(rows),480)
        self.assertEqual(sum(row['quality']=='missing_in_source' for row in rows),10)
        selected={row['month']:row for row in rows}
        self.assertEqual(selected['1983-02']['max_flow'],'3712.5')
        self.assertEqual(selected['1997-09']['max_flow'],'52.4')
        self.assertEqual(selected['1997-12']['max_flow'],'1583.3')
        self.assertEqual(selected['1997-01']['max_flow'],'')
        self.assertEqual(selected['2018-12']['max_flow'],'27.5')

    def test_cli_recreates_csv_from_preserved_source(self):
        import tempfile, shutil, csv
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/SOURCE_FILE
            source.parent.mkdir(parents=True)
            shutil.copyfile(Path(__file__).parent/SOURCE_FILE,source)
            with patch('Caudales.archivo_tumbes.ROOT',root): main()
            with (root/'historia/tumbes_maximos_mensuales.csv').open(encoding='utf-8',newline='') as stream:
                rows=list(csv.DictReader(stream))
            self.assertEqual(len(rows),480)
            self.assertEqual(rows[0]['month'],'1979-01')
            self.assertEqual(rows[-1]['max_flow'],'27.5')

if __name__=='__main__': unittest.main()
