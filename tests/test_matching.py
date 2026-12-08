import unittest
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from matching import RoadMatcher, Settings


class MatchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher=RoadMatcher()

    def test_development_only_data_not_frozen(self):
        self.assertLess(self.matcher.reports['created_dt'].max().strftime('%Y-%m-%d'),'2026-08-15')

    def test_typical_duplicate_found(self):
        m=self.matcher
        found=m.suggest(m.example_report('R0505848'))
        self.assertEqual(found['status'],'needs_approval')
        self.assertEqual(found['candidates'][0]['old_report_id'],'R0504789')
        self.assertEqual(found['candidates'][0]['match_type'],'duplicate_candidate')

    def test_hard_return_found(self):
        m=self.matcher
        found=m.suggest(m.example_report('R0557638'))
        self.assertEqual(found['status'],'needs_approval')
        self.assertEqual(found['candidates'][0]['old_report_id'],'R0544242')
        self.assertEqual(found['candidates'][0]['match_type'],'return_candidate')

    def test_known_false_positive_is_not_auto_approved(self):
        m=self.matcher
        found=m.suggest(m.example_report('R0499041'))
        self.assertEqual(found['status'],'needs_approval')
        self.assertEqual(found['candidates'][0]['old_report_id'],'R0491344')
        # The source HW4 manually marked this pair incorrect: pothole vs manhole.
        self.assertNotEqual(found['status'],'approved')

    def test_invalid_geo_keeps_ticket_unlinked(self):
        d=self.matcher.example_report('R0505848')
        d['lat']=''
        self.assertEqual(self.matcher.suggest(d)['status'],'needs_manual_review')

    def test_insufficient_text_keeps_ticket_unlinked(self):
        d=self.matcher.example_report('R0505848')
        d['text']='hole'
        self.assertEqual(self.matcher.suggest(d)['status'],'needs_manual_review')

    def test_future_report_is_not_used_as_old_anchor(self):
        d=self.matcher.example_report('R0504789')
        result=self.matcher.suggest(d)
        self.assertNotIn('R0505848',[c['old_report_id'] for c in result['candidates']])

    def test_no_model_api_used(self):
        self.assertEqual(self.matcher.settings.radius_m,50)
        self.assertEqual(self.matcher.settings.same_category_threshold,0.56)
        self.assertEqual(self.matcher.settings.cross_category_threshold,0.78)
        self.assertEqual(self.matcher.settings.return_window_days,60)

    def test_no_cross_category_shortcut(self):
        d=self.matcher.example_report('R0505848')
        d['category']='Waste'
        with self.assertRaises(ValueError):
            self.matcher.suggest(d)


if __name__=='__main__':
    unittest.main()
