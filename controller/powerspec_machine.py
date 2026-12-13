"""PowerSpec Ultra machine profile and grblHAL synchronization."""
import configparser
import logging
import math
from pathlib import Path


def default_path():
    return Path.home() / "powerspec_data/config/machine.cfg"


def load(path):
    cfg = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#",))
    with open(path, encoding="utf8") as stream:
        cfg.read_file(stream)
    schema = {"printer": "kinematics max_velocity max_accel max_z_velocity max_z_accel",
              "grbl": "homing_pulloff", "ili9488": "touch_pressure_min"}
    for axis in "xyz":
        schema["stepper_" + axis] = ("full_steps_per_rotation microsteps rotation_distance "
                                     "position_min position_max homing_positive_dir "
                                     "homing_speed second_homing_speed")
    if cfg.defaults() or set(cfg) != set(schema) | {"DEFAULT"}:
        raise ValueError("Expected sections: " + ", ".join(schema))
    for section, keys in schema.items():
        diff = set(cfg[section]) ^ set(keys.split())
        if diff:
            raise ValueError(f"[{section}] missing or unexpected: {sorted(diff)}")

    def number(section, key, upper=10000, integer=False):
        value = float(cfg[section][key])
        if not 0.001 <= value <= upper or (integer and not value.is_integer()):
            raise ValueError(f"Invalid [{section}] {key}")
        return int(value) if integer else value

    if cfg["printer"]["kinematics"] != "cartesian":
        raise ValueError("Only cartesian kinematics supported")
    travel, homing = [], {}
    settings = {23: 0, 27: number("grbl", "homing_pulloff", 50)}
    for i, axis in enumerate("xyz"):
        section = "stepper_" + axis
        prefix = "max_z_" if axis == "z" else "max_"
        velocity = number("printer", prefix + "velocity", 1000)
        distance = number(section, "position_max")
        if cfg.getfloat(section, "position_min") != 0 or distance <= settings[27]:
            raise ValueError(f"[{section}] travel must start at zero and exceed pull-off")
        micro = number(section, "microsteps", 256, True)
        if micro & (micro - 1):
            raise ValueError(f"[{section}] microsteps must be a power of two")
        steps = micro * number(section, "full_steps_per_rotation", 10000, True)
        resolution = steps / number(section, "rotation_distance")
        if not 0.001 <= resolution <= 99999 or resolution * distance >= 2**31:
            raise ValueError(f"[{section}] invalid step resolution")
        travel.append(distance)
        settings[100+i] = round(resolution, 5)
        settings[110+i] = round(velocity * 60, 3)
        settings[120+i] = number("printer", prefix + "accel")
        settings[130+i] = distance
        if not cfg.getboolean(section, "homing_positive_dir"):
            settings[23] |= 1 << i
        seek = number(section, "homing_speed", velocity)
        locate = number(section, "second_homing_speed", seek)
        for key, rate in ((180+i, locate), (190+i, seek)):
            if round(rate * 60) < 1 or not math.isclose(rate * 60, round(rate * 60)):
                raise ValueError(f"[{section}] homing rates require whole mm/min")
            homing[key] = round(rate * 60)
    return dict(travel=travel, settings=settings, homing=homing,
                touchPressureMin=number("ili9488", "touch_pressure_min", 4095, True))


async def synchronize(profile, command, idle):
    async def read():
        result = {}
        for line in await command("$+"):
            name, sep, value = line.partition("=")
            if sep and name.startswith("$") and name[1:].isdigit():
                try:
                    result[int(name[1:])] = float(value)
                except ValueError:
                    continue  # Extended settings also contain strings.
        if 22 not in result or not result[22].is_integer():
            raise ValueError("Missing grblHAL homing flags ($22)")
        return result

    async def write(key, value):
        await idle()
        logging.info("Applying machine.cfg $%d=%s", key, value)
        await command(f"${key}={value:.6f}".rstrip("0").rstrip("."))

    def changes(actual):
        missing = desired.keys() - actual.keys()
        if missing:
            raise ValueError(f"Missing grblHAL settings {sorted(missing)}")
        return [k for k, v in desired.items()
                if not math.isclose(actual[k], v, rel_tol=2e-7, abs_tol=0.00051)]

    desired = profile["settings"].copy()
    values = await read()
    changes(values)  # Check support before writing anything.
    flags = int(values[22])
    if flags & 1:
        # grblHAL exposes axis homing settings only with per-axis feeds enabled.
        desired[22] = flags | 512
        if flags != desired[22]:
            await write(22, desired[22])
            values = await read()
            if values[22] != desired[22]:
                raise ValueError("Board rejected per-axis homing")
        desired.update(profile["homing"])
    pending = changes(values)
    for key in pending:
        await write(key, desired[key])
    if pending:
        remaining = changes(await read())
        if remaining:
            raise ValueError(f"machine.cfg verification failed for {remaining}")
    return bool(flags & 1)
