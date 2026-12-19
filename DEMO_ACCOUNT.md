# StrideLease demo account

The demo account is created locally or in a deployment environment by running the
`seed_demo_account` management command. It is intentionally separate from normal
user accounts and owns its own sample records.

## Create or refresh the demo account

PowerShell:

```powershell
$env:STRIDELEASE_DEMO_PASSWORD = "Choose-A-Strong-Demo-Password"
python manage.py seed_demo_account
```

macOS / Linux:

```bash
export STRIDELEASE_DEMO_PASSWORD='Choose-A-Strong-Demo-Password'
python manage.py seed_demo_account
```

For Render, add `STRIDELEASE_DEMO_PASSWORD` as a service environment variable and
deploy. The build command runs the seeder after migrations when this variable is
non-empty; without it, demo seeding is skipped. Each deployment refreshes the
demo records and sets the account password to the configured value. No Render
Shell access is needed.

Sign in through the Property Manager account type with:

- Email: `demo@stridelease.local`
- Username: `stridelease-demo`
- Password: the value assigned to `STRIDELEASE_DEMO_PASSWORD`

The command is safe to rerun: it refreshes the named demo records instead of
creating another copy. It does not delete or modify records belonging to other
accounts. Use a strong password and do not publish the demo password in source
control or expose a writable demo account on a public production deployment.

## Included sample data

- Cedar Grove Residences with twelve units across occupied, expiring, and vacant statuses.
- Seven sample tenants and eleven leases across the twelve units, including two approaching expiry.
- Rent-payment activity spanning today and the previous two days, plus a pending
  payment.
- Three recent operating expenses.
- Six open, in-progress, and completed maintenance requests, with maintenance history.
- One recent payment record for each leased unit, including a pending and overdue payment.
- A sample renewal reminder and account notification preferences.

The current maintenance model does not have a dedicated scheduled-date field.
The two planned visits therefore appear as dates in their request details; they
are demonstration notes, not calendar appointments or automated schedules.
All names, contact details, and transactions are fictional.
