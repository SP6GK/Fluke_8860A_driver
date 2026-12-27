# CLAUDE.md

Development notes for the Fluke 8860A driver. See README.md for usage.

## Layout

- `fluke_8860a.py`: the whole driver.
  - `Fluke8860A`: public class, meter commands and parsing. No adapter code.
  - `_PrologixConnection` (default) and `_VisaConnection`: both provide
    `write`, `read`, `clear`, `local` and `close`. `read` returns bytes, or
    `None` on timeout.
  - pyserial and PyVISA are imported only when their backend is used, so users
    need just one of them.
- No automated tests. All checks so far were run by hand on a real meter.

## Hardware used

- Fluke 8860A with option -005, GPIB address 2
- Prologix GPIB-USB, firmware 6.107, on `/dev/ttyUSB0` (FTDI, 115200 baud)

## How the commands were found

The operating manuals on archive.org leave out the option -005 section. They
did provide the front-panel function order, ranges and sample rates. The
command codes come from sending candidates and watching the readings.

| Finding | Evidence |
|---|---|
| `F1` = VDC | 1.00942 V source read 1.00955 V |
| `F2` = VAC, `F3` = VAC+DC | With 1 V DC applied, `F2` settled near 0 and `F3` read 1.009 V |
| `F4` = 2-wire, `F5` = 4-wire | 1 ohm resistor read 1.73 with `F4` and 0.991 with `F5` |
| `R1`-`R5` volts, `R1`-`R6` ohms | Resolution steps for volts; full-scale readings with open leads for ohms |
| `R0` = autorange | Correct range chosen for all the inputs above |
| Full-scale digits = over range | 1 V on 200 mV sent `+199.999E-03`; 979 ohm on 200 ohm sent `+199.999E+00` |

Not understood yet:

- `F6` gives `+99.4000E+21`, probably "invalid command".
- `T` alone made reads return `+99.0100E+21`, and the serial poll changed from
  128 to 0. `T0` and `T1` had no visible effect. It may relate to triggering.
- `O` and `D` were followed by one `+99.0001E+21` and one `+99.0020E+21`.
  These may be error codes. The mapping to the manual's `Err` numbers is unknown.
- `*IDN?`, `?`, `VDC`, `VAC`, `VR`, `V`, `OHMS`, `Z` and `K` had no visible
  effect. Each was tried once, and the display was not watched.
- Filter, sample rate, zero, offset, limits and peak-to-peak: not identified.

## Behaviour to preserve

- **Over-range must raise.** The meter sends it as an ordinary number, so
  returning it would silently give a wrong value. `get_voltage()` and
  `get_resistance()` check for it. `read()` deliberately does not.
- A true reading of exactly 199999 counts is also rejected. It cannot be told
  apart from over-range.
- **`++savecfg 0` is sent first**, so that settings are not written to the
  adapter's EEPROM on every connection.
- **`++auto 0` with an explicit `++read eoi`.** Each reading is requested once.
- **Two readings are discarded** after a mode or range change. The first one
  after `F2` was about 8 mV with an open input. Do not remove this to save time.
- **Reads are retried up to 3 times.** The first read after `F4` can exceed the
  2 s adapter timeout while autoranging. This is why a missing meter takes
  about 7.5 s to report.
- The serial timeout (2.5 s) must stay longer than `++read_tmo_ms` (2000).
- `_function` is `None` when the meter's mode is unknown: at startup, after
  `clear()` or `local()`, and during a change. The getters then select a mode.
- `idn()` accepts error codes, because they also prove that the meter answers.

## PyVISA backend

**Never run on real hardware.** It was checked with PyVISA 1.16.2 and a
simulated instrument only. Assumptions to verify with a real adapter:

- Commands end with CR LF, to match the Prologix setting `++eos 0`.
- Reads end on EOI, with no termination character.
- The 2 s timeout with 3 attempts is long enough, as it is with Prologix.
- `local()` uses `control_ren(address_gtl)`. `close()` ignores a failure there,
  because not every VISA library supports it.

Update the README when someone confirms that it works.

## Open questions

- A 500 mV peak-to-peak, 1 kHz sine read 0.18824 V RMS instead of the expected
  0.17678 V (+6.5%). The generator output was not checked independently, so do
  not add a correction factor to the driver.
- AC was tested only at 1 kHz and one amplitude.
- Switching to AC with DC connected needs more than two readings to settle. The
  driver does not handle this. It is documented in the README.

## Working on the driver

- The serial port can serve only one program at a time. Do not run hardware
  tests in parallel.
- Ask what is connected to the inputs before changing modes. Resistance mode
  sends a test current through the device being measured.
- When trying unknown commands, send one at a time, take several readings after
  each, and finish with `F1` and `R0`. Ask the user to watch the front panel,
  as filter or trigger changes may not show in the readings.
- Separate what was measured from what is assumed, here and in the README.
