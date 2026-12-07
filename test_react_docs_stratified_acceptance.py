"""Fixed route identity and complete-population controls."""
import unittest
from experiments import react_docs_stratified_acceptance as m

class StratifiedAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.census=[{"url":"a","group":"x"},{"url":"b","group":"x"},{"url":"c","group":"y"}]
        self.expected={"x":2,"y":1}
    def test_partial_does_not_close_complete_population(self):
        self.assertEqual(m.scope(self.census,["a"],self.expected,complete=False),{"a":"x","b":"x","c":"y"})
        with self.assertRaisesRegex(ValueError,"complete frozen"):m.scope(self.census,["a"],self.expected,complete=True)
    def test_complete_scope(self):
        self.assertEqual(len(m.scope(self.census,["a","b","c"],self.expected,complete=True)),3)
    def test_duplicate_or_unknown_route_refused(self):
        for p in (["a","a"],["a","z"]):
            with self.assertRaisesRegex(ValueError,"observed route"):m.scope(self.census,p,self.expected,complete=False)
    def test_changed_census_rejected(self):
        with self.assertRaisesRegex(ValueError,"census identity"):m.scope(self.census,["a"],{"x":3},complete=False)
if __name__=="__main__":unittest.main()

