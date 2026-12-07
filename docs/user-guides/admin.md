# Administrator quick-start

The first administrator is created on the server with `python manage.py create-admin`.

| Page | What you do there |
| --- | --- |
| **Overview** | Registrations, top-ups, fares, cash, refunds and open exceptions at a glance |
| **Approvals** | Approve or reject new bus operators and buses |
| **Routes & fares** | Create routes and stages, edit the stage-to-stage fare table. Every change is versioned and written to the audit log |
| **Users** | Search, suspend or reactivate users; reset a password (the user must change it at next sign-in) |
| **Exceptions** | Journeys open past the time limit, same-stage exits, missing fares and passenger disputes. Charge a stage, release the hold or refund, and write a note for the audit log |
| **Transactions** | Every wallet change. The ledger cannot be edited |
| **Payouts** | Record payout batches to operators (5% commission and 2% levy are shown) and export the monthly tax report |
| **Notifications** | Email delivery log; retry failed emails |
| **Settings** | System settings such as the journey time limit and low-balance alert, plus the audit log |

Good practice: resolve exceptions daily so passengers' held money is not kept longer than needed.
