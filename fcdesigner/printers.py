"""Printer profiles shipped with FullControl, grouped by brand and model.

Values are FullControl ``printer_name`` ids (fullcontrol/devices/community/singletool).
"""

PRINTERS: dict[str, dict[str, str]] = {
    # FullControl only ships a start sequence for the X1; the P1S entries reuse it (not verified on a P1S).
    "Bambu Lab": {"X1": "bambulab_x1", "P1S (arranque del X1)": "bambulab_x1", "P1P (arranque del X1)": "bambulab_x1"},
    "Creality": {"Ender 3": "ender_3", "Ender 5 Plus": "ender_5_plus", "CR-10": "cr_10"},
    "Prusa": {"i3 (MK3)": "prusa_i3", "MINI": "prusa_mini", "MK4": "prusa_mk4"},
    "Raise3D": {"Pro2 (nozzle 1)": "raise3d_pro2_nozzle1"},
    "Ultimaker": {"2+": "ultimaker2plus"},
    "Voron": {"Zero": "voron_zero"},
    "Generic": {"Generic (no start G-code)": "generic"},
}


# Head sizes for the clearance check, where something is known about the machine.
# Bambu publishes no drawing of the P1/X1 tool head. Community reports agree that its shroud and
# fan duct, not the nozzle, touch the part first and put the usable slope somewhere between 10 and
# 30 degrees; this is a 20 degree cone out to 11 mm from the tip. An estimate, not a measurement.
_BAMBU_ENCLOSED = {"nozzle_clear": 4.0, "block_width": 60.0, "nozzle_width": 22.0, "cone_height": 4.0}
HEADS: dict[str, dict[str, float]] = {
    f"Bambu Lab|{model}": _BAMBU_ENCLOSED for model in PRINTERS["Bambu Lab"]
}


def printer_id(brand: str, model: str) -> str:
    return PRINTERS[brand][model]
