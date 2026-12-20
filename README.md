<div align="center">

<img src="loan_ledger/public/images/loanledger-logo.svg" width="72" alt="LoanLedger logo">

# LoanLedger

**Microfinance and lending on ERPNext**

Loan Products · Borrowers & Lending Groups · Credit Scoring · EMI Schedules · Disbursal & Repayment Journal Entries · Interest Accrual · Daily Penalties · NPA Classification & Provisioning · Collections · Borrower Portal

![Frappe](https://img.shields.io/badge/Frappe-v14%20%7C%20v15%20%7C%20v16-0089FF?logo=frappe&logoColor=white)
![ERPNext](https://img.shields.io/badge/ERPNext-v14%20%7C%20v15%20%7C%20v16-2F9E44)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

</div>

---

LoanLedger runs a lending book on top of ERPNext's accounts. Every borrower is an ERPNext **Customer**, and every disbursement, accrual, repayment, provision and write-off is a **Journal Entry**. The app supports:

- Microfinance institutions with weekly group loans.
- Credit cooperatives with monthly business loans.
- Companies lending to staff or dealers.

The engine knows:

- How a loan is repaid: flat or reducing balance, equal instalments or equal principal, interest-only grace, bullet loans.
- What the money really costs: APR and effective rate from the cash flows, fees included.
- When a loan has gone bad: days past due, daily penalties, asset classes, and stopping income on non-performing loans.

## Table of contents

- [Features](#features)
- [How a loan flows](#how-a-loan-flows)
- [Modules and DocTypes](#modules-and-doctypes)
- [Installation](#installation)
- [Getting started](#getting-started)
- [The lending math](#the-lending-math)
- [Accounting](#accounting)
- [Credit scoring](#credit-scoring)
- [Arrears, NPAs and provisions](#arrears-npas-and-provisions)
- [Borrower portal](#borrower-portal)
- [Roles and permissions](#roles-and-permissions)
- [Reports, pages and print formats](#reports-pages-and-print-formats)
- [Automation](#automation)
- [Running tests](#running-tests)
- [Project structure](#project-structure)
- [Technical highlights](#technical-highlights)
- [Roadmap](#roadmap)
- [License](#license)

## Features

### Products
- **Interest methods:**
  - flat rate
  - reducing balance with equal instalments (EMI)
  - reducing balance with equal principal
  - interest only (bullet)
- **Repayment frequency**: weekly, fortnightly, monthly, quarterly, half-yearly or yearly.
- **Interest-only grace** instalments at the start of the loan.
- **Limits** on amount, number of instalments and the rate an approver may set.
- **Fees** as a percent of the loan or a fixed amount, with a floor and a cap, deducted at disbursement.
- **Penalties**: a yearly rate on the overdue instalment or the overdue principal, starting after grace days.
- **Prepayment rules**: allowed or not, a lock-in period and a prepayment fee.
- **Payment allocation order**:
  - penalty, then interest, then principal
  - interest, then principal, then penalty
  - instalment by instalment
- **Requirements**: a scorecard, a maximum debt-to-income, collateral cover, guarantors and required documents.
- **Accounts**: each product posts to its own ledgers.

### Borrowers
- Individuals and businesses, each linked to an ERPNext **Customer** created automatically.
- **Identity check (KYC)** with verified documents, and duplicate ID detection.
- Income, expenses and existing debt for affordability.
- A **track record** kept up to date:
  - active loans and outstanding balance
  - instalments paid on time
  - worst days past due
  - last score and risk grade
- **Lending groups** (solidarity groups) with members, roles and a meeting day. Each group has a **collection sheet** for its weekly meeting.
- **Collateral** (gold, vehicles, land, deposits, equipment) valued with a haircut. It is pledged to a loan and released when the loan closes.
- A **portal login** on request (ERPNext's Customer role).

### Origination
- Applications from the branch or the **borrower portal**, with guarantors, collateral and documents.
- **Affordability**:
  - the instalment's monthly equivalent
  - the debt-to-income ratio
  - the largest affordable loan for the borrower's income
- **Credit scorecards**: points by band for twelve factors, knockout rules, and bands for "unknown" (a first-time borrower has no history). The result is a score from 0 to 100, a risk grade from A to E and a recommendation: Approve, Refer or Decline. See [Credit scoring](#credit-scoring).
- **Approval limits by role**: for example, loan officers approve up to 5,000, credit analysts up to 25,000 and managers any amount. A **four-eyes rule** stops the appraiser from approving their own appraisal.
- An approved application becomes a draft loan on the approved terms. A sanction letter is emailed to the borrower.

### Servicing
- **Sanction** (submitting the loan) checks the borrower's status and identity, collateral cover and guarantors. It pledges the collateral.
- **Disbursement** posts the Journal Entry and deducts the fees. If the money goes out on a different day, the schedule is rebuilt from the actual date.
- **Repayments** are allocated oldest first in the product's order. Money left over pays the next instalments ahead of time.
- **Part prepayment** has two options:
  - **fewer instalments** (same instalment)
  - **smaller instalments** (same end date)

  A prepayment fee applies, and cancelling the prepayment puts the old schedule back.
- **Full settlement**:
  - arrears
  - the principal not yet due
  - interest **for the days since the last due date**
  - the prepayment fee

  Future interest is never charged. The settlement figure is available on any date.
- **Restructuring**: a new rate, term, frequency and first due date for the remaining principal. Accrued overdue interest can be added to the principal, and the penalty can be waived.
- **Penalty waivers**, **write-offs** (using the provision first) and **recoveries** after a write-off.
- Due dates move off the company's **holidays**. Month-end dates keep their anchor (31 Jan → 28 Feb → 31 Mar).

### Collections and risk
- **Days past due** and the overdue amount are computed every night. A tolerance means small rounding arrears don't count.
- **Daily penalties** are charged for every day an instalment is late. Missed days are caught up exactly.
- **Asset classes** (Standard, Watch, Substandard, Doubtful and Loss by default) follow days past due. A non-performing loan returns to a performing class **only when every arrear is paid**.
- **Income recognition**:
  - a loan that becomes non-performing stops accruing interest
  - its accrued but unpaid interest is reversed out of income
  - its interest is income only when it is received
- **Provisioning**: a rate per class, optionally net of collateral. Monthly provision runs book the change.
- **Collections queue**: loans in arrears worst first, with the borrower's phone, the last action and the promise to pay. Calls, visits and promises are logged in one click.
- **Promises to pay** are marked kept or broken automatically, and the officer is told when a promise is broken.

## How a loan flows

```mermaid
sequenceDiagram
    participant B as Borrower
    participant L as LoanLedger
    participant E as ERPNext
    B->>L: Application (branch or portal)
    L->>L: Affordability, credit score, recommendation
    L->>L: Approval within the approver's limit
    L->>L: Loan: schedule, APR, sanction (collateral pledged)
    L->>E: Disbursement: Dr Loan Portfolio, Cr Cash, Cr Fee Income
    loop every night
        L->>L: Penalties, days past due, asset class
        L->>E: Accrual: Dr Interest Receivable, Cr Interest Income (performing loans)
    end
    B->>L: Repayment (allocated penalty, interest, principal)
    L->>E: Dr Cash, Cr Penalty Income, Cr Interest Receivable/Income, Cr Loan Portfolio
    L->>E: Monthly provision run, write-off against the provision
    L->>B: Receipt, reminders, no dues certificate
```

## Modules and DocTypes

| Module | DocTypes |
|---|---|
| **Lend Setup** | LoanLedger Settings (+ approval limits, classification rules), Lend Product (+ fees), Lend Credit Scorecard (+ rules) |
| **Lend Borrowers** | Lend Borrower (+ documents), Lend Group (+ members), Lend Collateral |
| **Lend Origination** | Lend Application (+ guarantors, collateral, score breakdown) |
| **Lend Servicing** | Lend Loan (+ instalments, fees, collateral), Lend Disbursement, Lend Repayment (+ allocation), Lend Restructure, Lend Accrual Run (+ entries) |
| **Lend Risk** | Lend Classification Log, Lend Provision Run (+ entries), Lend Penalty Waiver, Lend Write Off, Lend Collection Action |

The app has:
- 32 DocTypes
- 3 desk pages and 4 portal pages
- 10 reports and 9 print formats
- 8 email templates
- 8 number cards, 4 charts and the **LoanLedger** workspace

Every DocType carries a **Lend** prefix, so the app installs next to ERPNext 14's own loan module and the Frappe Lending app without clashing.

## Installation

Use the branch that matches your bench:

| Branch | Frappe and ERPNext | Python |
|---|---|---|
| [`version-16`](https://github.com/usama425/LoanLedger/tree/version-16) | v16 | 3.14 |
| [`version-15`](https://github.com/usama425/LoanLedger/tree/version-15) | v15 | 3.10 or newer |
| [`version-14`](https://github.com/usama425/LoanLedger/tree/version-14) | v14 | 3.10 or newer |

```bash
cd ~/frappe-bench
bench get-app erpnext --branch version-14      # if not installed yet
bench get-app https://github.com/usama425/LoanLedger --branch version-14

bench --site your-site.local install-app erpnext loan_ledger
bench --site your-site.local migrate
```

On install, LoanLedger adds:
- **Roles**: Lending Manager, Loan Officer, Credit Analyst and Collections Officer.
- **Read access** for those roles to the ERPNext records they work with (Customer, Company, Account, Cost Center, Branch and Mode of Payment). These are added as Custom DocPerms, and nothing is removed.
- **Custom fields**:
  - the loan and the loan transaction on **Journal Entry**
  - the borrower on **Customer**
- **Default settings**:
  - five asset classes with provision rates
  - approval limits for officers and analysts
  - the **Microfinance Standard** credit scorecard

## Getting started

1. **LoanLedger Settings → Set Up Accounts** creates the ledgers in your chart of accounts and fills the settings:
   - Loan Portfolio, Interest Receivable, Interest Income, Penalty Income and Fee Income
   - Provision for Loan Losses and the provision expense
   - bad debts and recoveries
2. Create your **products**: method, rate, frequency, limits, fees, penalties and the scorecard.
3. Add **borrowers**: verify their identity, add collateral and, for group lending, a **Lending Group**.
4. Take **applications**, then **Appraise**, **Approve** and **Create Loan**. Review the schedule and APR, submit to sanction, then **Disburse**.
5. Record **payments** from the loan or the **Collections Queue**. The nightly job does the rest.

To see it working first, use **LoanLedger Settings → Tools → Load Sample Data** (after ERPNext's setup wizard). It creates eight months of history through the real flows:
- products, a scorecard and a lending group
- eleven borrowers
- loans repaid on time, paid late, prepaid, settled early and left unpaid until they are non-performing
- a weekly group with one member behind
- a bullet harvest loan
- collection actions and a provision run

## The lending math

All of it lives in `loan_ledger/utils/calculations.py` and `scoring.py`. These are pure Python with no Frappe imports, covered by unit tests.

| | |
|---|---|
| **EMI** | `P·r·(1+r)ⁿ / ((1+r)ⁿ − 1)` with the periodic rate `r = annual / 100 / periods a year` |
| **Flat** | interest `P × rate × years`, spread evenly; principal `P / n` |
| **Equal principal** | principal `P / n`; interest on the opening balance of each period |
| **Bullet** | interest each period, all the principal at the end |
| **Rounding** | half up to the cent; the last instalment absorbs the difference, so principal always adds up and the balance closes at exactly 0 |
| **APR / effective rate** | the IRR of the borrower's cash flows (amount received after fees, then every instalment), found by bisection so it never diverges. The APR is `irr × periods a year`; the effective rate is `(1 + irr)^periods − 1` |
| **Broken-period interest** | `principal not yet due × rate × days / 365` since the last due date |
| **Prepayment tenure** | `n = ⌈−log(1 − P·r / A) / log(1 + r)⌉` keeps the instalment `A` |
| **Penalty** | `overdue base × penalty rate × days / 365`, for days after the due date plus the grace days, never charging a day twice |
| **Largest affordable loan** | the instalment formula solved for `P` given the borrower's capacity |
| **PAR(n)** | outstanding principal of loans more than `n` days past due ÷ total outstanding |

A 10% *flat* loan over a year costs about **18% APR**. The loan calculator shows the four methods side by side for the same rate.

## Accounting

| Event | Debit | Credit |
|---|---|---|
| Disbursement | Loan Portfolio (principal) | Cash/Bank (net), Fee Income (fees) |
| Instalment falls due (performing loan) | Interest Receivable | Interest Income |
| Repayment | Cash/Bank | Penalty Income, Interest Receivable (accrued part), Interest Income (the rest and settlement interest), Loan Portfolio (principal), Fee Income (prepayment fee) |
| Loan becomes non-performing | Interest Income | Interest Receivable (unpaid accrued interest) |
| Restructure (capitalising arrears) | Loan Portfolio | Interest Receivable |
| Provision run | Provision Expense | Provision for Loan Losses (and the reverse when less is needed) |
| Write-off | Provision for Loan Losses (up to the provision held), Bad Debts | Loan Portfolio, Interest Receivable |
| Recovery after write-off | Cash/Bank | Recoveries |

How the entries are kept in step with the loans:
- Every entry carries the loan and the transaction that made it. A LoanLedger Journal Entry can only be cancelled through that transaction, so the loan and the books never drift apart.
- If an account is of type Receivable, the borrower's customer becomes the party.
- Cost centers come from the loan or the company.

## Credit scoring

A scorecard is a list of bands per factor:

| Factor | Example bands |
|---|---|
| Age | under 18 → **decline**; 18–25 → 6; 25–55 → 10; over 70 → **decline**; unknown (business) → 6 |
| Debt-to-income | ≤ 30% → 25; 30–45% → 15; 45–60% → 5; over 60% → **decline** |
| Instalments paid on time | ≥ 95% → 20; 80–95% → 12; unknown (first loan) → 10 |
| Worst days past due | ≤ 15 → 10; 16–90 → 3; over 90 → **decline** |

The full scorecard also has:
- years in business or employment
- active loans
- collateral cover
- guarantors
- credit bureau score
- group membership
- identity verified

How a score is worked out:
- **Score** = points earned ÷ the best possible points, from 0 to 100.
- **Recommendation**: Approve from 70 and Refer from 50, both configurable. Any knockout declines the application whatever the score.
- If the debt-to-income is over the product's limit, an Approve is turned into a Refer.
- The breakdown is saved on the application, and the borrower's last score and grade are saved on the borrower.

## Arrears, NPAs and provisions

Default classes (edit them in the settings):

| Class | From days past due | Non-performing | Provision |
|---|---|---|---|
| Standard | 0 | no | 1% |
| Watch | 31 | no | 5% |
| Substandard | 91 | yes | 25% |
| Doubtful | 181 | yes | 50% |
| Loss | 366 | yes | 100% |

Every change of class is logged, and the **NPA Movement** report lists new NPAs and upgrades. A loan that becomes non-performing:
- has its unpaid accrued interest reversed
- stops accruing
- notifies its officer and the managers

## Borrower portal

| Page | For |
|---|---|
| `/loan-calculator` | Anyone: the schedule and true cost of a product's loan, fees included |
| `/apply-loan` | Signed-in users: profile, the loan, documents (PDF/JPG/PNG). Creates the borrower and submits the application |
| `/my-loans` | The borrower's loans with the amount due and the next instalment, plus applications and their outcome |
| `/my-loans/<loan>` | The schedule, the statement, the settlement figure for today, and PDF downloads (statement, schedule, no dues certificate) |

How the portal stays safe:
- Every endpoint finds the borrower from the login and touches only that borrower's records.
- Applications and the public calculator are rate-limited.
- A verified identity can't be edited from the portal.

## Roles and permissions

| Role | Can |
|---|---|
| Lending Manager | Everything: settings, products, sanction, disbursement, write-offs, provisions, any approval amount |
| Loan Officer | Borrowers, applications, loans (draft), repayments, collection actions; approves up to their limit |
| Credit Analyst | Borrowers and applications: appraisal and scoring, approval up to their limit |
| Collections Officer | Loans (read), repayments, collection actions, waivers (draft) |
| Accounts Manager | Disbursements, repayments, provision runs and write-offs; reports |

Use ERPNext's **User Permissions** on Branch to keep officers to their branch.

## Reports, pages and print formats

**Desk pages:**
- **Lending Cockpit**:
  - outstanding, PAR 1/30/90, NPA ratio and provision cover
  - twelve months of disbursed, due and collected
  - the portfolio by class and product
  - applications to decide, loans to disburse and the worst arrears
- **Collections Queue**: filter by bucket, branch or officer, then log actions and payments.
- **Loan Calculator**: any terms, the schedule, and the four methods compared.

**Reports:**

| Report | Shows |
|---|---|
| Lend Portfolio Summary | Loans, outstanding, overdue, PAR 30, NPA and provision by product, branch, officer, class, group or method |
| Lend Portfolio at Risk | Outstanding by ageing bucket with PAR 1, 30 and 90 |
| Lend Due List | Instalments to collect in a period (with earlier arrears), with phone numbers |
| Lend Collection Efficiency | Due against collected by month or week, and the share paid on time |
| Lend Disbursement Register | Every disbursement with fees and the amount paid out |
| Lend Repayment Register | Every payment and how it was applied |
| Lend Loan Statement | One loan's account line by line with the running balance |
| Lend NPA Movement | New NPAs, upgrades and moves between classes |
| Lend Provision Summary | Required against held provision by class |
| Lend Application Funnel | Applications, approval rate, average score and days to a decision |

**Print formats:**
- loan agreement (terms, APR, the full schedule, signatures)
- repayment schedule and loan statement
- no dues certificate and demand notice
- sanction letter, repayment receipt (amount in words) and disbursement voucher
- group collection sheet

## Automation

| When | What |
|---|---|
| 01:15 daily | Penalties, days past due, asset classes (with interest reversal on new NPAs), interest accrual per company, promises to pay |
| 07:30 daily | Due-date reminders and overdue notices to borrowers |
| 08:00 daily | Morning digest for lending managers |
| Monthly | Provision runs |

How the jobs behave:
- Each loan is handled on its own with a savepoint, so one bad record never stops the run.
- Missed days are caught up exactly: penalties remember the day they were last charged, and accruals remember which instalments they covered.
- Emails are optional: a failed email never stops the transaction that sent it.

## Running tests

```bash
bench --site your-site.local set-config allow_tests true
bench --site your-site.local run-tests --app loan_ledger
```

- **`tests/test_calculations.py`** has 32 tests and needs no database:
  - every schedule method, grace periods, rounding and month-end dates
  - holidays, APR via IRR, allocation orders and foreclosure quotes
  - days past due, penalties, classification with the upgrade rule, provisioning
  - affordability, PAR and the scorecard with knockouts and unknown values
- **Integration tests** need a company from ERPNext's setup wizard and a fiscal year covering the last six months. They are skipped without one. They cover:
  - scoring and approval limits
  - disbursement and repayment entries
  - accrual against payment
  - prepayment and its cancellation
  - settlement and reopening
  - the daily job (penalty, NPA, no accrual)
  - provision and write-off with recovery
  - protected Journal Entries

## Project structure

```
loan_ledger/
├── loan_ledger/
│   ├── hooks.py              # Journal Entry guard, portal routes, scheduler, jinja helpers
│   ├── api.py                # desk endpoints: accounts setup, previews, decisions, cockpit, collections
│   ├── portal.py             # borrower portal: products, calculator, applying, my loans, PDFs
│   ├── install.py            # roles, custom fields, read access, classes, limits, scorecard
│   ├── tasks.py              # nightly, reminders, digest, monthly provisions
│   ├── utils/
│   │   ├── calculations.py   # pure: schedules, APR, allocation, arrears, classes, affordability
│   │   ├── scoring.py        # pure: scorecards
│   │   ├── servicing.py      # schedules on loans, sanction, disbursement, repayments, settlement
│   │   ├── accruals.py  risk.py  restructure.py  origination.py  collections.py  borrowers.py
│   │   └── accounting.py  emails.py  jinja.py  notify.py  reports.py  demo.py
│   ├── lend_setup/  lend_borrowers/  lend_origination/  lend_servicing/  lend_risk/
│   ├── www/                  # borrower portal pages
│   ├── templates/emails/     # 8 email templates
│   ├── public/               # desk and portal styles, shared JS
│   └── tests/
├── pyproject.toml
└── README.md
```

## Technical highlights

- **Exact money math**:
  - half-up rounding, with the last instalment absorbing the difference
  - an IRR solver that cannot diverge
  - month-end anchoring
  - holiday shifting that doesn't drift the calendar
  - all unit-tested without a database
- **Accrual accounting done properly**: interest is booked when it falls due, payments clear the receivable before they touch income, and income recognition stops (and reverses) on non-performing loans.
- **Reversible by design**: repayments, prepayments, settlements, restructures and write-offs store a snapshot of the schedule, so cancelling one restores the loan exactly. Cancellations must happen in order.
- **Batch jobs that survive**: a savepoint per loan, catch-up for missed days, and idempotent accruals (each instalment once).
- **Version-checked**: DocTypes, fields, hooks and APIs were checked against Frappe and ERPNext v14, v15 and v16 source, with per-branch pins.

## Roadmap

- [ ] Savings accounts and compulsory savings for group members
- [ ] Mobile money collections (M-Pesa style) with automatic matching
- [ ] Variable rates linked to a benchmark
- [ ] Credit bureau reporting files
- [ ] SMS reminders through an SMS gateway

## Screenshots

_Add screenshots of the Lending Cockpit, the loan form with its schedule, the Collections Queue and the borrower portal here._

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, code style and how to run the tests, and use the [issue forms](https://github.com/usama425/LoanLedger/issues/new/choose) to report a bug or request a feature.

Security problems should be reported privately as described in [SECURITY.md](SECURITY.md).

## License

MIT. See [license.txt](license.txt).
