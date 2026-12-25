# Sample review

The spec under review was written for this sample. No customer is involved.

> **Export invoices.** Users should be able to export their invoices. The file should open in Excel. Large exports must not slow down the app. Only admins can export. Add a button to the invoices page.

## Open questions

1. Which format: CSV or XLSX? "Opens in Excel" fits both, and they treat dates and long numbers differently.
2. Which invoices: all, or the ones matching the current filter?
3. Which columns, in what order, with which headings?
4. What is "large"? Give a number of rows and a time limit.
5. Does a large export arrive in the page, or later by mail?
6. Which currency and date format, the user's or the account's?
7. Does "admin" mean the account owner too?
8. What does a user who is not an admin see: no button, or a disabled one?
9. Should an export be recorded, since it takes customer data out of the system?

## Tests to agree on before work starts

1. A non-admin who calls the export address directly is refused.
2. An invoice number with leading zeros survives a round trip through Excel.
3. A customer name with a comma, a quote and an accent stays in one cell.
4. An export at the agreed row limit finishes in the agreed time while another user loads the page.
5. With a filter on, the file holds exactly the filtered rows.
