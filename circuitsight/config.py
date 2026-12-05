"""Shared constants. Every physical modelling assumption lives here so it is easy to cite in docs."""

# Component models (stated verbatim in the question text so answers are unambiguous)
LED_VF = 2.0            # volts dropped by a conducting LED
DIODE_VF = 0.7          # volts dropped by a conducting plain diode
LED_ON_THRESHOLD = 1e-3  # an LED is "lit" when its forward current exceeds 1 mA

# Ambiguity guard: LEDs whose current falls in this band are too close to the threshold;
# such circuits are rejected so the ON/OFF answer is never a coin flip.
LED_AMBIGUOUS_BAND = (0.5e-3, 2.0e-3)

# Leakage used for OFF diodes and open switches. Keeps every node defined (no floating nodes)
# and is shared by Solver A and Solver B as part of the model, not of either algorithm.
R_LEAK = 1e9

# Currents below this come only from the leakage device (never from the ideal circuit) and are
# reported as exactly 0 in reference answers.
I_SNAP = 1e-6

BATTERY_VOLTS = [5, 6, 9, 12]
E12 = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]

# Tiers by number of drawn (non-battery) components
TIERS = {"L1": (2, 3), "L2": (4, 5), "L3": (6, 8), "L4": (9, 12)}

# Answer tolerances
TOL_REQ = 0.01      # equivalent resistance: 1 % relative
TOL_IV = 0.02       # currents / voltages: 2 % relative
ABS_FLOOR_MA = 0.01  # absolute floor when the reference current is ~0 mA
ABS_FLOOR_V = 0.01   # absolute floor when the reference voltage is ~0 V

# Solver agreement tolerance (A is float64, B is exact rational arithmetic)
AGREE_REL = 1e-6
AGREE_ABS = 1e-9

# Design-review ratings (stated verbatim in the D-question text)
LED_MAX_MA = 20.0        # D2: LED current rating
R_MAX_W = 0.25           # D3: resistor power rating
# Ambiguity guards: a D2 / D3 question is not asked when any part is this close to its rating,
# so a fault verdict never hinges on rounding.
D2_AMBIG_MA = (17.0, 23.0)
D3_AMBIG_W = (0.21, 0.29)
SHORT_CHECK_OHMS = 1e-3  # closed switches as 1 mOhm in the short-circuit cross-check solve

ASSUMPTIONS_TEXT = (
    "Assume ideal parts: wires have zero resistance, a closed switch is a perfect wire and an "
    "open switch is a break. A conducting LED drops exactly 2.0 V and is lit only if its forward "
    "current exceeds 1 mA; a conducting plain diode drops exactly 0.7 V; neither conducts in reverse."
)
