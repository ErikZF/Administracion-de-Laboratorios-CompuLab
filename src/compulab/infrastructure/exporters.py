"""Payroll export adapters for Becas."""

import csv
from decimal import ROUND_HALF_UP, Decimal
import io

from compulab.domain.entities import MonthlyPayrollLine
from compulab.domain.ports import ExportedPayrollArtifact
from compulab.domain.value_objects import Money


def _format_hours(hours: Decimal) -> str:
    """Hours with at most two decimals and never in exponent notation (e.g. 0E-27)."""
    return format(hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize(), "f")


class CsvBecasFileExporter:
    """Exports consolidated monthly payroll lines as a CSV artifact."""

    def export_monthly_payroll(
        self,
        year: int,
        month: int,
        lines: tuple[MonthlyPayrollLine, ...],
        total_payout: Money,
    ) -> ExportedPayrollArtifact:
        """Generate a CSV payload and metadata reference for Becas."""
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(
            [
                "assistant_id",
                "assistant_name",
                "category",
                "regular_hours",
                "surcharge_hours",
                "unpaid_excess_hours",
                "base_rate",
                "surcharge_rate",
                "total_pay",
                "currency",
            ]
        )
        for line in lines:
            writer.writerow(
                [
                    line.assistant_id,
                    line.assistant_name,
                    line.category.value,
                    _format_hours(line.regular_hours),
                    _format_hours(line.surcharge_hours),
                    _format_hours(line.unpaid_excess_hours),
                    str(line.base_rate.amount),
                    str(line.surcharge_rate.amount),
                    str(line.total_pay.amount),
                    line.total_pay.currency,
                ]
            )
        writer.writerow(
            [
                "TOTAL",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                str(total_payout.amount),
                total_payout.currency,
            ]
        )

        filename = f"becas_payroll_{year:04d}_{month:02d}.csv"
        reference = f"becas://{year:04d}/{month:02d}/{filename}"
        return ExportedPayrollArtifact(
            reference=reference,
            filename=filename,
            content=buffer.getvalue(),
            content_type="text/csv",
        )
