import sys
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import app

class DecisionTests(unittest.TestCase):
    def test_decision_is_saved_and_reloaded(self):
        candidate={'new_report_id':'R5000001','old_report_id':'R4000001','match_type':'duplicate_candidate'}
        with tempfile.TemporaryDirectory() as t:
            with patch.object(app,'DB_PATH',Path(t)/'actions.sqlite3'):
                app.init_db()
                r=app.record_decision(candidate,'reject','Zlata','Different object')
                self.assertEqual(r['decision'],'reject')
                saved=app.history()
                self.assertEqual(saved[0]['new_report_id'],'R5000001')
                self.assertEqual(saved[0]['comment'],'Different object')
                with self.assertRaises(ValueError):
                    app.record_decision(candidate,'auto_approve','Zlata','No')

if __name__=='__main__':
    unittest.main()
