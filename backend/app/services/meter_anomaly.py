"""Explain high consumption using recent verified intervals for one meter."""

from decimal import Decimal
from statistics import median

from sqlalchemy import select

from app.core.exceptions import AppError
from app.models.operational_control import MeterReading
from app.schemas.operational_control import MeterConsumptionAssessment
from app.services.meter_assignments import assignment_for_interval
from app.services.meter_billing import effective_readings


MIN_PERIODS = 6
MAX_PERIODS = 12


def assess_consumption(commodity, consumption: Decimal, period_days: int,
                       intervals: list[tuple[int, Decimal]], *,
                       minimum_increase_per_30_days: Decimal) -> MeterConsumptionAssessment:
    # Normalize intervals within 20 percent of the current duration to the same number of days.
    comparable = [quantity * period_days / days for days, quantity in intervals
                  if days > 0 and quantity >= 0 and period_days * 4 <= days * 5 <= period_days * 6]
    facts = dict(commodity=commodity, consumption=consumption, period_days=period_days, compared_periods=len(comparable))
    if len(comparable) < MIN_PERIODS:
        return MeterConsumptionAssessment(status='INSUFFICIENT_HISTORY', reason='TOO_FEW_PERIODS', **facts)
    typical = median(comparable)
    increase = consumption - typical
    meets_minimum = increase * 30 >= minimum_increase_per_30_days * period_days
    facts.update(typical_consumption=typical.quantize(Decimal('0.0001')),
                 minimum_increase_per_30_days=minimum_increase_per_30_days)
    if typical == 0:
        return MeterConsumptionAssessment(
            status='HIGH_CONSUMPTION' if meets_minimum else 'WITHIN_RANGE',
            reason='ZERO_BASELINE_SPIKE' if meets_minimum else 'ZERO_BASELINE_BELOW_MINIMUM',
            **facts,
        )

    deviation = median(abs(quantity - typical) for quantity in comparable)
    spike = (meets_minimum and increase >= typical * Decimal('0.25')
             and increase * Decimal('0.6745') > deviation * Decimal('3.5'))
    return MeterConsumptionAssessment(
        status='HIGH_CONSUMPTION' if spike else 'WITHIN_RANGE', reason='SPIKE' if spike else 'NO_SPIKE',
        increase_percent=(increase / typical * 100).quantize(Decimal('0.1')), **facts,
    )


def assess_reading(session, meter, reading, *, minimum_increase_per_30_days: Decimal) -> MeterConsumptionAssessment:
    history = session.scalars(select(MeterReading).where(
        MeterReading.meter_id == reading.meter_id,
        MeterReading.tenant_id == reading.tenant_id,
        MeterReading.site_id == reading.site_id,
        MeterReading.building_id == reading.building_id,
        MeterReading.read_on < reading.read_on,
    ).order_by(MeterReading.read_on.desc()).limit(MAX_PERIODS + 1)).all()
    if not history or history[0].status != 'VERIFIED':
        return MeterConsumptionAssessment(status='INSUFFICIENT_HISTORY', reason='NO_PREVIOUS_READING', commodity=meter.commodity)

    try:
        assignment = assignment_for_interval(session, meter, history[0].read_on, reading.read_on)
    except AppError as error:
        if error.code != 'ERR-METER-ASSIGNMENT':
            raise
        assignment = None
    if assignment is None or assignment.unit_id != reading.unit_id or history[0].unit_id != reading.unit_id:
        return MeterConsumptionAssessment(status='INSUFFICIENT_HISTORY', reason='ASSIGNMENT_BOUNDARY', commodity=meter.commodity)

    relevant = [row for row in history if row.read_on >= assignment.valid_from]
    effective = effective_readings(session, [reading, *relevant])
    intervals = [((end.read_on - start.read_on).days, effective[end.id].consumption)
                 for end, start in zip(relevant, relevant[1:])
                 if end.status == start.status == 'VERIFIED' and end.unit_id == start.unit_id == reading.unit_id]
    return assess_consumption(meter.commodity, effective[reading.id].consumption,
                              (reading.read_on - history[0].read_on).days, intervals,
                              minimum_increase_per_30_days=minimum_increase_per_30_days)
