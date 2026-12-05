"""Unit tests for LoanLedger's lending math and credit scoring (no database needed)."""

import unittest
from datetime import date
from itertools import pairwise

from loan_ledger.utils import calculations as calc
from loan_ledger.utils import scoring


def row(due, principal, interest, **paid):
	return {"due_date": due, "principal": principal, "interest": interest, **paid}


class TestDates(unittest.TestCase):
	def test_month_end_dates_keep_their_anchor(self):
		dates = calc.due_dates(date(2026, 1, 31), "Monthly", 4)
		self.assertEqual(dates, [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)])

	def test_weekly_quarterly_and_leap_years(self):
		self.assertEqual(calc.add_periods(date(2026, 1, 1), "Weekly", 3), date(2026, 1, 22))
		self.assertEqual(calc.add_periods(date(2026, 11, 30), "Quarterly", 1), date(2027, 2, 28))
		self.assertEqual(calc.add_months(date(2027, 2, 28), 12, anchor_day=29), date(2028, 2, 29))

	def test_holidays_move_one_date_only(self):
		dates = calc.due_dates(date(2026, 1, 5), "Weekly", 3, holidays={date(2026, 1, 12), date(2026, 1, 13)})
		self.assertEqual(dates, [date(2026, 1, 5), date(2026, 1, 14), date(2026, 1, 19)])


class TestSchedules(unittest.TestCase):
	def check_closes(self, rows, principal):
		self.assertEqual(calc.totals(rows)["principal"], principal)
		self.assertEqual(rows[-1]["closing_balance"], 0)
		for a, b in pairwise(rows):
			self.assertEqual(a["closing_balance"], b["opening_balance"])

	def test_emi_formula(self):
		# 100,000 at 12% a year over 12 months: the textbook 8,884.88
		self.assertEqual(calc.emi(100000, 0.01, 12), 8884.88)
		self.assertEqual(calc.emi(1200, 0, 12), 100.0)

	def test_reducing_balance_emi(self):
		rows = calc.build_schedule(100000, 12, 12, calc.EMI, "Monthly", date(2026, 2, 1))
		self.check_closes(rows, 100000)
		self.assertEqual(rows[0]["interest"], 1000.0)
		self.assertEqual(rows[0]["total"], 8884.88)
		self.assertTrue(all(abs(r["total"] - 8884.88) < 0.05 for r in rows))
		self.assertAlmostEqual(calc.totals(rows)["interest"], 6618.55, delta=0.05)

	def test_flat_rate(self):
		rows = calc.build_schedule(10000, 10, 10, calc.FLAT, "Monthly", date(2026, 2, 1))
		self.check_closes(rows, 10000)
		# 10% flat over 10 months: 833.33 of interest, spread evenly
		self.assertEqual(calc.totals(rows)["interest"], 833.33)
		self.assertEqual(rows[0]["interest"], 83.33)
		self.assertEqual(rows[-1]["interest"], 83.36)

	def test_equal_principal_and_bullet(self):
		rows = calc.build_schedule(1200, 12, 12, calc.EQUAL_PRINCIPAL, "Monthly", date(2026, 2, 1))
		self.check_closes(rows, 1200)
		self.assertEqual([r["principal"] for r in rows[:3]], [100.0, 100.0, 100.0])
		self.assertGreater(rows[0]["total"], rows[-1]["total"])
		bullet = calc.build_schedule(5000, 12, 6, calc.BULLET, "Monthly", date(2026, 2, 1))
		self.check_closes(bullet, 5000)
		self.assertEqual([r["principal"] for r in bullet], [0, 0, 0, 0, 0, 5000.0])
		self.assertEqual(bullet[0]["interest"], 50.0)

	def test_grace_instalments_pay_interest_only(self):
		rows = calc.build_schedule(12000, 12, 12, calc.EMI, "Monthly", date(2026, 2, 1), grace=2)
		self.check_closes(rows, 12000)
		self.assertEqual([r["principal"] for r in rows[:2]], [0.0, 0.0])
		self.assertEqual(rows[0]["interest"], 120.0)
		self.assertEqual(rows[2]["total"], calc.emi(12000, 0.01, 10))

	def test_weekly_microloan_closes_exactly(self):
		rows = calc.build_schedule(777.77, 26, 23, calc.EMI, "Weekly", date(2026, 3, 2))
		self.check_closes(rows, 777.77)
		self.assertEqual(len(rows), 23)

	def test_bad_input(self):
		for args in ((0, 10, 12, calc.EMI), (100, 10, 0, calc.EMI), (100, 10, 3, "Magic")):
			with self.assertRaises(ValueError):
				calc.build_schedule(*args, "Monthly", date(2026, 1, 1))
		with self.assertRaises(ValueError):
			calc.build_schedule(100, 10, 3, calc.EMI, "Monthly", date(2026, 1, 1), grace=3)

	def test_tenure_for_a_shorter_loan(self):
		self.assertEqual(calc.tenure_for_instalment(100000, 12, calc.EMI, "Monthly", 8884.88), 12)
		self.assertEqual(calc.tenure_for_instalment(50000, 12, calc.EMI, "Monthly", 8884.88), 6)
		self.assertEqual(calc.tenure_for_instalment(1000, 12, calc.FLAT, "Monthly", 100), 10)
		with self.assertRaises(ValueError):
			calc.tenure_for_instalment(100000, 12, calc.EMI, "Monthly", 900)


class TestCostOfCredit(unittest.TestCase):
	def test_apr_equals_the_rate_without_fees(self):
		rows = calc.build_schedule(100000, 12, 12, calc.EMI, "Monthly", date(2026, 2, 1))
		cost = calc.cost_of_credit(100000, rows, "Monthly")
		self.assertAlmostEqual(cost["apr"], 12.0, delta=0.01)
		self.assertAlmostEqual(cost["effective_rate"], 12.68, delta=0.01)

	def test_flat_rate_and_fees_cost_more(self):
		rows = calc.build_schedule(10000, 10, 12, calc.FLAT, "Monthly", date(2026, 2, 1))
		flat = calc.cost_of_credit(10000, rows, "Monthly")
		self.assertGreater(flat["apr"], 17.9)  # 10% flat is about 18% on the declining balance
		with_fee = calc.cost_of_credit(10000, rows, "Monthly", fees=200)
		self.assertGreater(with_fee["apr"], flat["apr"])

	def test_irr_needs_both_signs(self):
		self.assertIsNone(calc.irr([100, 100]))
		self.assertAlmostEqual(calc.irr([-100, 110]), 0.10, places=6)


class TestPayments(unittest.TestCase):
	dues = [
		{"key": "1", "penalty": 10, "interest": 50, "principal": 100},
		{"key": "2", "penalty": 5, "interest": 40, "principal": 110},
	]

	def test_penalty_interest_principal(self):
		got, left = calc.allocate(120, self.dues)
		self.assertEqual(left, 0)
		self.assertEqual(got[0], {"key": "1", "penalty": 10, "interest": 50, "principal": 15})
		self.assertEqual(got[1], {"key": "2", "penalty": 5, "interest": 40, "principal": 0})

	def test_interest_first_order_and_instalment_order(self):
		got, _left = calc.allocate(100, self.dues, "Interest, Principal, Penalty")
		self.assertEqual((got[0]["interest"], got[1]["interest"], got[0]["principal"]), (50, 40, 10))
		got, _left = calc.allocate(170, self.dues, "Instalment by Instalment")
		self.assertEqual(got[0], {"key": "1", "penalty": 10, "interest": 50, "principal": 100})
		self.assertEqual(got[1]["penalty"], 5)
		self.assertEqual(got[1]["interest"], 5)

	def test_overpayment_is_returned(self):
		got, left = calc.allocate(400, self.dues)
		self.assertEqual(left, 85)
		self.assertEqual(sum(g["principal"] for g in got), 210)
		with self.assertRaises(ValueError):
			calc.allocate(-1, self.dues)

	def test_position_and_status(self):
		today = date(2026, 3, 15)
		rows = [
			row(date(2026, 2, 1), 100, 20, paid_principal=100, paid_interest=20),
			row(date(2026, 3, 1), 100, 15, paid_interest=15, penalty=2),
			row(date(2026, 3, 15), 100, 10),
			row(date(2026, 4, 1), 100, 5, paid_principal=30),
		]
		pos = calc.position(rows, today)
		self.assertEqual(pos["principal_outstanding"], 270)
		self.assertEqual(pos["overdue_amount"], 100)
		self.assertEqual(pos["total_due"], 212)
		self.assertEqual([calc.row_status(r, today) for r in rows], ["Paid", "Overdue", "Due", "Partly Paid"])
		paid_but_penalty = row(date(2026, 3, 1), 100, 15, paid_principal=100, paid_interest=15, penalty=3)
		self.assertEqual(calc.row_status(paid_but_penalty, today), "Penalty Due")

	def test_foreclosure_charges_days_not_future_interest(self):
		rows = calc.build_schedule(12000, 12, 12, calc.EMI, "Monthly", date(2026, 2, 1))
		rows[0].update(paid_principal=rows[0]["principal"], paid_interest=rows[0]["interest"])
		quote = calc.foreclosure_quote(rows, date(2026, 2, 16), 12, date(2026, 2, 1), fee_percent=2)
		future = rows[0]["closing_balance"]
		self.assertEqual(quote["future_principal"], future)
		self.assertEqual(quote["arrears_interest"], 0)
		self.assertEqual(quote["broken_period_interest"], calc.money(future * 0.12 * 15 / 365))
		self.assertEqual(quote["prepayment_fee"], calc.money(future * 0.02))
		self.assertEqual(
			quote["total"], calc.money(future + quote["broken_period_interest"] + quote["prepayment_fee"])
		)


class TestArrears(unittest.TestCase):
	rules = [
		{"classification": "Standard", "from_days": 0, "is_npa": 0, "provision_percent": 0.4},
		{"classification": "SMA-1", "from_days": 31, "is_npa": 0, "provision_percent": 0.4},
		{"classification": "Substandard", "from_days": 91, "is_npa": 1, "provision_percent": 15},
		{"classification": "Doubtful", "from_days": 366, "is_npa": 1, "provision_percent": 40},
		{"classification": "Loss", "from_days": 1096, "is_npa": 1, "provision_percent": 100},
	]

	def test_days_past_due_uses_the_oldest_unpaid(self):
		rows = [
			row(date(2026, 1, 1), 100, 10, paid_principal=100, paid_interest=10),
			row(date(2026, 2, 1), 100, 10, paid_principal=99.5, paid_interest=10),
			row(date(2026, 3, 1), 100, 10),
		]
		self.assertEqual(calc.days_past_due(rows, date(2026, 3, 11)), 38)
		self.assertEqual(calc.days_past_due(rows, date(2026, 3, 11), tolerance=1), 10)
		self.assertEqual(calc.days_past_due(rows, date(2026, 1, 1)), 0)

	def test_daily_penalty(self):
		self.assertEqual(calc.penalty_days(date(2026, 3, 1), None, date(2026, 3, 11), grace_days=3), 7)
		self.assertEqual(calc.penalty_days(date(2026, 3, 1), date(2026, 3, 10), date(2026, 3, 11), 3), 1)
		self.assertEqual(calc.penalty_days(date(2026, 3, 1), None, date(2026, 3, 3), 3), 0)
		self.assertEqual(calc.penalty_for(1000, 36.5, 10), 10.0)
		r = row(date(2026, 3, 1), 100, 20, paid_interest=5)
		self.assertEqual(calc.penalty_base(r, "Overdue Instalment"), 115)
		self.assertEqual(calc.penalty_base(r, "Overdue Principal"), 100)

	def test_classification_buckets(self):
		self.assertEqual(calc.classify(0, self.rules)["classification"], "Standard")
		self.assertEqual(calc.classify(45, self.rules)["classification"], "SMA-1")
		npa = calc.classify(120, self.rules)
		self.assertEqual(
			(npa["classification"], npa["is_npa"], npa["provision_percent"]), ("Substandard", 1, 15)
		)
		self.assertEqual(calc.classify(5000, self.rules)["classification"], "Loss")

	def test_npa_upgrades_only_when_arrears_are_cleared(self):
		self.assertEqual(
			calc.classify(20, self.rules, previous="Substandard")["classification"], "Substandard"
		)
		self.assertEqual(calc.classify(0, self.rules, previous="Substandard")["classification"], "Standard")
		self.assertEqual(calc.classify(400, self.rules, previous="Substandard")["classification"], "Doubtful")

	def test_provision(self):
		self.assertEqual(calc.provision(10000, 15), 1500)
		self.assertEqual(calc.provision(10000, 40, security=6000, net_of_security=True), 1600)
		self.assertEqual(calc.provision(10000, 40, security=16000, net_of_security=True), 0)


class TestAffordabilityAndPortfolio(unittest.TestCase):
	def test_affordability(self):
		self.assertEqual(calc.debt_to_income(300, 200, 2000), 25.0)
		self.assertIsNone(calc.debt_to_income(300, 0, 0))
		self.assertEqual(calc.monthly_equivalent(100, "Weekly"), 433.33)
		biggest = calc.max_affordable(8884.88, 12, 12, "Monthly")
		self.assertAlmostEqual(biggest, 100000, delta=1)
		flat = calc.max_affordable(1083.33, 10, 12, "Monthly", calc.FLAT)
		self.assertAlmostEqual(flat, 11818.14, delta=1)

	def test_age(self):
		self.assertEqual(calc.age(date(1990, 6, 15), date(2026, 6, 14)), 35)
		self.assertEqual(calc.age(date(1990, 6, 15), date(2026, 6, 15)), 36)
		self.assertIsNone(calc.age(None, date(2026, 1, 1)))

	def test_portfolio_measures(self):
		loans = [
			{"outstanding": 600, "dpd": 0},
			{"outstanding": 300, "dpd": 45},
			{"outstanding": 100, "dpd": 120},
		]
		self.assertEqual(calc.portfolio_at_risk(loans, 30), 40.0)
		self.assertEqual(calc.portfolio_at_risk(loans, 90), 10.0)
		self.assertEqual(calc.portfolio_at_risk([], 30), 0.0)
		self.assertEqual(calc.collection_rate(1000, 950), 95.0)
		self.assertIsNone(calc.collection_rate(0, 10))
		self.assertEqual(calc.on_time_share([0, 0, 3, 10], tolerance_days=3), 75.0)

	def test_money_rounds_half_up(self):
		self.assertEqual(calc.money(2.675), 2.68)
		self.assertEqual(calc.money(0.125), 0.13)


class TestScoring(unittest.TestCase):
	rules = [
		{"factor": "age", "from_value": None, "to_value": 17.99, "points": 0, "knockout": 1},
		{"factor": "age", "from_value": 18, "to_value": 25, "points": 5},
		{"factor": "age", "from_value": 25.01, "to_value": 60, "points": 10},
		{"factor": "debt_to_income", "from_value": None, "to_value": 30, "points": 30},
		{"factor": "debt_to_income", "from_value": 30.01, "to_value": 50, "points": 15},
		{"factor": "debt_to_income", "from_value": 50.01, "to_value": None, "points": 0},
		{"factor": "on_time_share", "from_value": 95, "to_value": None, "points": 20},
		{"factor": "on_time_share", "from_value": None, "to_value": 94.99, "points": 5},
		{"factor": "on_time_share", "when_missing": 1, "points": 10},
	]

	def test_strong_applicant_is_approved(self):
		result = scoring.score({"age": 35, "debt_to_income": 20, "on_time_share": 100}, self.rules)
		self.assertEqual((result["points"], result["max_points"], result["percent"]), (60, 60, 100.0))
		self.assertEqual((result["decision"], result["grade"]), ("Approve", "A"))

	def test_new_borrower_and_referral(self):
		result = scoring.score({"age": 22, "debt_to_income": 40, "on_time_share": None}, self.rules)
		self.assertEqual((result["points"], result["percent"], result["decision"]), (30, 50.0, "Refer"))
		result = scoring.score(
			{"age": 22, "debt_to_income": 40, "on_time_share": None}, self.rules, refer_at=55
		)
		self.assertEqual(result["decision"], "Decline")
		result = scoring.score(
			{"age": 30, "debt_to_income": 40, "on_time_share": None}, self.rules, refer_at=50
		)
		self.assertEqual((result["percent"], result["decision"]), (58.33, "Refer"))
		history = next(line for line in result["lines"] if line["factor"] == "on_time_share")
		self.assertEqual(history["band"], "unknown")

	def test_knockout_declines_a_high_score(self):
		result = scoring.score(
			{"age": 17, "debt_to_income": 10, "on_time_share": 100}, self.rules, approve_at=50
		)
		self.assertEqual(result["decision"], "Decline")
		self.assertEqual(result["knockouts"], ["Age (years)"])

	def test_value_outside_every_band_scores_nothing(self):
		result = scoring.score({"age": 70, "debt_to_income": 10, "on_time_share": 99}, self.rules)
		age_line = next(line for line in result["lines"] if line["factor"] == "age")
		self.assertEqual((age_line["points"], age_line["band"]), (0.0, "no band"))
		self.assertEqual(scoring.grade(None), None)


if __name__ == "__main__":
	unittest.main()
