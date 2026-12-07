"""Offline plan and exact card-order contracts for local Agenty interaction."""
import unittest
from collections import Counter
from experiments.agenty_interaction_review import plan,verify_cards,card_projection,local_config

def sample():
    cats=[f"category-{i:02d}" for i in range(15)]
    products=[{"id":i,"title":f"Product {i:03d}","vendor":f"Vendor {i%7}","sku":f"SKU-{i:04d}",
               "category":cats[(i-1)%15],"price":float(i%19),"rating":float(i%5),"tags":["tag",f"tag-{i%3}"]}
              for i in range(1,501)]
    return {"products":products,"categories":cats,"nameOrder":list(range(1,501))}
class AgentyInteractionTests(unittest.TestCase):
    def test_all_sort_populations_and_category_partitions(self):
        d=sample();rows=plan(d)
        for sort in ("default","price-asc","price-desc","rating","name"):
            counts=Counter(i for r in rows if r["kind"]=="all_"+sort for i in r["ids"])
            self.assertEqual(counts,Counter(range(1,501)))
        self.assertEqual(Counter(i for r in rows if r["kind"]=="category" for i in r["ids"]),Counter(range(1,501)))
        self.assertEqual(sum(not r["ids"] for r in rows),2)
        self.assertEqual(rows[-1]["ids"],list(range(1,25)))
    def test_precise_sku_and_order(self):
        d=sample();rows=plan(d)
        self.assertEqual(next(r for r in rows if r["query"]=="SKU-0001")["ids"],[1])
        self.assertEqual(rows[20]["ids"],list(range(481,501)))
    def test_card_value_and_order_checks(self):
        d=sample();byid={p["id"]:p for p in d["products"]}
        actual=[card_projection(byid[i]) for i in (1,2)]
        verify_cards(actual,[1,2],byid)
        with self.assertRaisesRegex(ValueError,"card"):
            verify_cards(actual,[2,1],byid)
        changed=[actual[0]|{"price":"$0.01"},actual[1]]
        with self.assertRaisesRegex(ValueError,"card"):
            verify_cards(changed,[1,2],byid)
    def test_layout_local_only_font_removal(self):
        tick=chr(96)
        text="import { Geist, Geist_Mono } from 'next/font/google';\nconst geistSans = Geist({});\nconst geistMono = Geist_Mono({});\nexport default function RootLayout() {return <body className={"+tick+"${geistSans.variable} ${geistMono.variable} antialiased"+tick+"}/>;}\n"
        result=local_config("src/app/layout.tsx",text)
        self.assertEqual(result,'export default function RootLayout() {return <body className="antialiased"/>;}\n')
    def test_local_config_refuses_unknown(self):
        self.assertEqual(local_config("next.config.ts","export default {}\n\n// Enable calling test\n"),"export default {}\n")
        with self.assertRaises(ValueError):local_config("src/data/products.ts","unchanged")
if __name__=="__main__":unittest.main()

