"""Read-only UI interpretation of the existing bounded credit projection."""


def credit_presentation(row):
    balance = row["ai"]
    display = {"percent": None, "bar_percent": None, "included_overhang": False}
    if balance is not None:
        allowance = balance["included_allowance"]
        consumed = balance["included_consumed"]
        held = balance["included_reserved"]
        if balance["allowance_limit_type"] == "numeric" and allowance is not None:
            display["included_overhang"] = consumed + held > allowance
            if allowance > 0:
                # Exact integer arithmetic; never clamp the displayed percentage.
                percent = (100 * consumed + allowance // 2) // allowance
                display.update(percent=percent, bar_percent=min(percent, 100))
    return {**row, "credit_display": display}
