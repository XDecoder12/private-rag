
from generation.analytics import calculate_yoy


def test_calculate_yoy():
    records = [
        {"year": "2021-22", "value": 5317618, "unit": "INR Million"},
        {"year": "2022-23", "value": 6848292, "unit": "INR Million"},
        {"year": "2023-24", "value": 6430370, "unit": "INR Million"},
        {"year": "2024-25", "value": 6632623, "unit": "INR Million"},
        {"year": "2025-26", "value": 6622473, "unit": "INR Million"},
    ]

    results = calculate_yoy(records)

    # Display calculated results
    for result in results:
        print(result)

    # Validate calculations
    assert len(results) == 5
    assert results[0]["yoy_percentage"] is None
    assert results[1]["yoy_percentage"] == 28.78
    assert results[2]["yoy_percentage"] == -6.10
    assert results[3]["yoy_percentage"] == 3.15
    assert results[4]["yoy_percentage"] == -0.15
