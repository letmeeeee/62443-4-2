"""Checks for generated Italy V0.16 point definitions without importing Flask."""

import json
import sys
import unittest
from pathlib import Path


APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from constent import italy_points as points  # noqa: E402


class ItalyPointTableTests(unittest.TestCase):
    def test_project_type_selects_distinct_pcs_registers(self):
        self.assertEqual(points.project_type({"SYSTEM": {"projectType": "1"}}), 1)
        self.assertEqual(points.project_type({"SYSTEM": {"projectType": "2"}}), 2)
        self.assertEqual(points.parameters(1, "PCS System")[0]["address"], 2600)
        self.assertEqual(points.parameters(2, "PCS System")[0]["address"], 5000)
        self.assertEqual(points.holding_address(1, 12000, 2), 12300)
        self.assertEqual(points.holding_address(2, 15000, 2), 15600)
        self.assertEqual(points.holding_address(1, 33200), 33200)
        self.assertEqual(points.firmware_version_layout(1)["controller"], list(range(2752, 2757)))
        self.assertEqual(points.firmware_version_layout(2)["controller"], list(range(5152, 5157)))
        self.assertEqual(len(points.config_modules(1, "italy-mv-holding")[0]["params"]["text"]), 2)
        self.assertIn(17204, [item["address"] for item in points.data_parameters(1, "device-pcs-group")])
        self.assertIn(27050, [item["address"] for item in points.config_modules(2, "runParaSetting-pcsGroup")[0]["params"]["text"]])
        self.assertIn(27116, [item["address"] for item in points.data_parameters(2, "electra-ups")])
        self.assertIn(27655, points.mv_fault_addresses(1))
        self.assertIn(27717, points.mv_fault_addresses(2))
        self.assertNotIn(27625, points.mv_fault_addresses(2))
        with self.assertRaises(ValueError):
            points.project_type({"SYSTEM": {"projectType": "3"}})
        with self.assertRaises(ValueError):
            points.holding_address(2, 12000)


    def test_catalog_and_translation_cover_source_rows(self):
        catalog = points.catalog()
        self.assertEqual(len(catalog), 1055)
        self.assertEqual(len({(item["sheet"], item["row"]) for item in catalog}), len(catalog))
        labels = json.loads((APP.parents[1] / "docs/zh_italy_v0.16.json").read_text(encoding="utf-8"))
        self.assertEqual(labels["pcs"]["Module1BatteryVoltage"], "模块1电池电压")
        self.assertGreaterEqual(sum(len(bits) for sheet in labels["alarmBits"].values()
                                    for bits in sheet.values()), 767)
        self.assertGreaterEqual(len(points.alarm_points(1)), 35)
        self.assertGreaterEqual(len(points.alarm_points(2)), 25)
        self.assertTrue(points.bms_alarm_points(1)[0]["bits"])
        for project in (1, 2):
            for data_type in ("italy-system", "device-pcs-master", "device-bms-info",
                              "electra-transformer", "electra-meter", "electra-hvip",
                              "electra-ups", "electra-mc"):
                for point in points.data_parameters(project, data_type):
                    value = labels
                    for key in point["name"].split("."):
                        value = value[key]
                    self.assertIsInstance(value, str)


if __name__ == "__main__":
    unittest.main()
