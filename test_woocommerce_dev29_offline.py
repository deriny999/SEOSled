"""Offline contracts for the commerce Dev.29 review."""
from pathlib import Path
import unittest
from unittest.mock import patch
from experiments import woocommerce_dev29_offline as w

class WooReceiptTests(unittest.TestCase):
    def test_only_finite_timestamp_change_allowed(self):
        a={"observed_at":2.5,"response_received":True,"network_request":True}
        self.assertTrue(w.timestamp_only(a,dict(a,observed_at=1000.0)))
        for b in (a,dict(a,observed_at=None),dict(a,observed_at=True),
                  dict(a,observed_at=float("nan")),dict(a,observed_at=float("inf")),
                  dict(a,observed_at=-1),dict(a,observed_at=1000.0,response_received=False),
                  dict(a,observed_at=1000.0,network_request=False),{"observed_at":1000.0}):
            self.assertFalse(w.timestamp_only(a,b))
    def test_historical_observation_changes_are_not_suppressed(self):
        t={"kind":"page","url":"http://127.0.0.1/product/x","state":"done",
            "observation":{"titles":["Product"],"fetch_evidence":{"observed_at":3,"response_received":True}}}
        b={**t,"observation":{"titles":["Changed"],"fetch_evidence":{"observed_at":1000,"response_received":True}}}
        with patch.object(w,"projection",side_effect=[([t],[],[]),([b],[],[])]):
            r=w.compare_durable(Path("old"),Path("new"))
        self.assertEqual(r["fetch_timestamp_only_changes"],1)
        self.assertEqual(r["unexpected_observation_changes"],{"titles":1})
    def test_durable_link_change_refused(self):
        with patch.object(w,"projection",side_effect=[([],["a"],[]),([],["b"],[])]):
            with self.assertRaisesRegex(ValueError,"edges/attempt"):w.compare_durable(Path("old"),Path("new"))

if __name__=="__main__":unittest.main()
