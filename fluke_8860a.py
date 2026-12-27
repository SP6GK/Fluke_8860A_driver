#!/usr/bin/env python3
"""Fluke 8860A multimeter (IEEE-488 option -005) over GPIB.

Uses a Prologix GPIB-USB adapter by default, or any adapter supported by PyVISA.

No programming manual was available. The command codes below were found by
experiment on a real meter:

    F1 VDC   F2 VAC (AC coupled)   F3 VAC (AC+DC)   F4 ohms 2-wire   F5 ohms 4-wire
    R0 autorange   R1..R5 = 200 mV, 2 V, 20 V, 200 V, 1000 V
                   R1..R6 = 200, 2k, 20k, 200k, 2M, 20M ohm

The meter sends a reading such as "-095.825E-03" whenever it is addressed to
talk. Values around 1E+22 are error codes, not measurements.
"""
import re
import time


class Fluke8860AError(Exception):
    """Communication failure or error code from the meter."""


class _PrologixConnection:
    """Prologix GPIB-USB adapter on a serial port."""

    def __init__(self, port, address):
        import serial  # imported here so that PyVISA users do not need pyserial

        self._ser = serial.Serial(port, 115200, timeout=2.5, write_timeout=2)
        try:
            # savecfg 0: do not write these settings to the adapter's EEPROM
            for cmd in ("++savecfg 0", "++mode 1", "++auto 0", f"++addr {address}",
                        "++eoi 1", "++eos 0", "++read_tmo_ms 2000"):
                self.write(cmd)
            self._ser.reset_input_buffer()
            self.write("++ver")
            if b"Prologix" not in self._ser.readline():
                raise Fluke8860AError(f"No Prologix adapter found on {port}")
        except Exception:
            self._ser.close()
            raise

    def write(self, command):
        self._ser.write(command.encode("ascii") + b"\n")

    def read(self):
        """Return one reply as bytes, or None on timeout."""
        self._ser.reset_input_buffer()
        self.write("++read eoi")
        line = self._ser.readline()
        return line if line.endswith(b"\n") else None

    def clear(self):
        self.write("++clr")

    def local(self):
        self.write("++loc")

    def close(self):
        if self._ser.is_open:
            try:
                self.local()
                self._ser.flush()
            finally:
                self._ser.close()


class _VisaConnection:
    """Any GPIB adapter supported by PyVISA. Not yet tested on real hardware."""

    def __init__(self, resource):
        import pyvisa  # optional dependency

        self._visa = pyvisa
        self._inst = pyvisa.ResourceManager().open_resource(resource)
        self._inst.timeout = 2000  # ms, same as the Prologix read timeout
        self._inst.write_termination = "\r\n"  # same as Prologix "++eos 0"
        self._inst.read_termination = None  # read until EOI

    def write(self, command):
        if command.startswith("++"):
            raise ValueError("'++' commands only work with a Prologix adapter")
        self._inst.write(command)

    def read(self):
        """Return one reply as bytes, or None on timeout."""
        try:
            return self._inst.read_raw()
        except self._visa.errors.VisaIOError as error:
            if error.error_code == self._visa.constants.StatusCode.error_timeout:
                return None
            raise

    def clear(self):
        self._inst.clear()

    def local(self):
        self._inst.control_ren(self._visa.constants.RENLineOperation.address_gtl)

    def close(self):
        if self._inst is None:
            return
        inst = self._inst
        try:
            self.local()
        except (self._visa.errors.VisaIOError, NotImplementedError):
            pass  # not every VISA library supports this; still close the session
        finally:
            self._inst = None
            inst.close()


class Fluke8860A:
    VOLTAGE_FUNCTIONS = {"DC": "F1", "AC": "F2", "ACDC": "F3"}
    RESISTANCE_FUNCTIONS = {2: "F4", 4: "F5"}
    VOLTAGE_RANGES = (0.2, 2, 20, 200, 1000)
    RESISTANCE_RANGES = (200, 2e3, 20e3, 200e3, 2e6, 20e6)

    def __init__(self, port="/dev/ttyUSB0", address=2, backend="prologix", resource=None):
        """Connect to the meter.

        backend="prologix" (default) uses the serial port `port`.
        backend="pyvisa" ignores `port` and opens "GPIB0::<address>::INSTR", or
        the VISA resource name given in `resource`.
        """
        self._function = None  # unknown until we set it
        if backend == "prologix":
            if resource is not None:
                raise ValueError("resource is only used with backend='pyvisa'")
            self._conn = _PrologixConnection(port, address)
        elif backend == "pyvisa":
            self._conn = _VisaConnection(resource or f"GPIB0::{address}::INSTR")
        else:
            raise ValueError("backend must be 'prologix' or 'pyvisa'")

    # --- low level ---------------------------------------------------------
    def write(self, command):
        """Send a raw command to the meter.

        With a Prologix adapter, commands starting with '++' go to the adapter.
        """
        self._conn.write(command)

    def read_raw(self, attempts=3):
        """Return one reading as text. Retries, as range changes can be slow."""
        for _ in range(attempts):
            reply = self._conn.read()
            if reply is not None:
                return reply.decode("ascii", "replace").strip()
        raise Fluke8860AError("No reading from the meter (check power and GPIB address)")

    @staticmethod
    def parse(text):
        """Convert a reading to float; raise on error codes."""
        try:
            value = float(text)
        except ValueError:
            raise Fluke8860AError(f"Unexpected reply: {text!r}") from None
        if abs(value) >= 1e20:
            raise Fluke8860AError(f"Meter returned error/overload code {text}")
        return value

    def read(self):
        """Return one reading in the present function (volts or ohms).

        Unlike get_voltage()/get_resistance(), over-range is not detected here.
        """
        return self.parse(self.read_raw())

    def _read_in_range(self):
        text = self.read_raw()
        value = self.parse(text)
        # Over-range input is reported as plain full scale, e.g. +199.999E-03
        if text.upper().split("E")[0].lstrip("+-").replace(".", "") == "199999":
            raise Fluke8860AError(f"Input over range or open leads (meter sent {text})")
        return value

    def _configure(self, function, range_, ranges):
        code = 0
        if range_ is not None:
            if not 0 < range_ <= ranges[-1]:
                raise ValueError(f"range must be above 0 and at most {ranges[-1]}")
            code = next(i for i, full in enumerate(ranges, 1) if range_ <= full)
        self._function = None
        self.write(function)
        time.sleep(0.2)
        self.write(f"R{code}")
        time.sleep(0.2)
        for _ in range(2):  # the first readings after a change are not settled
            self.read_raw()
        self._function = function

    # --- voltage -----------------------------------------------------------
    def set_meas_voltage(self, coupling="DC", range_=None):
        """Select volts. coupling: 'DC', 'AC' or 'ACDC'. range_: volts, None = auto."""
        key = coupling.upper()
        if key not in self.VOLTAGE_FUNCTIONS:
            raise ValueError("coupling must be 'DC', 'AC' or 'ACDC'")
        self._configure(self.VOLTAGE_FUNCTIONS[key], range_, self.VOLTAGE_RANGES)

    def get_voltage(self):
        """Return volts. Selects DC autorange first if no volts function was set.

        Raises Fluke8860AError if the input is too large for a fixed range.
        """
        if self._function not in self.VOLTAGE_FUNCTIONS.values():
            self.set_meas_voltage()
        return self._read_in_range()

    # --- resistance --------------------------------------------------------
    def set_meas_resistance(self, wires=2, range_=None):
        """Select ohms. wires: 2 or 4. range_: ohms, None = auto."""
        if wires not in self.RESISTANCE_FUNCTIONS:
            raise ValueError("wires must be 2 or 4")
        self._configure(self.RESISTANCE_FUNCTIONS[wires], range_, self.RESISTANCE_RANGES)

    def get_resistance(self):
        """Return ohms. Selects 2-wire autorange first if no ohms function was set.

        Raises Fluke8860AError if the leads are open or the resistance is too
        large for a fixed range.
        """
        if self._function not in self.RESISTANCE_FUNCTIONS.values():
            self.set_meas_resistance()
        return self._read_in_range()

    # --- general -----------------------------------------------------------
    def idn(self):
        """Check that the meter responds, then return an ID string.

        The 8860A has no *IDN?, so this takes one reading and checks its format.
        The text itself is fixed. The selected function is not changed. Raises
        Fluke8860AError if nothing answers or the reply is not an 8860A reading.
        """
        text = self.read_raw()
        # Sign, 6 digits with a decimal point, 2-digit exponent. Error codes such
        # as +99.4000E+21 match too: they also prove that the meter is there.
        if not re.fullmatch(r"[+-](?=[\d.]{7}E)\d+\.\d+E[+-]\d{2}", text):
            raise Fluke8860AError(f"Reply is not from an 8860A: {text!r}")
        return "FLUKE,8860A,0,0"

    def clear(self):
        """Send GPIB device clear."""
        self._conn.clear()
        self._function = None
        time.sleep(0.5)

    def local(self):
        """Return control to the front panel."""
        self._conn.local()
        self._function = None

    def close(self):
        """Return control to the front panel and close the connection."""
        self._conn.close()
        self._function = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


if __name__ == "__main__":
    with Fluke8860A() as dmm:
        print(dmm.idn())
        for _ in range(5):
            print(f"{dmm.get_voltage():+.6f} V")
