from typing import Any


def calculate_yoy(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Calculate year-on-year changes from verified financial records.

    Required keys: year, value, unit.
    Optional keys: filename, page.
    """
    financial_data = {}

    for record in records:
        year = str(record["year"]).replace("FY ", "").strip()
        value = float(record["value"])
        unit = record.get("unit", "Unknown")

        if value <= 0:
            raise ValueError(f"Invalid revenue value for FY {year}")
        if year in financial_data:
            raise ValueError(f"Duplicate financial year: {year}")

        try:
            start_year, end_year = map(int, year.split("-"))
        except (ValueError, AttributeError):
            raise ValueError(f"Invalid financial year format: {year}")

        if end_year != (start_year + 1) % 100:
            raise ValueError(f"Invalid financial year range: {year}")

        financial_data[year] = {
            "start_year": start_year,
            "revenue": value,
            "unit": unit,
            "filename": record.get("filename"),
            "page": record.get("page"),
        }

    sorted_years = sorted(
        financial_data,
        key=lambda year: financial_data[year]["start_year"],
    )

    results = []
    for index, year in enumerate(sorted_years):
        current = financial_data[year]

        if index == 0:
            absolute_change = None
            yoy_percentage = None
        else:
            previous_year = sorted_years[index - 1]
            previous = financial_data[previous_year]

            if current["start_year"] != previous["start_year"] + 1:
                raise ValueError(
                    f"Cannot calculate YoY between FY {previous_year} "
                    f"and FY {year}: financial years are not consecutive."
                )
            if current["unit"] != previous["unit"]:
                raise ValueError(
                    f"Unit mismatch between FY {previous_year} and FY {year}"
                )

            absolute_change = current["revenue"] - previous["revenue"]
            yoy_percentage = absolute_change / previous["revenue"] * 100

        results.append({
            "financial_year": year,
            "revenue": current["revenue"],
            "absolute_change": absolute_change,
            "yoy_percentage": (
                round(yoy_percentage, 2)
                if yoy_percentage is not None else None
            ),
            "unit": current["unit"],
            "source": current["filename"],
            "page": current["page"],
        })

    return results
