# Hotel Effectiveness API Notes

These are working notes for setting up Hotel Effectiveness data pulls for the BI dashboard.

## Source Docs

- [HE: 3rd Party API Overview](https://hoteleffectivenesshelp.zendesk.com/hc/en-us/articles/47036282943899-HE-3rd-Party-API-Overview)
- [HE: GetLabor - Details](https://hoteleffectivenesshelp.zendesk.com/hc/en-us/articles/46800157939739-HE-GetLabor-Details)
- [HE: GetEmployees - Details](https://hoteleffectivenesshelp.zendesk.com/hc/en-us/articles/48922029706651-HE-GetEmployees-Details)
- [HE: GetCleans - Details](https://hoteleffectivenesshelp.zendesk.com/hc/en-us/articles/48921603260315-HE-GetCleans-Details)
- [HE: GetRevenue - Details](https://hoteleffectivenesshelp.zendesk.com/hc/en-us/articles/51774887675803-HE-GetRevenue-Details)

## What The API Does

Hotel Effectiveness exposes raw data from the Labor Management System through HTTP GET requests.

The available API methods documented so far are:

- `GetLabor`: actual labor, realtime standard labor/plans, forecast standard labor, and scheduled shifts
- `GetEmployees`: employee list for a specific hotel
- `GetCleans`: housekeeping clean details by employee and/or clean type
- `GetRevenue`: actual and forecasted revenue data

Each call pulls data for one hotel at a time.

## Where To Find Account-Specific Setup

The public help docs explain the methods and parameters, but they do not expose a complete copy-paste base API URL.

The best place to get the exact endpoint format is inside Hotel Effectiveness:

1. Log in to Hotel Effectiveness.
2. Go to `Reports > Export Data & API`.
3. Open `Hotel List` to find each six-digit Hotel Effectiveness hotel ID.
4. Open `API Viewer`.
5. Pick a hotel, date range, method, and parameters.
6. Run a test pull.
7. Copy the generated request URL or endpoint pattern.

The API Viewer is also useful because it returns the raw XML response, which can be used as a sample payload while building the BI pipeline.

### Current Discovery: API Viewer Not Visible

When checking `Reports > Export Data & API`, the current user only sees an option to select an Excel/CSV report.

The public Hotel Effectiveness docs say the API Viewer should be available inside this same `Export Data & API` area. If only Excel/CSV reports are visible, the most likely explanation is that the user has report/export access but does not have API access enabled.

Admin/support ask:

- Confirm that the user has Web Services/API access enabled.
- If this is a third-party/API-only user, confirm the user type is `3rd Party Integration`.
- Confirm the user is assigned to the needed hotels.
- Confirm the user has no department filters.
- Confirm the user can see wages, because the raw API data includes wage fields.
- Confirm whether API access must be separately subscribed/enabled for the hotel/account.

Suggested message to send to the Hotel Effectiveness account admin or support:

```text
I can access Reports > Export Data & API, but I only see Excel/CSV report export options. I do not see API Viewer, Hotel List, or API endpoint details.

Can you confirm that my user has Web Services/API access enabled for Hotel Effectiveness? The API docs say API users need access to the API Viewer inside Export Data & API, must have the assigned hotels, cannot have department filters, and must be able to see wages.

If needed, please set up my user as a 3rd Party Integration user for the hotels we want to include in BI reporting.
```

## Authentication

For `GetLabor`, `GetEmployees`, and `GetCleans`, the docs say to send the Hotel Effectiveness username and password as Basic Auth headers.

That means credentials should be sent in the request header, not as URL parameters.

The header should look like this:

```text
Authorization: Basic <base64(username:password)>
```

For `GetRevenue`, the docs mention a bearer token:

```text
Authorization: Bearer <token>
```

Open item: confirm where/how the `GetRevenue` bearer token is generated. The public article says the token can expire after one hour, but does not show the token-generation endpoint.

## API Limits

Known limits:

- Pull only; no updates/writes.
- One hotel per request.
- Maximum 31 days per request.
- Maximum 20,000 records per request.
- Daily API usage is monitored and limited.

Pipeline implication: pulls should be chunked by hotel and date window. For high-volume data, use smaller date ranges than 31 days to avoid the 20,000-record limit.

## Hotel IDs

Each request needs a six-digit Hotel Effectiveness hotel ID.

Hotel IDs are available inside:

```text
Reports > Export Data & API > Hotel List
```

## GetLabor

`GetLabor` returns labor records for a specific hotel and date range.

### Required Parameters

| Parameter | Description |
| --- | --- |
| `locationid` | Six-digit Hotel Effectiveness hotel ID |
| `startdate` | Start date in `YYYY-MM-DD` format |
| `enddate` | End date in `YYYY-MM-DD` format |
| `datatype` | One or more labor data type codes |

### Data Type Codes

| Code | Meaning |
| --- | --- |
| `1` | Actual labor |
| `2` | Realtime standard labor / plans |
| `3` | Forecast standard labor |
| `6` | Scheduled shifts |

Multiple data types can be requested in one call by separating them with commas and no spaces:

```text
datatype=1,2,6
```

### Optional Parameters

| Parameter | Description |
| --- | --- |
| `salariedfilter` | Blank = all, `1` = salaried only, `0` = hourly only |
| `contractorfilter` | Blank = all, `1` = contractors only, `0` = non-contractors only |
| `schedstatusfilter` | Schedule status filter: `0` = pending, `1` = published, `3` = denied |

### Example PowerShell Pull

Replace `PASTE_API_VIEWER_BASE_URL_HERE` with the base URL/pattern copied from Hotel Effectiveness API Viewer.

```powershell
$baseUrl = "PASTE_API_VIEWER_BASE_URL_HERE"
$locationId = "104609"

$pair = "{0}:{1}" -f $env:HE_USERNAME, $env:HE_PASSWORD
$basic = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes($pair))

$headers = @{
  Authorization = "Basic $basic"
}

$uri = "$baseUrl/GetLabor?locationid=$locationId&startdate=2026-07-01&enddate=2026-07-07&datatype=1,2,6"

Invoke-RestMethod -Method GET -Uri $uri -Headers $headers -OutFile "hotel_effectiveness_labor.xml"
```

### Useful Fields

Important fields for BI modeling include:

- `locationid`
- `hotelname`
- `datatypecode`
- `datatypename`
- `date`
- `eeid1`
- `eeid2`
- `eename1`
- `contractorind`
- `salariedind`
- `division`
- `dept`
- `positionname`
- `positioncode`
- `category`
- `winlossind`
- `plantype`
- `planname`
- `startdatetime`
- `stopdatetime`
- `lunchminutes`
- `hours`
- `wages`
- `lastchangedtime`

## GetEmployees

`GetEmployees` returns employees for a specific hotel.

This should probably become a dimension table in the BI model.

### Required Parameters

The docs list these parameter concepts:

| Parameter Concept | Description |
| --- | --- |
| Location ID | Six-digit Hotel Effectiveness hotel ID |
| Active as of Date | Optional active date filter in `MM/DD/YYYY` format |
| Hire Start Date | Hire date range start in `MM/DD/YYYY` format |
| Hire End Date | Hire date range end in `MM/DD/YYYY` format |
| Term Start Date | Termination date range start in `MM/DD/YYYY` format |
| Term End Date | Termination date range end in `MM/DD/YYYY` format |

Open item: confirm the exact query parameter names from API Viewer, because the public article describes these with labels instead of exact parameter names.

### Useful Fields

Important fields for BI modeling include:

- `locationid`
- `hotelname`
- `eeid1`
- `eeid2`
- `card1`
- `lastname`
- `firstname`
- `hiredate`
- `termdate`
- `homedivision`
- `homedept`
- `homeposition`
- `homepositioncode`
- `contractorind`
- `salariedind`
- `baserate`
- `eep_username`
- `eep_status_name`
- `modifiedon`

Some additional configurable employee fields may appear if enabled in Hotel Effectiveness.

## GetCleans

`GetCleans` returns housekeeping clean details entered through Night Audit Entry.

This is likely useful for housekeeping productivity metrics, such as cleans per labor hour or rooms cleaned by employee.

### Required Parameters

| Parameter Concept | Description |
| --- | --- |
| Location ID | Six-digit Hotel Effectiveness hotel ID |
| Start Date | Start date in `YYYY-MM-DD` format |
| End Date | End date in `YYYY-MM-DD` format |
| Summary Type | Clean summary detail code |

Open item: confirm exact query parameter names and available summary type codes from API Viewer.

### Useful Fields

Important fields for BI modeling include:

- `locationid`
- `hotelname`
- `date`
- `eeid1`
- `eeid2`
- `eename1`
- `varid`
- `otheevar_name`
- `cleans`

## GetRevenue

`GetRevenue` returns actual and forecasted revenue data.

This endpoint appears to use bearer-token authentication instead of Basic Auth.

### Required Parameters

| Parameter | Description |
| --- | --- |
| `hotelID` | Hotel Effectiveness hotel ID |
| `startDate` | Start date in `YYYY-MM-DD` format |
| `endDate` | End date in `YYYY-MM-DD` format |

### Optional Parameters

| Parameter | Description |
| --- | --- |
| `dataType` | `actual`, `forecast`, or `both`; defaults to actual if blank |

### Useful Fields

Important fields for BI modeling include:

- `Date`
- `dataType`
- `hotelID`
- `hotelName`
- `variableType`
- `variableID`
- `variableName`
- `Value`
- `lastDateModified`

## Initial BI Modeling Thoughts

Likely starting tables:

| Table | Source |
| --- | --- |
| `dim_hotel` | Hotel List / derived from all pulls |
| `dim_employee` | `GetEmployees` |
| `fact_labor_actual` | `GetLabor` where `datatypecode = 1` |
| `fact_labor_plan` | `GetLabor` where `datatypecode = 2` |
| `fact_labor_forecast` | `GetLabor` where `datatypecode = 3` |
| `fact_schedule` | `GetLabor` where `datatypecode = 6` |
| `fact_housekeeping_cleans` | `GetCleans` |
| `fact_revenue` | `GetRevenue` |

Useful first dashboard metrics:

- Actual labor hours by hotel, department, position, and date
- Actual wages by hotel, department, position, and date
- Scheduled hours vs actual hours
- Standard/plan hours vs actual hours
- Labor cost by revenue
- Housekeeping cleans per labor hour
- Overtime and contractor usage

## Open Questions

- What is the exact API base URL from API Viewer?
- What are the exact query parameter names for `GetEmployees`?
- What are the available `GetCleans` summary type codes?
- How is the `GetRevenue` bearer token generated?
- Which hotels should be included in the first dashboard build?
- What refresh cadence is safe given daily API limits?
- Where should raw XML/JSON files land before transformation?
