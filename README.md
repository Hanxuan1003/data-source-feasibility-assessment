# Data Source Feasibility Assessment

This repository contains my data source feasibility assessment for a recurring customer feedback ingestion pipeline. The assessment compares Amazon, Best Buy, and Yelp based on access, collection feasibility, metadata quality, update potential, maintainability, compliance risk, and customer insight value.

## Summary

The main finding is that **Best Buy is the strongest candidate for a small controlled validation**, but **none of the three sources should be treated as approved for production ingestion yet**.

Best Buy had the most practical evidence for a next-step technical test because review pages were accessible without login and exposed rich product-review fields across multiple sampled products. However, permission and storage rules still need to be confirmed before any recurring collection.

Amazon has the highest business value and strong product-review metadata, but I could not confirm an authorized review-level access path. Yelp is not recommended as the Phase I primary source because it is more focused on local service reviews, and its terms and API limitations make recurring review collection difficult without explicit permission.

## Repository Contents

| Path | Description |
|---|---|
| `report/` | Final assessment report summarizing the research, findings, and recommendation. |
| `scorecard/` | Evidence log and scorecard workbook with source-by-source observations and ratings. |
| `evidence/` | Screenshots and supporting evidence referenced in the evidence log. |
| `notes/` | Any additional research notes or supporting documentation. |

## Sources Reviewed

The assessment reviewed three potential data sources:

- **Amazon**: AirPods product pages, dedicated review pages, PA-API documentation, and Creators API access path.
- **Best Buy**: AirPods product/review pages, Best Buy public API documentation, and developer terms.
- **Yelp**: Business pages, Reviews API documentation, Terms of Service, and Open Dataset information.

## Key Findings

### Amazon

Amazon provides strong product-level context and high-value review metadata, including ASINs, ratings, review text, exact dates, Verified Purchase labels, product variants, and helpful-vote information.

However, the dedicated review page required sign-in during testing, and the available public API documentation did not confirm access to complete review-level text. Amazon should be revisited only if there is an authorized API, licensed provider, or approved data agreement.

### Best Buy

Best Buy showed the strongest evidence for a small validation test. Sampled pages exposed review text, ratings, reviewer names, relative posting times, Verified Purchaser or Incentivized labels, ownership duration, recommendation signals, helpfulness fields, customer images, and possible review identifiers.

The main unresolved issues are permission, storage rights, pagination behavior, exact timestamps, and long-term maintainability. Best Buy is recommended only as a controlled validation candidate, not as an approved production source.

### Yelp

Yelp provides useful customer feedback, but it is a weaker fit for this project because the reviews are mainly local-service or location-based rather than product-based.

The official API appears limited for full review-history collection, webpage scraping is restricted without permission, and the Open Dataset is static and intended for educational use. Yelp is not recommended as the primary Phase I source.

## Recommendation

The recommended next step is to run a small, permission-gated Best Buy validation.

The validation should:

- Use one Best Buy product page.
- Collect only a small sample, such as 20-50 review records.
- Confirm whether collection and storage are allowed before testing.
- Avoid bypassing access controls or using proxies.
- Check review fields, pagination behavior, duplicate risk, timestamp quality, and whether review identifiers are stable.

This assessment does not approve recurring ingestion or model-training use. It identifies the most reasonable next source to validate after the data-use boundary is confirmed.

## Files to Review First

For a quick review, start with:

1. `report/Data_Source_Feasibility_Assessment_final.pdf`
2. `scorecard/Evidence log and Scorecard.xlsx`
3. Screenshots in the `evidence/` folder

## Author

Hanxuan Zhang