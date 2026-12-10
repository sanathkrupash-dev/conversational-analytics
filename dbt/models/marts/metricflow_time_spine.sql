-- Daily calendar the dbt semantic layer (MetricFlow) needs for time-based metrics.
-- Covers the dataset (Sep 2016 to Dec 2017) with room on both sides.
{{ dbt.date_spine(
    datepart="day",
    start_date="cast('2016-01-01' as date)",
    end_date="cast('2019-01-01' as date)"
) }}
