"""Boundary cases that matter for analyst safety and product consistency."""
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matching import RoadMatcher
import app

class ProductContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.matcher=RoadMatcher()

    def test_no_candidate_outside_city(self):
        d=self.matcher.example_report('R0505848')
        d['lat']='0';d['lon']='0'
        r=self.matcher.suggest(d)
        self.assertEqual(r['status'],'needs_manual_review')
        self.assertFalse(r['candidates'])

    def test_invalid_date_raises_user_error(self):
        d=self.matcher.example_report('R0505848')
        d['created_at']='tomorrow someday'
        with self.assertRaises(ValueError):self.matcher.suggest(d)

    def test_analyst_rejection_requires_explanation(self):
        candidate={'new_report_id':'R5000001','old_report_id':'R4000001','match_type':'duplicate_candidate'}
        with self.assertRaises(ValueError):app.record_decision(candidate,'reject','Reviewer','')

    def test_future_only_never_in_candidate_list(self):
        d=self.matcher.example_report('R0504789')
        matches=self.matcher.suggest(d)['candidates']
        self.assertNotIn('R0505848',[c['old_report_id'] for c in matches])

if __name__=='__main__':unittest.main()
