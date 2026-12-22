# Sensor helpers

Some source sensors need a small template helper before Spot of Shade can read
them as power. Create each helper under *Settings → Devices & services →
Helpers* as *Template → Sensor*, with the unit `W`, the device class `power` and
the state class `measurement`.

## Power from voltage and current

If a PV input reports only voltage and current, multiply the matching pair from
that input. Do not pair values from different inputs or use values from the whole
system. The result is DC input power, not the inverter's AC output. When several
strings share one input, their values are already combined; only inputs the
inverter reports separately stay separate.

For the sharpest picture, give each PV input its own helper and its own service.
A sensor that sums the whole system still works, but unshaded strings dilute every
reading and flatten partial shading. Do not sum the helpers into one sensor for
the heatmap. Use each helper as the source of its own service. Each service
keeps its own image and white point; set its upper limit to the power that one
input can deliver, not the whole system.

Replace the two source entities and the name. The state template holds the last
value for 60 seconds. `now()` makes Home Assistant re-evaluate it at each minute
boundary, even when neither source changes. Keep `{% set _ = now() %}` as the
first line: the condition below can short-circuit before reaching another call
to `now()`, so this line is what registers the clock dependency.

```jinja
{% set _ = now() %}
{% set voltage = states('sensor.pv_input_1_voltage') | float(0) %}
{% set current = states('sensor.pv_input_1_current') | float(0) %}
{% if this is defined
      and this.last_updated is defined
      and this.state not in ['unknown', 'unavailable']
      and (now() - this.last_updated).total_seconds() < 60 %}
  {{ this.state }}
{% else %}
  {{ (voltage * current) | round(1) }}
{% endif %}
```

Under *Additional options*, set the availability template so a missing, unknown
or unavailable source does not become `0 W`:

```jinja
{{ has_value('sensor.pv_input_1_voltage')
   and has_value('sensor.pv_input_1_current') }}
```

The 60-second check is also the rate limit. The template runs whenever voltage
or current changes, but inside a minute it returns the value already held, so
those evaluations do not become new states. Without that check, each change
would become a new state: when the voltage and current sensors of one device
each deliver a value every 10 seconds, together they would produce up to twelve
new states per minute and up to twelve rows in the recorder database. The helper
does not change from one numeric value to another more than once per minute.
Becoming unavailable or available again changes the state immediately and is
not held back. The limit applies to the helper's recorder history, not to that
of its two source sensors; exclude those separately if their history is not
needed elsewhere. Spot of Shade samples at most once per minute anyway, so this
fits its cadence.

## Battery charge and discharge from one signed sensor

A battery that reports charge and discharge in one signed value (charge
positive, discharge negative) needs one helper per direction. Create one service
per helper; each helper turns its direction into a positive number. This is the
whole state template of the discharge helper:

```jinja
{{ max(0, -(states('sensor.battery_power') | float(0))) }}
```

and this the one of the charge helper:

```jinja
{{ max(0, states('sensor.battery_power') | float(0)) }}
```

The parentheses around the filtered value matter: `-states(...) | float(0)`
tries to negate the string. The direction a helper does not measure reports
`0 W`, so the discharge map shows measured `0 W` cells at the sun positions
where the battery was charging - faint, and honest: the sun was there, nothing
was discharged.

## Solar power used directly in the house

An inverter output sensor reports what the inverter delivers after the battery:
the battery's discharge plus solar power that passes the inverter directly into
the house. Subtracting the discharge gives that direct share, but two pitfalls
distort it. While the grid meter shows a negative import (export), the inverter
output contains solar power that is fed into the grid rather than used in the
house, so the simple difference counts the export as direct use. And an idle
inverter often reports a few watts of standby, which would paint a faint layer
over every sun position.

The state template below limits the direct share to the house consumption using
the grid import sensor (positive import, negative export) and drops the standby
below 15 W. Replace the three entity ids and adjust the threshold to the
inverter's standby.

The state template holds the last value for 60 seconds, like the voltage and
current helper above. Keep `{% set _ = now() %}` as the first line so the
condition evaluates the clock and the 60-second window expires without a source
change.

```jinja
{% set _ = now() %}
{% set inverter = states('sensor.inverter_output') | float(0) %}
{% set discharge = states('sensor.battery_discharge') | float(0) %}
{% set grid = states('sensor.grid_import') | float(0) %}
{% if this is defined
      and this.last_updated is defined
      and this.state not in ['unknown', 'unavailable']
      and (now() - this.last_updated).total_seconds() < 60 %}
  {{ this.state }}
{% else %}
  {% set direct = [[inverter - discharge, inverter + grid] | min, 0] | max %}
  {{ direct if direct >= 15 else 0 }}
{% endif %}
```

The availability template has to name all three sources:

```jinja
{{ has_value('sensor.inverter_output')
   and has_value('sensor.battery_discharge')
   and has_value('sensor.grid_import') }}
```

With a positive grid import, `inverter + grid` is larger than
`inverter - discharge`, so the minimum is the simple difference. With a
negative grid import, it caps the direct share at what the house actually
consumed. The three sources report at different intervals; the 60-second hold
keeps their short timing differences from becoming extra states and recorder
rows, and limits the helper to one new numeric value per minute. Availability
changes pass immediately. Short spikes are most visible where battery discharge
and direct solar are similar, and are a property of the source data, not a
fault of the template.
