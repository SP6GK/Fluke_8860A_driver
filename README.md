# Fluke 8860A Python driver

Python driver for the Fluke 8860A digital multimeter with the IEEE-488 (GPIB)
interface, option -005. It uses a Prologix GPIB-USB adapter by default. Other
adapters, such as those from NI and Keysight, can be used
[through PyVISA](#using-pyvisa), but this is **not yet tested on hardware**.

The 8860A predates SCPI, and I could not find a public copy of its remote
command list. The commands used here were found by experiment on a real meter.
They are listed [below](#gpib-commands) in case you want to use them from
another language or adapter.

## Features

- DC, AC and AC+DC voltage
- 2-wire and 4-wire resistance
- Autorange or fixed range
- Readings returned as `float`, in volts or ohms
- Over-range inputs, open leads and meter error codes raise an exception
- Connection check with `idn()`
- Prologix (default) or PyVISA connection

## Requirements

- Fluke 8860A with option -005 (IEEE-488 interface)
- Python 3.6 or later
- One of these connections:
  - Prologix GPIB-USB adapter (tested with firmware 6.107) and
    [pyserial](https://pypi.org/project/pyserial/) (tested with 3.5)
  - Another GPIB adapter, [PyVISA](https://pypi.org/project/PyVISA/) and a VISA
    library that supports the adapter (untested)

Tested on Linux only.

## Installation

```bash
pip install pyserial
```

Then copy `fluke_8860a.py` into your project. For adapters other than Prologix,
see [Using PyVISA](#using-pyvisa).

On Linux with a Prologix adapter, your user needs access to the serial port. On Debian and Ubuntu, add
yourself to the `dialout` group, then log out and back in:

```bash
sudo usermod -aG dialout $USER
```

## Quick start

```python
from fluke_8860a import Fluke8860A

with Fluke8860A("/dev/ttyUSB0", address=2) as dmm:
    print(dmm.idn())
    print(dmm.get_voltage(), "V")
```

Set `address` to the GPIB address of your meter. To print five DC voltage
readings using the default port and address, run:

```bash
python3 fluke_8860a.py
```

## Examples

### Voltage

```python
from fluke_8860a import Fluke8860A

with Fluke8860A() as dmm:
    dmm.set_meas_voltage()                  # DC, autorange
    print(f"DC:    {dmm.get_voltage():.6f} V")

    dmm.set_meas_voltage("DC", range_=20)   # fixed 20 V range
    print(f"DC:    {dmm.get_voltage():.4f} V")

    dmm.set_meas_voltage("AC")              # true RMS, AC coupled
    print(f"AC:    {dmm.get_voltage():.6f} V RMS")

    dmm.set_meas_voltage("ACDC")            # true RMS, including the DC part
    print(f"AC+DC: {dmm.get_voltage():.6f} V RMS")
```

### Resistance

```python
from fluke_8860a import Fluke8860A, Fluke8860AError

with Fluke8860A() as dmm:
    dmm.set_meas_resistance(wires=2)        # use wires=4 for low resistances
    try:
        print(f"{dmm.get_resistance():.3f} ohm")
    except Fluke8860AError as error:
        print("No valid reading:", error)   # for example, open leads
```

For 4-wire measurements, connect SENSE HI to the same side of the resistor as
INPUT HI, and SENSE LO to the same side as INPUT LO. Place the SENSE clips
closest to the resistor body.

As an example of the difference, a 1 ohm resistor read 1.73 ohm with 2 wires
and 0.991 ohm with 4 wires. The rest was test lead and contact resistance.

### Log readings to a CSV file

```python
import csv
import time

from fluke_8860a import Fluke8860A

with Fluke8860A() as dmm, open("log.csv", "w", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["time_s", "voltage_V"])
    dmm.set_meas_voltage("DC")
    start = time.time()
    for _ in range(10):
        voltage = dmm.get_voltage()
        writer.writerow([f"{time.time() - start:.2f}", voltage])
```

### Check that the meter is connected

```python
from fluke_8860a import Fluke8860A, Fluke8860AError

with Fluke8860A() as dmm:
    try:
        print("Connected:", dmm.idn())
    except Fluke8860AError as error:
        print("Meter not found:", error)
```

## Using PyVISA

> **Not yet tested on hardware.** This option was only checked with a simulated
> meter. If you try it, please open an issue and say whether it worked, and
> with which adapter.

Install PyVISA instead of pyserial:

```bash
pip install pyvisa
```

You also need a VISA library that supports your adapter, usually NI-VISA or
Keysight IO Libraries. Then select the `pyvisa` backend:

```python
from fluke_8860a import Fluke8860A

with Fluke8860A(backend="pyvisa", address=2) as dmm:
    print(dmm.idn())
    print(dmm.get_voltage(), "V")
```

This opens `GPIB0::2::INSTR`. If your adapter has a different name, pass the
full resource name instead. `address` is then ignored:

```python
from fluke_8860a import Fluke8860A

with Fluke8860A(backend="pyvisa", resource="GPIB1::2::INSTR") as dmm:
    print(dmm.get_voltage(), "V")
```

To list the resource names on your computer:

```python
import pyvisa

print(pyvisa.ResourceManager().list_resources())
```

All other methods work the same way with both backends. The exception is
`write()`: commands starting with `++` are for Prologix adapters only and raise
`ValueError` with PyVISA.

## Methods

| Method | Description |
|---|---|
| `Fluke8860A(port="/dev/ttyUSB0", address=2, backend="prologix", resource=None)` | Connect to the meter. Use it in a `with` block, or call `close()` yourself. `port` is for Prologix only, `resource` for PyVISA only. |
| `set_meas_voltage(coupling="DC", range_=None)` | Select voltage. `coupling` is `"DC"`, `"AC"` or `"ACDC"`. |
| `get_voltage()` | Return volts. Selects DC autorange if no voltage mode was set. |
| `set_meas_resistance(wires=2, range_=None)` | Select resistance. `wires` is `2` or `4`. |
| `get_resistance()` | Return ohms. Selects 2-wire autorange if no resistance mode was set. |
| `idn()` | Check that the meter responds, then return `"FLUKE,8860A,0,0"`. |
| `read()` | Return one reading in the present mode, without the over-range check. |
| `read_raw()` | Return one reading as the meter's original text, e.g. `"+1.00956E+00"`. |
| `write(command)` | Send a raw command to the meter, or to a Prologix adapter if it starts with `++`. |
| `clear()` | Send a GPIB device clear. |
| `local()` | Return control to the front panel. |
| `close()` | Return control to the front panel and close the connection. |

`range_=None` selects autorange. Otherwise, pass the largest value you expect
and the driver picks the smallest range that covers it. For example,
`range_=12` selects the 20 V range.

| Measurement | Ranges |
|---|---|
| Voltage | 200 mV, 2 V, 20 V, 200 V, 1000 V |
| Resistance | 200 ohm, 2 k, 20 k, 200 k, 2 M, 20 M |

The driver does not check the meter's input limits. AC inputs in particular are
limited to 700 V RMS. See the operator manual before measuring high voltages.

### Errors

`Fluke8860AError` is raised when:

- the meter does not answer
- the input is over range, or the leads are open in resistance mode
- the meter returns an error code

Invalid arguments raise `ValueError`. Other connection problems raise
`serial.SerialException` with Prologix, or usually
`pyvisa.errors.VisaIOError` with PyVISA.

## Good to know

- **Speed:** a reading takes about 0.4 s. Changing the mode or range takes
  about 2 to 4 s, because the driver discards the first two readings.
- **AC settling:** if you switch to AC while a DC voltage is connected, the
  first few readings can still be wrong. Discard them.
- **AC range:** use autorange or the lowest range that fits. Higher ranges read
  low on small signals: 188 mV read 183 mV on the 20 V range.
- **Open inputs:** a slowly drifting voltage with nothing connected is normal
  on the low DC ranges.
- **`idn()`:** the 8860A has no `*IDN?` command. The driver takes a reading and
  checks its format, so it confirms that a meter answers but cannot prove the
  exact model. Without a meter, it takes about 7.5 s to raise an error
  (measured with Prologix).
- **Front panel:** the driver does not notice if you change the mode by hand.
  Call `set_meas_voltage()` or `set_meas_resistance()` again afterwards.

## GPIB commands

| Command | Function |
|---|---|
| `F1` | DC voltage |
| `F2` | AC voltage, AC coupled |
| `F3` | AC voltage, AC+DC |
| `F4` | 2-wire resistance |
| `F5` | 4-wire resistance |
| `R0` | Autorange |
| `R1` to `R5` | Voltage: 200 mV, 2 V, 20 V, 200 V, 1000 V |
| `R1` to `R6` | Resistance: 200 ohm, 2 k, 20 k, 200 k, 2 M, 20 M |

The meter sends a reading each time it is addressed to talk, with no query
needed:

| Reply | Meaning |
|---|---|
| `-095.825E-03` | -95.825 mV |
| `+199.999E-03` | Full-scale digits `199999`: over range, or open leads for resistance |
| `+99.4000E+21` | Error code (any value around 1E+22) |

## Not supported

Triggering, the filter, the fast sample rate, zero, offset, limits and
peak-to-peak are not supported, because their commands are not known. If you
have the documentation for option -005, please open an issue.

## Test status

Every measurement mode was tested on one meter with real inputs: a 1 V DC
supply, a 1 k resistor, a 1 ohm resistor and a 1 kHz sine wave. These tests
checked that the driver works, not that the meter is accurate.

All of these tests used a Prologix adapter. The PyVISA backend has only been
checked with a simulated meter.

This project is not affiliated with Fluke or Prologix.
