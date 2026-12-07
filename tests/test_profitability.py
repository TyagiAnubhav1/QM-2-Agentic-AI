import csv
import io
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from analytics import REQUIRED, DataError, Portfolio, load_orders, seek_goal, segment_summary


APP = Path(__file__).resolve().parents[1] / "app.py"


def fixture(*, multiplier=1, category="Kitchen"):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([*REQUIRED, "Order_ID", "Category", "City", "Customer_Rating",
                     "Order_Date", "Actual_Delivery_Hours", "Promised_Delivery_Hours",
                     "Contribution_Profit_INR", "Return_Reason"])
    writer.writerow([1, 100 * multiplier, 80 * multiplier, 30, 8, 0, "NO",
                     "1", category, "North", 4, "2025-01-02", 3, 4, 80 * multiplier - 38, ""])
    writer.writerow([1, 120 * multiplier, 90 * multiplier, 45, 10, 5, " yes ",
                     "2", "Clothing", "South", "", "2025-01-03", 7, 5, -60, "Size"])
    return output.getvalue().encode("utf-8")


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.orders, self.notes = load_orders(fixture())
        self.portfolio = Portfolio.from_orders(self.orders)

    def test_historical_reconciliation_and_zero_change(self):
        result = self.portfolio.base
        self.assertEqual((result.gross, result.discount, result.booked, result.refunds), (220, 50, 170, 90))
        self.assertEqual((result.revenue, result.product_cost, result.delivery, result.handling), (80, 75, 18, 5))
        self.assertEqual((result.profit, result.margin, result.return_rate), (-18, -0.225, 0.5))
        self.assertEqual(result, self.portfolio.simulate((0, 0, 0)))
        self.assertIn("reconciles", self.notes[0])
        self.assertEqual(segment_summary(self.orders, "Category")["Profit"].to_dict(), {"Clothing": -60, "Kitchen": 42})
        self.assertEqual(self.orders["OnTime"].tolist(), [True, False])
        self.assertEqual(self.orders["Customer_Rating"].count(), 1)

    def test_combined_interventions_adjust_refunds_after_discounts(self):
        result = self.portfolio.simulate((0.5, 0.5, 0.25))
        self.assertEqual((result.booked, result.refunds, result.revenue), (195, 52.5, 142.5))
        self.assertEqual((result.delivery, result.handling, result.profit, result.return_rate), (13.5, 2.5, 51.5, 0.25))

    def test_profit_and_margin_goals(self):
        limits = (0.20, 0.20, 0.20)
        for kind, target in (("profit", 0), ("margin", 0.01)):
            result = seek_goal(self.portfolio, kind, target, limits)
            self.assertEqual(result.status, "feasible")
            self.assertTrue(all(value <= cap for value, cap in zip(result.changes, limits)))
            self.assertGreaterEqual(getattr(self.portfolio.simulate(result.changes), kind), target)
        unreachable = seek_goal(self.portfolio, "profit", 500, limits)
        self.assertEqual(unreachable.status, "unattainable")
        self.assertAlmostEqual(unreachable.best, 9.8)
        self.assertEqual(seek_goal(self.portfolio, "margin", -0.25, limits).status, "baseline")

    def test_margin_bound_with_zero_revenue_corner(self):
        header = ",".join(REQUIRED) + "\n"
        data, _ = load_orders((header + "1,100,100,1,0,0,No\n1,10,10,120,0,0,Yes\n").encode())
        portfolio = Portfolio.from_orders(data)
        goal = seek_goal(portfolio, "margin", -0.09, (0, 1, 0))
        self.assertEqual(goal.status, "unattainable")
        self.assertAlmostEqual(goal.best, -0.10)
        only_return = Portfolio.from_orders(data.loc[data["Returned"]])
        self.assertEqual(seek_goal(only_return, "margin", 0, (1, 0, 1)).status, "undefined")

    def test_malformed_files_and_invalid_inputs(self):
        header = (",".join(REQUIRED) + "\n").encode()
        for content, message in (
            (b"", "empty"), (b"Unknown,Column\n1,2", "Missing required columns"),
            (header + b"1,2", "field count"), (header + b"1,10,11,2,1,0,No", "exceeds"),
            (header + b"1,10,9,2,1,0,Maybe", "Returned"), (header + b"1,10,9,NaN,1,0,Yes", "Unit_Cost"),
            (header + b'1,10,9,2,1,0,"Yes', "quoting"), (b"\xff", "UTF-8"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(DataError, message):
                load_orders(content)
        with self.assertRaises(ValueError):
            self.portfolio.simulate((0, 1.1, 0))
        with self.assertRaises(ValueError):
            seek_goal(self.portfolio, "profit", float("nan"), (0, 0, 0))

    def test_duplicate_ids_and_optional_bad_data(self):
        payload = fixture()
        order_line = payload.splitlines(keepends=True)[1]
        cleaned, notes = load_orders(payload + order_line)
        self.assertEqual(len(cleaned), 2)
        self.assertTrue(any("duplicate" in note for note in notes))
        with self.assertRaisesRegex(DataError, "repeats"):
            load_orders(payload + order_line.replace(b",North,", b",Other,"))
        modified, notes = load_orders(payload.replace(b",North,4,", b",North,8,"))
        self.assertEqual(len(modified), 2)
        self.assertEqual(modified["Customer_Rating"].count(), 0)
        self.assertTrue(any("invalid Customer_Rating" in note for note in notes))


class StreamlitTests(unittest.TestCase):
    def app(self):
        app = AppTest.from_file(str(APP), default_timeout=25).run()
        self.assertFalse(app.exception)
        return app

    def upload(self, app, filename, content):
        app.file_uploader[0].set_value((filename, content, "text/csv")).run()
        self.assertFalse(app.exception)
        return app

    def metric(self, app, label):
        return next(metric for metric in app.metric if metric.label == label).value

    def test_upload_filters_and_interactive_scenario(self):
        app = self.app()
        self.assertIn("Upload a compatible CSV", app.info[0].value)
        self.upload(app, "november-review.csv", fixture())
        self.assertEqual(self.metric(app, "Contribution profit"), "−₹18.00")
        self.assertEqual(self.metric(app, "Modeled contribution"), "−₹18.00")
        app.slider(key="scope_lever_1").set_value(50.0).run()
        self.assertFalse(app.exception)
        self.assertEqual(self.metric(app, "Modeled contribution"), "₹29.50")
        app.number_input(key="scope_target_False").set_value(0.0).run()
        self.assertIn("Feasible in the model", app.success[0].value)
        app.button(key="scope_apply").click().run()
        self.assertFalse(app.exception)
        self.assertNotEqual(self.metric(app, "Modeled contribution"), "₹29.50")
        app.number_input(key="scope_target_False").set_value(500.0).run()
        self.assertIn("unattainable", app.warning[0].value)
        app.selectbox(key="scope_target_type").select("Contribution margin (%)").run()
        app.number_input(key="scope_target_True").set_value(1.0).run()
        self.assertIn("Feasible in the model", app.success[0].value)
        app.multiselect(key="scope_Category").select("Kitchen").run()
        self.assertEqual(self.metric(app, "Contribution profit"), "₹42.00")
        app.multiselect(key="scope_City").select("South").run()
        self.assertIn("No orders match", app.warning[0].value)

    def test_replacement_removal_and_independent_uploads(self):
        first = self.upload(self.app(), "first.csv", fixture())
        second = self.app()
        self.assertIn("Upload a compatible CSV", second.info[0].value)
        self.upload(second, "modified.csv", fixture(multiplier=2, category="Home"))
        self.assertEqual(self.metric(second, "Contribution profit"), "₹62.00")
        self.assertEqual(self.metric(first, "Contribution profit"), "−₹18.00")
        self.assertTrue(any("₹62.00" in node.value for node in second.markdown))
        first.multiselect(key="scope_Category").select("Kitchen").run()
        first.slider(key="scope_lever_0").set_value(40.0).run()
        self.upload(first, "same-content-new-upload.csv", fixture())
        self.assertEqual(first.multiselect(key="scope_Category").value, [])
        self.assertEqual(first.slider(key="scope_lever_0").value, 0)
        first.file_uploader[0].clear().run()
        self.assertIn("Upload a compatible CSV", first.info[0].value)
        self.assertNotIn("active_upload_id", first.session_state)
        self.assertEqual(self.metric(second, "Contribution profit"), "₹62.00")

    def test_bad_uploads_have_actionable_errors(self):
        app = self.upload(self.app(), "invalid.csv", b"Units,City\n1,Test")
        self.assertIn("Missing required columns", app.error[0].value)
        self.assertIn("Gross_Sales_INR", app.error[0].value)
        self.assertEqual(len(app.metric), 0)
        self.upload(app, "empty.csv", b"")
        self.assertIn("empty", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
