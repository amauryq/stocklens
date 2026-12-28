# AAI screening template

`AAI_Screening_Template.xlsx` is a synthetic workbook showing the exact canonical
headers expected by the AAI screening motor. It is not an InvestingPro export
and its rows are fictional.

The motor is calibrated to InvestingPro exports. A Finbox or other provider can
only be used after mapping its fields to these exact headers and verifying that
percentage values are decimal fractions (`0.24` means 24%). Results from another
provider should be treated as unvalidated unless the mapping and data
conventions have been checked.
